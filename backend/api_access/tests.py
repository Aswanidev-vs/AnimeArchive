"""Tests for personal API tokens, token auth and the hosted MCP endpoint."""

import hashlib
import json
import re
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from api_access.mcp import (
    SUPPORTED_PROTOCOL_VERSIONS,
    TOOL_HANDLERS,
)
from api_access.models import ApiToken, hash_token
from archive.models import (
    Anime,
    Collection,
    CollectionImage,
    Episode,
    Image,
    Profile,
    Tag,
)

ALL_TOOL_NAMES = {
    'archive_overview',
    'search_archive',
    'list_anime',
    'get_anime',
    'list_collections',
    'get_collection',
    'list_cuts',
    'get_cut',
    'create_collection',
    'add_cut_to_collection',
    'remove_cut_from_collection',
    'update_cut',
}


class ApiAccessBase(APITestCase):
    def setUp(self):
        self._hosts_override = override_settings(
            ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1']
        )
        self._hosts_override.enable()
        self.addCleanup(self._hosts_override.disable)

        self.owner = User.objects.create_user(username='haruki', password='pw-owner')
        Profile.objects.create(user=self.owner, public_id='u1', role=Profile.OWNER)
        self.other = User.objects.create_user(username='miyu', password='pw-other')
        Profile.objects.create(user=self.other, public_id='u2', role=Profile.COLLABORATOR)

        self.edo = Anime.objects.create(
            title='Shadows of Edo',
            alt_title='Edo no Kage',
            cover_url='https://example.com/edo-cover.jpg',
            description='Rain-soaked streets.',
        )
        self.neon = Anime.objects.create(
            title='Neon Kowloon',
            alt_title='Kowloon no Yoru',
            cover_url='https://example.com/neon-cover.jpg',
        )
        self.edo_ep1 = Episode.objects.create(anime=self.edo, number=1, title='Edo Episode 1')
        self.edo_ep2 = Episode.objects.create(anime=self.edo, number=2, title='Edo Episode 2')
        self.neon_ep1 = Episode.objects.create(anime=self.neon, number=1, title='Neon Episode 1')

        self.tag_rain = Tag.objects.create(name='rain')
        self.tag_night = Tag.objects.create(name='night')
        self.tag_neon = Tag.objects.create(name='neon')

        self.img_rain = Image.objects.create(
            anime=self.edo,
            episode=self.edo_ep1,
            title='Rain on Stone',
            scene_title='Opening',
            characters=['Ren'],
            favourite=True,
            uploaded_by=self.owner,
            thumb_url='https://example.com/rain-thumb.jpg',
            original_url='https://example.com/rain-original.jpg',
            width=1600,
            height=1200,
        )
        self.img_rain.tags.set([self.tag_rain, self.tag_night])
        self.img_shrine = Image.objects.create(
            anime=self.edo,
            episode=self.edo_ep2,
            title='Shrine Lantern',
            scene_title='',
            characters=['Ren', 'Yuki'],
            favourite=False,
            uploaded_by=self.other,
            thumb_url='https://example.com/shrine-thumb.jpg',
            original_url='https://example.com/shrine-original.jpg',
        )
        self.img_shrine.tags.set([self.tag_night])
        self.img_neon = Image.objects.create(
            anime=self.neon,
            episode=self.neon_ep1,
            title='Neon Alley',
            scene_title='Chase',
            characters=['Kai'],
            favourite=True,
            uploaded_by=self.owner,
            thumb_url='https://example.com/neon-thumb.jpg',
            original_url='https://example.com/neon-original.jpg',
        )
        self.img_neon.tags.set([self.tag_neon])

        self.cinematic = Collection.objects.create(
            name='Favourite Cinematic Cuts',
            owner=self.owner,
            description='Keepers.',
        )
        CollectionImage.objects.create(collection=self.cinematic, image=self.img_rain)
        CollectionImage.objects.create(collection=self.cinematic, image=self.img_neon)
        self.backgrounds = Collection.objects.create(
            name='Background Art',
            owner=self.owner,
            description='Environments.',
        )

    def issue_token(self, user=None, name='Test token'):
        return ApiToken.issue(user or self.owner, name)

    def get(self, path, *, token=None, api_key=None, client=None):
        client = client or self.client
        extra = {}
        if token is not None:
            extra['HTTP_AUTHORIZATION'] = f'Bearer {token}'
        if api_key is not None:
            extra['HTTP_X_API_KEY'] = api_key
        return client.get(path, **extra)

    def post_json(self, path, payload, *, token=None, api_key=None, headers=None, client=None):
        client = client or self.client
        extra = dict(headers or {})
        if token is not None:
            extra['HTTP_AUTHORIZATION'] = f'Bearer {token}'
        if api_key is not None:
            extra['HTTP_X_API_KEY'] = api_key
        return client.post(
            path,
            data=json.dumps(payload),
            content_type='application/json',
            **extra,
        )

    def delete(self, path, *, token=None, client=None):
        client = client or self.client
        extra = {}
        if token is not None:
            extra['HTTP_AUTHORIZATION'] = f'Bearer {token}'
        return client.delete(path, **extra)


class ApiTokenModelTests(ApiAccessBase):
    def test_issue_hashes_token_and_stores_metadata_only(self):
        token, raw = self.issue_token(self.owner, '  Laptop CLI  ')

        self.assertTrue(raw.startswith('aa_'))
        self.assertEqual(token.name, 'Laptop CLI')
        self.assertEqual(token.prefix, raw[:12])
        self.assertEqual(len(token.prefix), 12)
        self.assertEqual(token.token_hash, hashlib.sha256(raw.encode('utf-8')).hexdigest())
        self.assertEqual(token.token_hash, hash_token(raw))
        self.assertEqual(len(token.token_hash), 64)
        self.assertNotEqual(token.token_hash, raw)
        self.assertNotIn(raw, token.token_hash)
        self.assertIsNone(token.last_used_at)
        self.assertIsNone(token.revoked_at)
        self.assertEqual(token.user, self.owner)

        # The raw token is not persisted in any model field.
        for field in ApiToken._meta.concrete_fields:
            value = getattr(token, field.attname)
            self.assertNotEqual(value, raw)

    def test_find_active_matches_only_live_tokens(self):
        token, raw = self.issue_token()

        self.assertEqual(ApiToken.find_active(raw), token)
        self.assertIsNone(ApiToken.find_active(''))
        self.assertIsNone(ApiToken.find_active(None))
        self.assertIsNone(ApiToken.find_active('not-even-a-token'))
        self.assertIsNone(ApiToken.find_active('aa_' + 'x' * 40))
        self.assertIsNone(ApiToken.find_active(raw + 'tampered'))

        ApiToken.objects.filter(pk=token.pk).update(revoked_at=timezone.now())
        self.assertIsNone(ApiToken.find_active(raw))

    def test_inactive_user_token_is_not_active(self):
        disabled = User.objects.create_user(username='disabled', password='pw', is_active=False)
        _token, raw = self.issue_token(disabled, 'Disabled token')
        self.assertIsNone(ApiToken.find_active(raw))

    def test_issue_validates_name(self):
        with self.assertRaises(ValueError):
            ApiToken.issue(self.owner, '   ')
        with self.assertRaises(ValueError):
            ApiToken.issue(self.owner, 'x' * 101)
        self.assertEqual(ApiToken.objects.count(), 0)

    def test_issued_tokens_are_unique(self):
        token_a, raw_a = self.issue_token(self.owner, 'A')
        token_b, raw_b = self.issue_token(self.owner, 'B')
        self.assertNotEqual(raw_a, raw_b)
        self.assertNotEqual(token_a.token_hash, token_b.token_hash)


class ApiTokenEndpointTests(ApiAccessBase):
    def test_token_endpoints_require_authentication(self):
        token, _raw = self.issue_token()

        self.assertEqual(self.client.get('/api/auth/api-tokens/').status_code, 401)
        self.assertEqual(
            self.client.post(
                '/api/auth/api-tokens/', {'name': 'x'}, format='json'
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.delete(f'/api/auth/api-tokens/{token.pk}/').status_code,
            401,
        )
        self.assertIsNone(ApiToken.objects.get(pk=token.pk).revoked_at)

    def test_create_returns_raw_once_and_list_never_exposes_secrets(self):
        self.client.force_login(self.owner)

        res = self.client.post(
            '/api/auth/api-tokens/', {'name': '  Laptop  '}, format='json'
        )
        self.assertEqual(res.status_code, 201, res.content)
        data = res.json()
        self.assertEqual(
            set(data.keys()),
            {'id', 'name', 'prefix', 'createdAt', 'lastUsedAt', 'token'},
        )
        self.assertIsInstance(data['id'], str)
        self.assertEqual(data['name'], 'Laptop')
        self.assertIsNone(data['lastUsedAt'])
        raw = data['token']
        self.assertTrue(raw.startswith('aa_'))
        self.assertEqual(data['prefix'], raw[:12])
        self.assertEqual(len(data['prefix']), 12)
        self.assertFalse(raw.startswith('aa_') and raw == data['prefix'])

        token = ApiToken.objects.get(pk=int(data['id']))
        self.assertEqual(token.token_hash, hash_token(raw))
        self.assertEqual(token.user, self.owner)

        list_res = self.client.get('/api/auth/api-tokens/')
        self.assertEqual(list_res.status_code, 200)
        items = list_res.json()
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item['id'], data['id'])
        self.assertEqual(item['name'], 'Laptop')
        self.assertEqual(item['prefix'], raw[:12])
        self.assertIsNone(item['lastUsedAt'])
        self.assertIn('createdAt', item)
        self.assertNotIn('token', item)
        self.assertNotIn('token_hash', item)
        self.assertNotIn(raw, list_res.content.decode('utf-8'))
        self.assertNotIn(token.token_hash, list_res.content.decode('utf-8'))

    def test_create_rejects_blank_or_missing_name(self):
        self.client.force_login(self.owner)
        for payload in ({'name': '   '}, {'name': ''}, {}, {'name': 'x' * 101}):
            res = self.client.post('/api/auth/api-tokens/', payload, format='json')
            self.assertEqual(res.status_code, 400, (payload, res.content))
        self.assertEqual(ApiToken.objects.count(), 0)

    def test_list_is_own_active_tokens_newest_first(self):
        first, _ = self.issue_token(self.owner, 'First')
        second, _ = self.issue_token(self.owner, 'Second')
        other_token, _ = self.issue_token(self.other, 'Other')
        revoked, _ = self.issue_token(self.owner, 'Revoked')
        ApiToken.objects.filter(pk=revoked.pk).update(revoked_at=timezone.now())

        self.client.force_login(self.owner)
        res = self.client.get('/api/auth/api-tokens/')
        self.assertEqual(res.status_code, 200)
        items = res.json()
        self.assertEqual([item['id'] for item in items], [str(second.pk), str(first.pk)])
        ids = {item['id'] for item in items}
        self.assertNotIn(str(other_token.pk), ids)
        self.assertNotIn(str(revoked.pk), ids)

    def test_revoke_marks_revoked_and_is_scoped_to_owner(self):
        own, _ = self.issue_token(self.owner, 'Own')
        other_token, other_raw = self.issue_token(self.other, 'Other')

        self.client.force_login(self.owner)
        # Another user's token is not even visible/revocable.
        res = self.client.delete(f'/api/auth/api-tokens/{other_token.pk}/')
        self.assertEqual(res.status_code, 404)
        other_token.refresh_from_db()
        self.assertIsNone(other_token.revoked_at)
        self.assertIsNotNone(ApiToken.find_active(other_raw))

        res = self.client.delete(f'/api/auth/api-tokens/{own.pk}/')
        self.assertEqual(res.status_code, 204)
        self.assertEqual(res.content, b'')
        own.refresh_from_db()
        self.assertIsNotNone(own.revoked_at)

        # Revoking again (already revoked) is a 404.
        res = self.client.delete(f'/api/auth/api-tokens/{own.pk}/')
        self.assertEqual(res.status_code, 404)

        # Revoked tokens disappear from the list.
        items = self.client.get('/api/auth/api-tokens/').json()
        self.assertEqual(items, [])

    def test_bearer_auth_works_on_token_endpoint_without_session(self):
        token, raw = self.issue_token(self.owner, 'Bearer token')
        client = APIClient()

        res = self.get('/api/auth/api-tokens/', token=raw, client=client)
        self.assertEqual(res.status_code, 200, res.content)
        items = res.json()
        self.assertEqual([item['id'] for item in items], [str(token.pk)])

        token.refresh_from_db()
        self.assertIsNotNone(token.last_used_at)

    def test_x_api_key_auth_also_works(self):
        _token, raw = self.issue_token(self.owner, 'Header token')
        res = self.get('/api/auth/api-tokens/', api_key=raw, client=APIClient())
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(len(res.json()), 1)

    def test_bearer_authenticates_archive_endpoints(self):
        _token, raw = self.issue_token(self.owner, 'Archive token')
        client = APIClient()

        res = self.get('/api/screenshots/', token=raw, client=client)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(len(res.json()), 3)

        # A write endpoint also sees the token owner as request.user.
        res = self.post_json(
            '/api/collections/',
            {'name': 'Created by token', 'description': 'From MCP-style auth'},
            token=raw,
            client=client,
        )
        self.assertEqual(res.status_code, 201, res.content)
        created = Collection.objects.get(pk=int(res.json()['id']))
        self.assertEqual(created.owner, self.owner)

        # AllowAny remains untouched for anonymous archive reads.
        anon = self.get('/api/screenshots/', client=APIClient())
        self.assertEqual(anon.status_code, 200)

    def test_invalid_revoked_and_malformed_tokens_are_rejected(self):
        revoked_token, revoked_raw = self.issue_token(self.owner, 'Revoked')
        ApiToken.objects.filter(pk=revoked_token.pk).update(revoked_at=timezone.now())

        client = APIClient()
        for raw in ('aa_not-a-real-token', revoked_raw):
            res = self.get('/api/screenshots/', token=raw, client=client)
            self.assertEqual(res.status_code, 401, res.content)
            self.assertEqual(
                res.json().get('detail'), 'Invalid or revoked API token.'
            )
            res = self.get('/api/auth/api-tokens/', token=raw, client=client)
            self.assertEqual(res.status_code, 401)

        # Wrong scheme / malformed Authorization header.
        malformed = client.get(
            '/api/screenshots/', HTTP_AUTHORIZATION='Token abc123'
        )
        self.assertEqual(malformed.status_code, 401)
        self.assertEqual(
            malformed.json().get('detail'), 'Invalid or revoked API token.'
        )
        self.assertEqual(
            client.get('/api/screenshots/', HTTP_AUTHORIZATION='Bearer').status_code,
            401,
        )

        # Revocation immediately blocks bearer auth.
        live, live_raw = self.issue_token(self.owner, 'Live')
        self.assertEqual(
            self.get('/api/screenshots/', token=live_raw, client=client).status_code,
            200,
        )
        live.revoked_at = timezone.now()
        live.save(update_fields=['revoked_at'])
        self.assertEqual(
            self.get('/api/screenshots/', token=live_raw, client=client).status_code,
            401,
        )

    def test_last_used_at_update_is_throttled(self):
        token, raw = self.issue_token(self.owner, 'Throttle')
        client = APIClient()

        self.assertEqual(
            self.get('/api/auth/api-tokens/', token=raw, client=client).status_code,
            200,
        )
        token.refresh_from_db()
        first_used = token.last_used_at
        self.assertIsNotNone(first_used)

        recent = timezone.now() - timedelta(seconds=30)
        ApiToken.objects.filter(pk=token.pk).update(last_used_at=recent)
        self.assertEqual(
            self.get('/api/auth/api-tokens/', token=raw, client=client).status_code,
            200,
        )
        token.refresh_from_db()
        self.assertEqual(token.last_used_at, recent)

        stale = timezone.now() - timedelta(seconds=120)
        ApiToken.objects.filter(pk=token.pk).update(last_used_at=stale)
        self.assertEqual(
            self.get('/api/auth/api-tokens/', token=raw, client=client).status_code,
            200,
        )
        token.refresh_from_db()
        self.assertGreater(token.last_used_at, stale)


class CreateApiTokenCommandTests(ApiAccessBase):
    def test_command_prints_raw_token_once_and_token_authenticates(self):
        out = StringIO()
        call_command('create_api_token', user='haruki', name='Agent CLI', stdout=out)
        text = out.getvalue()

        raws = re.findall(r'aa_[A-Za-z0-9_-]{20,}', text)
        self.assertEqual(len(raws), 1, text)
        raw = raws[0]
        self.assertEqual(text.count(raw), 1, text)
        self.assertIn('haruki', text)
        self.assertIn('Agent CLI', text)
        self.assertIn(raw[:12], text)

        token = ApiToken.objects.get(token_hash=hash_token(raw))
        self.assertEqual(token.user, self.owner)
        self.assertEqual(token.name, 'Agent CLI')
        self.assertEqual(token.prefix, raw[:12])

        client = APIClient()
        res = self.get('/api/auth/api-tokens/', token=raw, client=client)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(len(res.json()), 1)

        # The raw token is not stored anywhere in the row.
        token.refresh_from_db()
        self.assertNotEqual(token.token_hash, raw)

    def test_command_errors_cleanly(self):
        with self.assertRaises(CommandError):
            call_command('create_api_token', user='nobody', name='Agent', stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command('create_api_token', user='haruki', name='   ', stdout=StringIO())
        self.assertEqual(ApiToken.objects.count(), 0)


class McpTestBase(ApiAccessBase):
    def setUp(self):
        super().setUp()
        self.mcp_token, self.mcp_raw = self.issue_token(self.owner, 'MCP agent')

    def mcp(self, payload, *, token=None, headers=None, api_key=None):
        if token is None and api_key is None:
            token = self.mcp_raw
        return self.post_json(
            '/api/mcp/', payload, token=token, api_key=api_key, headers=headers
        )

    def rpc(self, method, params=None, *, msg_id=1, token=None, headers=None):
        payload = {'jsonrpc': '2.0', 'id': msg_id, 'method': method}
        if params is not None:
            payload['params'] = params
        return self.mcp(payload, token=token, headers=headers)

    def call_tool(self, name, arguments=None, *, token=None, headers=None, msg_id=1):
        params = {'name': name}
        if arguments is not None:
            params['arguments'] = arguments
        res = self.rpc('tools/call', params, msg_id=msg_id, token=token, headers=headers)
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertIn('result', body, body)
        self.assertEqual(body['id'], msg_id)
        return body['result']

    def tool_ok(self, name, arguments=None, *, token=None, headers=None):
        result = self.call_tool(name, arguments, token=token, headers=headers)
        self.assertFalse(result.get('isError'), result)
        return json.loads(result['content'][0]['text'])

    def tool_error(self, name, arguments=None, *, token=None, headers=None):
        result = self.call_tool(name, arguments, token=token, headers=headers)
        self.assertTrue(result.get('isError'), result)
        self.assertEqual(result['content'][0]['type'], 'text')
        text = result['content'][0]['text']
        self.assertTrue(text)
        return text


class McpAuthAndProtocolTests(McpTestBase):
    def test_mcp_requires_valid_personal_token(self):
        payload = {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}
        anon = APIClient()
        res = self.post_json('/api/mcp/', payload, client=anon)
        self.assertEqual(res.status_code, 401)

        invalid = self.post_json('/api/mcp/', payload, token='aa_invalid', client=anon)
        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(
            invalid.json().get('detail'), 'Invalid or revoked API token.'
        )

    def test_x_api_key_authenticates_mcp(self):
        res = self.post_json(
            '/api/mcp/',
            {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'},
            api_key=self.mcp_raw,
            client=APIClient(),
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()['result'], {})

    def test_initialize_legacy_echoes_supported_version(self):
        res = self.mcp(
            {
                'jsonrpc': '2.0',
                'id': 1,
                'method': 'initialize',
                'params': {
                    'protocolVersion': '2025-06-18',
                    'capabilities': {},
                    'clientInfo': {'name': 'test-client', 'version': '1.0'},
                },
            }
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res['Content-Type'].split(';')[0], 'application/json')
        body = res.json()
        self.assertEqual(body['jsonrpc'], '2.0')
        self.assertEqual(body['id'], 1)
        result = body['result']
        self.assertEqual(result['protocolVersion'], '2025-06-18')
        self.assertEqual(result['capabilities'], {'tools': {'listChanged': False}})
        self.assertEqual(
            result['serverInfo'], {'name': 'AnimeArchive', 'version': '1.0.0'}
        )
        self.assertIsInstance(result['instructions'], str)
        self.assertTrue(result['instructions'])

    def test_initialize_modern_and_fallback_negotiation(self):
        modern = self.mcp(
            {
                'jsonrpc': '2.0',
                'id': 1,
                'method': 'initialize',
                'params': {'protocolVersion': '2026-07-28'},
            }
        )
        self.assertEqual(modern.status_code, 200)
        self.assertEqual(modern.json()['result']['protocolVersion'], '2026-07-28')

        fallback = self.rpc('initialize', {'protocolVersion': '1999-01-01'})
        self.assertEqual(fallback.status_code, 200)
        self.assertEqual(fallback.json()['result']['protocolVersion'], '2025-11-25')

        missing = self.rpc('initialize', {})
        self.assertEqual(missing.status_code, 200)
        self.assertEqual(missing.json()['result']['protocolVersion'], '2025-11-25')

    def test_notifications_return_202_with_empty_body(self):
        for method in (
            'notifications/initialized',
            'notifications/cancelled',
            'notifications/progress',
        ):
            res = self.mcp({'jsonrpc': '2.0', 'method': method, 'params': {}})
            self.assertEqual(res.status_code, 202, (method, res.content))
            self.assertEqual(res.content, b'')

    def test_ping(self):
        res = self.rpc('ping')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {'jsonrpc': '2.0', 'id': 1, 'result': {}})

    def test_tools_list_exposes_all_tools_and_object_schemas(self):
        res = self.rpc('tools/list')
        self.assertEqual(res.status_code, 200)
        result = res.json()['result']
        self.assertNotIn('resultType', result)
        tools = result['tools']
        self.assertEqual({tool['name'] for tool in tools}, ALL_TOOL_NAMES)
        self.assertEqual(len(tools), len(ALL_TOOL_NAMES))
        for tool in tools:
            self.assertTrue(tool['title'])
            self.assertTrue(tool['description'])
            schema = tool['inputSchema']
            self.assertEqual(schema['type'], 'object')
            self.assertIsInstance(schema['properties'], dict)
            self.assertIsInstance(schema['required'], list)
            self.assertIs(schema['additionalProperties'], False)
            for required in schema['required']:
                self.assertIn(required, schema['properties'])

    def test_server_discover_lists_supported_versions(self):
        res = self.rpc('server/discover')
        self.assertEqual(res.status_code, 200)
        result = res.json()['result']
        self.assertEqual(result['supportedVersions'], SUPPORTED_PROTOCOL_VERSIONS)
        self.assertIn('2026-07-28', result['supportedVersions'])
        self.assertEqual(result['resultType'], 'complete')
        self.assertEqual(result['capabilities'], {'tools': {'listChanged': False}})
        self.assertIsInstance(result['instructions'], str)

        modern = self.rpc(
            'server/discover', headers={'HTTP_MCP_PROTOCOL_VERSION': '2026-07-28'}
        ).json()['result']
        self.assertEqual(modern['resultType'], 'complete')
        self.assertEqual(
            modern['_meta']['serverInfo'],
            {'name': 'AnimeArchive', 'version': '1.0.0'},
        )

    def test_modern_protocol_header_adds_result_type(self):
        headers = {'HTTP_MCP_PROTOCOL_VERSION': '2026-07-28'}

        listed = self.rpc('tools/list', headers=headers).json()['result']
        self.assertEqual(listed['resultType'], 'complete')
        self.assertEqual({tool['name'] for tool in listed['tools']}, ALL_TOOL_NAMES)

        called = self.rpc(
            'tools/call',
            {'name': 'archive_overview', 'arguments': {}},
            headers=headers,
        ).json()['result']
        self.assertEqual(called['resultType'], 'complete')
        self.assertFalse(called['isError'])

        discover = self.rpc('server/discover', headers=headers).json()['result']
        self.assertEqual(discover['resultType'], 'complete')

    def test_modern_protocol_meta_adds_result_type(self):
        res = self.rpc(
            'tools/list',
            {
                '_meta': {
                    'io.modelcontextprotocol/protocolVersion': '2026-07-28',
                }
            },
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()['result']['resultType'], 'complete')

        # Top-level `_meta` is accepted as well.
        res = self.mcp(
            {
                'jsonrpc': '2.0',
                'id': 2,
                'method': 'tools/list',
                '_meta': {
                    'io.modelcontextprotocol/protocolVersion': '2026-07-28',
                },
            }
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()['result']['resultType'], 'complete')

    def test_legacy_protocol_omits_result_type(self):
        called = self.call_tool('archive_overview', {})
        self.assertNotIn('resultType', called)
        legacy_header = self.rpc(
            'tools/list', headers={'HTTP_MCP_PROTOCOL_VERSION': '2025-06-18'}
        ).json()['result']
        self.assertNotIn('resultType', legacy_header)

    def test_unsupported_protocol_version_header_is_rejected(self):
        res = self.rpc(
            'ping', headers={'HTTP_MCP_PROTOCOL_VERSION': '2099-01-01'}
        )
        self.assertEqual(res.status_code, 400)
        error = res.json()['error']
        self.assertEqual(error['code'], -32022)
        self.assertEqual(
            error['data'],
            {
                'supported': SUPPORTED_PROTOCOL_VERSIONS,
                'requested': '2099-01-01',
            },
        )

    def test_unsupported_protocol_version_meta_is_rejected(self):
        res = self.rpc(
            'tools/list',
            {
                '_meta': {
                    'io.modelcontextprotocol/protocolVersion': '2099-01-01',
                }
            },
        )
        self.assertEqual(res.status_code, 400)
        error = res.json()['error']
        self.assertEqual(error['code'], -32022)
        self.assertEqual(error['data']['requested'], '2099-01-01')
        self.assertEqual(error['data']['supported'], SUPPORTED_PROTOCOL_VERSIONS)

    def test_malformed_json_returns_http_400_parse_error(self):
        res = self.client.post(
            '/api/mcp/',
            data='{this is not json',
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.mcp_raw}',
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res['Content-Type'].split(';')[0], 'application/json')
        body = res.json()
        self.assertEqual(body['jsonrpc'], '2.0')
        self.assertIsNone(body['id'])
        self.assertEqual(body['error']['code'], -32700)
        self.assertEqual(body['error']['message'], 'Parse error')

    def test_invalid_jsonrpc_requests_return_minus_32600(self):
        cases = [
            {'jsonrpc': '1.0', 'id': 1, 'method': 'ping'},
            {'jsonrpc': '2.0', 'id': 2},
            {'jsonrpc': '2.0', 'id': 3, 'method': 42},
            {'jsonrpc': '2.0', 'id': {'bad': True}, 'method': 'ping'},
        ]
        for payload in cases:
            res = self.mcp(payload)
            self.assertEqual(res.status_code, 200, (payload, res.content))
            body = res.json()
            self.assertEqual(body['jsonrpc'], '2.0')
            self.assertEqual(body['error']['code'], -32600, body)
            self.assertNotIn('result', body)

        scalar = self.mcp('not-an-object')
        self.assertEqual(scalar.status_code, 200)
        self.assertEqual(scalar.json()['error']['code'], -32600)
        self.assertIsNone(scalar.json()['id'])

    def test_unknown_method_returns_minus_32601_with_http_200(self):
        res = self.rpc('resources/list', msg_id=9)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body['id'], 9)
        self.assertEqual(body['error']['code'], -32601)

    def test_unknown_tool_returns_jsonrpc_error_minus_32602(self):
        res = self.rpc('tools/call', {'name': 'no_such_tool', 'arguments': {}})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertNotIn('result', body)
        self.assertEqual(body['error']['code'], -32602)
        self.assertIn('Unknown tool', body['error']['message'])

    def test_invalid_tools_call_params(self):
        missing_name = self.rpc('tools/call', {'arguments': {}})
        self.assertEqual(missing_name.status_code, 200)
        self.assertEqual(missing_name.json()['error']['code'], -32602)

        bad_params = self.rpc('tools/call', ['not', 'an', 'object'])
        self.assertEqual(bad_params.status_code, 200)
        self.assertEqual(bad_params.json()['error']['code'], -32602)

        bad_arguments = self.call_tool('archive_overview', ['nope'])
        self.assertTrue(bad_arguments['isError'])
        self.assertIn('object', bad_arguments['content'][0]['text'])

    def test_batch_requests_and_notifications(self):
        batch = [
            {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'},
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'ping'},
        ]
        res = self.mcp(batch)
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertIsInstance(body, list)
        self.assertEqual([item['id'] for item in body], [1, 2])
        self.assertEqual([item['result'] for item in body], [{}, {}])

        only_notifications = self.mcp(
            [{'jsonrpc': '2.0', 'method': 'notifications/initialized'}]
        )
        self.assertEqual(only_notifications.status_code, 202)
        self.assertEqual(only_notifications.content, b'')

        empty = self.mcp([])
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json()['error']['code'], -32600)

    def test_unexpected_tool_exception_does_not_leak_details(self):
        def boom(args, request):
            raise RuntimeError('super-secret internal detail')

        with mock.patch.dict(TOOL_HANDLERS, {'archive_overview': boom}):
            with self.assertLogs('api_access.mcp', level='ERROR') as logs:
                result = self.call_tool('archive_overview', {})
        self.assertTrue(result['isError'])
        text = result['content'][0]['text']
        self.assertNotIn('super-secret', text)
        self.assertNotIn('RuntimeError', text)
        self.assertIn('super-secret', '\n'.join(logs.output))


class McpToolTests(McpTestBase):
    def test_archive_overview(self):
        data = self.tool_ok('archive_overview')
        self.assertEqual(
            data,
            {
                'cuts': 3,
                'series': 2,
                'episodes': 3,
                'collections': 2,
                'tags': 3,
                'favourites': 2,
            },
        )
        self.assertEqual(self.tool_error('archive_overview', {'unexpected': 1}), 'Unknown argument(s): unexpected.')

    def test_search_archive(self):
        data = self.tool_ok('search_archive', {'query': '  Rain  '})
        self.assertEqual(data['query'], 'Rain')
        results = data['results']
        self.assertTrue(results)
        screenshot = results[0]
        self.assertEqual(screenshot['type'], 'screenshot')
        self.assertEqual(screenshot['id'], str(self.img_rain.pk))
        self.assertEqual(screenshot['title'], 'Rain on Stone')
        self.assertEqual(screenshot['subtitle'], 'Opening')
        self.assertEqual(screenshot['thumbUrl'], 'https://example.com/rain-thumb.jpg')

        # Tag match (rain is on img_rain) still finds the cut.
        tag_hit = self.tool_ok('search_archive', {'query': 'rain'})
        self.assertIn(str(self.img_rain.pk), [r['id'] for r in tag_hit['results']])

        # Series title / alternate title search yields an anime result.
        anime_hit = self.tool_ok('search_archive', {'query': 'Edo'})
        anime_results = [r for r in anime_hit['results'] if r['type'] == 'anime']
        self.assertEqual(len(anime_results), 1)
        self.assertEqual(anime_results[0]['id'], str(self.edo.pk))
        self.assertEqual(anime_results[0]['title'], 'Shadows of Edo')
        self.assertEqual(anime_results[0]['thumbUrl'], 'https://example.com/edo-cover.jpg')

        # Collection name search yields a collection result without thumbUrl.
        collection_hit = self.tool_ok('search_archive', {'query': 'Cinematic'})
        self.assertEqual(len(collection_hit['results']), 1)
        self.assertEqual(
            collection_hit['results'][0],
            {
                'type': 'collection',
                'id': str(self.cinematic.pk),
                'title': 'Favourite Cinematic Cuts',
                'subtitle': 'Keepers.',
            },
        )

        # Overall limit is respected.
        limited = self.tool_ok('search_archive', {'query': 'a', 'limit': 1})
        self.assertEqual(len(limited['results']), 1)

    def test_search_archive_validation_errors(self):
        for args in (
            {},
            {'query': ''},
            {'query': '   '},
            {'query': 'x' * 201},
            {'query': 42},
            {'query': 'rain', 'limit': 0},
            {'query': 'rain', 'limit': 21},
            {'query': 'rain', 'limit': True},
            {'query': 'rain', 'limit': '5'},
            {'query': 'rain', 'extra': 1},
        ):
            self.assertTrue(
                self.call_tool('search_archive', args)['isError'], args
            )

    def test_list_and_get_anime(self):
        anime_list = self.tool_ok('list_anime')
        self.assertIsInstance(anime_list, list)
        self.assertEqual({item['id'] for item in anime_list}, {str(self.edo.pk), str(self.neon.pk)})
        sample = anime_list[0]
        for key in (
            'id', 'title', 'altTitle', 'mediaType', 'description', 'coverUrl',
            'screenshotCount', 'episodeCount', 'favourite', 'updatedAt', 'createdAt',
        ):
            self.assertIn(key, sample)
        self.assertEqual(len(self.tool_ok('list_anime', {'limit': 1})), 1)
        filtered = self.tool_ok('list_anime', {'query': 'Neon'})
        self.assertEqual([item['id'] for item in filtered], [str(self.neon.pk)])

        detail = self.tool_ok('get_anime', {'animeId': str(self.edo.pk)})
        self.assertEqual(detail['anime']['id'], str(self.edo.pk))
        self.assertEqual(detail['anime']['title'], 'Shadows of Edo')
        self.assertEqual(len(detail['episodes']), 2)
        self.assertEqual(
            {ep['id'] for ep in detail['episodes']},
            {str(self.edo_ep1.pk), str(self.edo_ep2.pk)},
        )
        self.assertEqual(detail['episodes'][0]['animeId'], str(self.edo.pk))

        # Integer ids are accepted too.
        by_int = self.tool_ok('get_anime', {'animeId': self.neon.pk})
        self.assertEqual(by_int['anime']['id'], str(self.neon.pk))

    def test_get_anime_missing_or_invalid(self):
        self.assertIn('not found', self.tool_error('get_anime', {'animeId': 999999}).lower())
        self.assertTrue(self.call_tool('get_anime', {})['isError'])
        self.assertTrue(self.call_tool('get_anime', {'animeId': 'abc'})['isError'])
        self.assertTrue(self.call_tool('get_anime', {'animeId': True})['isError'])
        self.assertTrue(self.call_tool('list_anime', {'limit': 101})['isError'])
        self.assertTrue(self.call_tool('list_anime', {'limit': 0})['isError'])
        self.assertTrue(self.call_tool('list_anime', {'query': 5})['isError'])

    def test_list_and_get_collections(self):
        collections = self.tool_ok('list_collections')
        self.assertIsInstance(collections, list)
        self.assertEqual(len(collections), 2)
        sample = collections[0]
        for key in ('id', 'name', 'description', 'coverUrl', 'screenshotIds', 'createdAt', 'updatedAt'):
            self.assertIn(key, sample)
        self.assertEqual(len(self.tool_ok('list_collections', {'limit': 1})), 1)
        self.assertTrue(self.call_tool('list_collections', {'limit': 0})['isError'])

        detail = self.tool_ok('get_collection', {'collectionId': str(self.cinematic.pk)})
        self.assertEqual(detail['id'], str(self.cinematic.pk))
        self.assertEqual(detail['name'], 'Favourite Cinematic Cuts')
        self.assertEqual(
            set(detail['screenshotIds']), {str(self.img_rain.pk), str(self.img_neon.pk)}
        )
        self.assertIn(
            'not found',
            self.tool_error('get_collection', {'collectionId': 999999}).lower(),
        )
        self.assertTrue(self.call_tool('get_collection', {})['isError'])

    def test_list_cuts_filters_and_pagination(self):
        all_cuts = self.tool_ok('list_cuts')
        self.assertEqual(len(all_cuts), 3)
        self.assertEqual(
            {item['id'] for item in all_cuts},
            {str(self.img_rain.pk), str(self.img_shrine.pk), str(self.img_neon.pk)},
        )
        sample = all_cuts[0]
        for key in (
            'id', 'animeId', 'episodeId', 'title', 'sceneTitle', 'characters',
            'tags', 'notes', 'favourite', 'thumbUrl', 'originalUrl',
        ):
            self.assertIn(key, sample)

        def ids(arguments):
            return {item['id'] for item in self.tool_ok('list_cuts', arguments)}

        self.assertEqual(ids({'animeId': str(self.edo.pk)}), {str(self.img_rain.pk), str(self.img_shrine.pk)})
        self.assertEqual(ids({'episodeId': self.edo_ep1.pk}), {str(self.img_rain.pk)})
        self.assertEqual(
            ids({'collectionId': str(self.cinematic.pk)}),
            {str(self.img_rain.pk), str(self.img_neon.pk)},
        )
        self.assertEqual(ids({'favourite': True}), {str(self.img_rain.pk), str(self.img_neon.pk)})
        self.assertEqual(ids({'favourite': False}), {str(self.img_shrine.pk)})
        self.assertEqual(ids({'tag': 'night'}), {str(self.img_rain.pk), str(self.img_shrine.pk)})
        self.assertEqual(ids({'query': 'Alley'}), {str(self.img_neon.pk)})
        self.assertEqual(ids({'query': 'Chase'}), {str(self.img_neon.pk)})

        page = self.tool_ok('list_cuts', {'limit': 1, 'offset': 1})
        self.assertEqual(len(page), 1)
        self.assertEqual(self.tool_ok('list_cuts', {'offset': 100}), [])

    def test_list_cuts_validation(self):
        for args in (
            {'limit': 0},
            {'limit': 101},
            {'limit': True},
            {'offset': -1},
            {'offset': '1'},
            {'favourite': 'true'},
            {'animeId': 'abc'},
            {'animeId': True},
            {'tag': 5},
            {'query': 5},
        ):
            self.assertTrue(self.call_tool('list_cuts', args)['isError'], args)

    def test_get_cut(self):
        data = self.tool_ok('get_cut', {'cutId': str(self.img_rain.pk)})
        self.assertEqual(data['id'], str(self.img_rain.pk))
        self.assertEqual(data['title'], 'Rain on Stone')
        self.assertEqual(data['sceneTitle'], 'Opening')
        self.assertEqual(data['characters'], ['Ren'])
        self.assertEqual(set(data['tags']), {'rain', 'night'})
        self.assertTrue(data['favourite'])
        self.assertEqual(data['thumbUrl'], 'https://example.com/rain-thumb.jpg')

        self.assertIn('not found', self.tool_error('get_cut', {'cutId': 999999}).lower())
        self.assertTrue(self.call_tool('get_cut', {})['isError'])
        self.assertTrue(self.call_tool('get_cut', {'cutId': 'nope'})['isError'])

    def test_create_collection(self):
        data = self.tool_ok(
            'create_collection',
            {
                'name': '  New Shelf  ',
                'description': 'Created via MCP',
                'coverUrl': 'https://example.com/cover.jpg',
            },
        )
        self.assertEqual(data['name'], 'New Shelf')
        self.assertEqual(data['description'], 'Created via MCP')
        self.assertEqual(data['coverUrl'], 'https://example.com/cover.jpg')
        collection = Collection.objects.get(pk=int(data['id']))
        self.assertEqual(collection.owner, self.owner)
        self.assertEqual(collection.name, 'New Shelf')

        # A token belonging to the other member creates collections for them.
        _other_token, other_raw = self.issue_token(self.other, 'Other agent')
        other_data = self.tool_ok(
            'create_collection', {'name': 'Miyu Shelf'}, token=other_raw
        )
        self.assertEqual(Collection.objects.get(pk=int(other_data['id'])).owner, self.other)

        # Validation failures are tool errors, not created rows.
        before = Collection.objects.count()
        for args in (
            {},
            {'name': '   '},
            {'name': 'x' * 256},
            {'name': 123},
            {'name': 'Bad URL', 'coverUrl': 'not a url'},
            {'name': 'Bad scheme', 'coverUrl': 'ftp://example.com/cover.jpg'},
            {'name': 'Bad type', 'coverUrl': 5},
            {'name': 'Bad description', 'description': 5},
            {'name': 'Extra', 'unknown': True},
        ):
            self.tool_error('create_collection', args)
        self.assertEqual(Collection.objects.count(), before)

    def test_add_cut_to_collection(self):
        old = timezone.now() - timedelta(days=1)
        Collection.objects.filter(pk=self.cinematic.pk).update(updated_at=old)

        data = self.tool_ok(
            'add_cut_to_collection',
            {'collectionId': self.cinematic.pk, 'cutId': str(self.img_shrine.pk)},
        )
        self.assertIn(str(self.img_shrine.pk), data['screenshotIds'])
        self.assertIn(str(self.img_rain.pk), data['screenshotIds'])
        self.assertTrue(
            CollectionImage.objects.filter(
                collection=self.cinematic, image=self.img_shrine
            ).exists()
        )
        self.cinematic.refresh_from_db()
        self.assertGreater(self.cinematic.updated_at, old)

        # Adding the same cut twice is idempotent.
        self.tool_ok(
            'add_cut_to_collection',
            {'collectionId': str(self.cinematic.pk), 'cutId': self.img_shrine.pk},
        )
        self.assertEqual(
            CollectionImage.objects.filter(
                collection=self.cinematic, image=self.img_shrine
            ).count(),
            1,
        )

        self.assertIn(
            'not found',
            self.tool_error(
                'add_cut_to_collection',
                {'collectionId': 999999, 'cutId': self.img_rain.pk},
            ).lower(),
        )
        self.assertIn(
            'not found',
            self.tool_error(
                'add_cut_to_collection',
                {'collectionId': self.cinematic.pk, 'cutId': 999999},
            ).lower(),
        )
        for args in ({}, {'collectionId': self.cinematic.pk}, {'cutId': self.img_rain.pk}):
            self.assertTrue(self.call_tool('add_cut_to_collection', args)['isError'])

    def test_remove_cut_from_collection(self):
        old = timezone.now() - timedelta(days=1)
        Collection.objects.filter(pk=self.cinematic.pk).update(updated_at=old)

        data = self.tool_ok(
            'remove_cut_from_collection',
            {'collectionId': self.cinematic.pk, 'cutId': self.img_rain.pk},
        )
        self.assertNotIn(str(self.img_rain.pk), data['screenshotIds'])
        self.assertIn(str(self.img_neon.pk), data['screenshotIds'])
        self.assertFalse(
            CollectionImage.objects.filter(
                collection=self.cinematic, image=self.img_rain
            ).exists()
        )
        self.cinematic.refresh_from_db()
        self.assertGreater(self.cinematic.updated_at, old)

        self.assertIn(
            'not found',
            self.tool_error(
                'remove_cut_from_collection',
                {'collectionId': 999999, 'cutId': self.img_rain.pk},
            ).lower(),
        )
        self.assertIn(
            'not found',
            self.tool_error(
                'remove_cut_from_collection',
                {'collectionId': self.cinematic.pk, 'cutId': 999999},
            ).lower(),
        )
        self.assertTrue(self.call_tool('remove_cut_from_collection', {})['isError'])

    def test_update_cut_fields_tags_characters_and_favourite(self):
        long_tag = 't' * 120
        data = self.tool_ok(
            'update_cut',
            {
                'cutId': str(self.img_rain.pk),
                'title': 'New Title',
                'sceneTitle': 'New Scene',
                'notes': 'Updated notes',
                'timecode': '12:34',
                'tags': ['Action', 'rain', 'rain', '  Dream  ', long_tag],
                'characters': 'Ren, Yuki,  Ren ',
                'favourite': False,
            },
        )
        self.assertEqual(data['id'], str(self.img_rain.pk))
        self.assertEqual(data['title'], 'New Title')
        self.assertEqual(data['sceneTitle'], 'New Scene')
        self.assertEqual(data['notes'], 'Updated notes')
        self.assertEqual(data['timecode'], '12:34')
        self.assertFalse(data['favourite'])
        self.assertEqual(data['characters'], ['Ren', 'Yuki', 'Ren'])
        self.assertEqual(
            set(data['tags']), {'Action', 'rain', 'Dream', 't' * 100}
        )
        self.img_rain.refresh_from_db()
        self.assertEqual(self.img_rain.title, 'New Title')
        self.assertEqual(self.img_rain.scene_title, 'New Scene')
        self.assertEqual(self.img_rain.notes, 'Updated notes')
        self.assertEqual(self.img_rain.timecode, '12:34')
        self.assertFalse(self.img_rain.favourite)
        self.assertEqual(self.img_rain.characters, ['Ren', 'Yuki', 'Ren'])
        self.assertTrue(Tag.objects.filter(name='t' * 100).exists())
        self.assertFalse(Tag.objects.filter(name='t' * 120).exists())
        self.assertEqual(
            set(self.img_rain.tags.values_list('name', flat=True)),
            {'Action', 'rain', 'Dream', 't' * 100},
        )

        # Comma-separated tags, list characters and truncation.
        data = self.tool_ok(
            'update_cut',
            {
                'cutId': self.img_rain.pk,
                'title': 'x' * 300,
                'timecode': '12345678901234567890',
                'tags': 'night, action, , night',
                'characters': ['Kai', '  Mira  ', ''],
            },
        )
        self.assertEqual(len(data['title']), 255)
        self.assertEqual(len(data['timecode']), 16)
        self.assertEqual(set(data['tags']), {'night', 'action'})
        self.assertEqual(data['characters'], ['Kai', 'Mira'])
        self.img_rain.refresh_from_db()
        self.assertEqual(self.img_rain.title, 'x' * 255)
        self.assertEqual(self.img_rain.timecode, '12345678901234567890'[:16])

        # Empty tags clears them.
        cleared = self.tool_ok('update_cut', {'cutId': self.img_rain.pk, 'tags': []})
        self.assertEqual(cleared['tags'], [])

    def test_update_cut_validation_errors_do_not_partially_apply(self):
        before = {
            'title': self.img_neon.title,
            'scene_title': self.img_neon.scene_title,
            'favourite': self.img_neon.favourite,
            'tags': set(self.img_neon.tags.values_list('name', flat=True)),
        }
        for args in (
            {},
            {'cutId': 999999, 'title': 'Missing'},
            {'cutId': self.img_neon.pk, 'title': 5},
            {'cutId': self.img_neon.pk, 'sceneTitle': 5},
            {'cutId': self.img_neon.pk, 'notes': None},
            {'cutId': self.img_neon.pk, 'timecode': 5},
            {'cutId': self.img_neon.pk, 'tags': [1, 2]},
            {'cutId': self.img_neon.pk, 'tags': 5},
            {'cutId': self.img_neon.pk, 'characters': [True]},
            {'cutId': self.img_neon.pk, 'characters': 5},
            {'cutId': self.img_neon.pk, 'favourite': 'yes'},
            # A valid field combined with an invalid one must not partially save.
            {'cutId': self.img_neon.pk, 'title': 'Should Not Stick', 'favourite': 'yes'},
            {'cutId': self.img_neon.pk, 'title': 'Should Not Stick', 'tags': [1, 2]},
            {'cutId': self.img_neon.pk, 'unknown': 'x'},
        ):
            self.tool_error('update_cut', args)

        self.img_neon.refresh_from_db()
        self.assertEqual(self.img_neon.title, before['title'])
        self.assertEqual(self.img_neon.scene_title, before['scene_title'])
        self.assertEqual(self.img_neon.favourite, before['favourite'])
        self.assertEqual(
            set(self.img_neon.tags.values_list('name', flat=True)), before['tags']
        )

    def test_modern_tools_call_result_type_for_errors_too(self):
        result = self.call_tool(
            'get_cut',
            {'cutId': 999999},
            headers={'HTTP_MCP_PROTOCOL_VERSION': '2026-07-28'},
        )
        self.assertTrue(result['isError'])
        self.assertEqual(result['resultType'], 'complete')
