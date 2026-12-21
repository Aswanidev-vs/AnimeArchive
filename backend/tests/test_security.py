"""Security regression tests for issues #55-#59.

Covers: fail-closed DJANGO_SECRET_KEY validation, Drive preview signature
expiry/domain separation, signed local media + private preview cache, the
anonymous cross-origin write guard, and anonymous write attribution.
"""

import os
import time
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.core import signing
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from archive.media_access import build_media_path, verify_media_access
from archive.models import Collection, CollectionImage, Image
from archive.tests import ArchiveBase, make_png
from config.security import PLACEHOLDER_SECRET_KEYS, require_secret_key
from gdrive import services as drive_services


class SecretKeyValidationTests(TestCase):
    def test_missing_and_blank_keys_are_rejected(self):
        for value in (None, '', '   '):
            with self.assertRaises(ImproperlyConfigured):
                require_secret_key(value)

    def test_known_placeholder_and_insecure_defaults_are_rejected(self):
        values = set(PLACEHOLDER_SECRET_KEYS) | {
            'change-me-anything',
            'DJANGO-INSECURE-abc123',
        }
        for value in values:
            with self.assertRaises(ImproperlyConfigured, msg=value):
                require_secret_key(value)

    def test_unique_key_is_accepted_and_trimmed(self):
        self.assertEqual(require_secret_key('  unique-key-123  '), 'unique-key-123')

    def test_running_settings_use_a_configured_secret(self):
        self.assertNotIn(settings.SECRET_KEY.lower(), PLACEHOLDER_SECRET_KEYS)
        self.assertFalse(settings.SECRET_KEY.startswith('django-insecure-'))
        self.assertTrue(settings.SECRET_KEY)


class DrivePreviewSignatureTests(TestCase):
    def test_signature_requires_explicit_unexpired_expiry(self):
        expires = int(time.time()) + 600
        token = drive_services.sign_drive_preview('file-x', expires_at=expires)

        self.assertTrue(
            drive_services.verify_drive_preview('file-x', token, expires_at=expires)
        )
        # Removing the exp query parameter must not verify via a legacy path.
        self.assertFalse(drive_services.verify_drive_preview('file-x', token))
        self.assertFalse(drive_services.verify_drive_preview('file-x', token, expires_at=None))
        # Tampered / mismatched inputs are rejected.
        self.assertFalse(
            drive_services.verify_drive_preview('file-x', token + 'x', expires_at=expires)
        )
        self.assertFalse(
            drive_services.verify_drive_preview('file-x', token, expires_at=expires + 60)
        )
        self.assertFalse(
            drive_services.verify_drive_preview('other-file', token, expires_at=expires)
        )

        past = int(time.time()) - 10
        expired = drive_services.sign_drive_preview('file-x', expires_at=past)
        self.assertFalse(
            drive_services.verify_drive_preview('file-x', expired, expires_at=past)
        )

    def test_legacy_salt_and_timestamp_tokens_are_rejected(self):
        expires = int(time.time()) + 600
        legacy_signer_token = signing.Signer(salt='gdrive.preview').sign(
            f'file-x:{expires}'
        )
        legacy_timestamp_token = signing.TimestampSigner(salt='gdrive.preview').sign(
            'file-x'
        )
        self.assertFalse(
            drive_services.verify_drive_preview(
                'file-x', legacy_signer_token, expires_at=expires
            )
        )
        self.assertFalse(
            drive_services.verify_drive_preview(
                'file-x', legacy_timestamp_token, expires_at=expires
            )
        )
        self.assertFalse(
            drive_services.verify_drive_preview('file-x', legacy_timestamp_token)
        )

    def test_signature_from_a_different_secret_key_is_rejected(self):
        expires = int(time.time()) + 600
        with override_settings(SECRET_KEY='a-completely-different-signing-key'):
            foreign_token = drive_services.sign_drive_preview(
                'file-x', expires_at=expires
            )
        self.assertFalse(
            drive_services.verify_drive_preview(
                'file-x', foreign_token, expires_at=expires
            )
        )


class DrivePreviewEndpointSecurityTests(ArchiveBase):
    def setUp(self):
        super().setUp()
        from gdrive.models import GoogleDriveConnection, Screenshot

        connection = GoogleDriveConnection.objects.create(
            user=self.owner,
            google_account_id='g-preview',
            google_email='owner@example.com',
            is_connected=True,
        )
        Screenshot.objects.create(
            connection=connection,
            uploaded_by=self.owner,
            google_file_id='file-view',
            filename='frame.png',
            mime_type='image/png',
            status='available',
        )
        drive_services.store_cached_drive_bytes('file-view', b'cached-bytes')

    def _path(self, url):
        split = urlsplit(url)
        return f'{split.path}?{split.query}'

    def test_valid_signed_preview_serves_cached_bytes(self):
        expires = int(time.time()) + 600
        url = drive_services.build_drive_preview_path('file-view', expires_at=expires)
        res = self.client.get(self._path(url))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(b''.join(res.streaming_content), b'cached-bytes')

    def test_stripped_exp_is_rejected(self):
        expires = int(time.time()) + 600
        url = drive_services.build_drive_preview_path('file-view', expires_at=expires)
        sig = parse_qs(urlsplit(url).query)['sig'][0]
        res = self.client.get(f'/api/drive/files/file-view/preview/?sig={sig}')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.content)

    def test_expired_and_tampered_previews_are_rejected(self):
        past = int(time.time()) - 10
        expired_url = drive_services.build_drive_preview_path(
            'file-view', expires_at=past
        )
        res = self.client.get(self._path(expired_url))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.content)

        future = int(time.time()) + 600
        valid_url = drive_services.build_drive_preview_path(
            'file-view', expires_at=future
        )
        tampered = self._path(valid_url).replace('sig=', 'sig=x')
        res = self.client.get(tampered)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.content)


class SignedMediaAccessTests(ArchiveBase):
    def _upload_local(self):
        res = self.upload_frame()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        return res.json()

    def _path(self, url):
        split = urlsplit(url)
        return f'{split.path}?{split.query}'

    def test_local_media_urls_are_signed_and_served_privately(self):
        uploaded = self._upload_local()
        thumb_url = uploaded['thumbUrl']
        self.assertIn('/media/thumbnails/', thumb_url)
        self.assertIn('?exp=', thumb_url)
        self.assertIn('&sig=', thumb_url)

        res = self.client.get(self._path(thumb_url))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('private', res['Cache-Control'])
        self.assertNotIn('public', res['Cache-Control'])
        self.assertNotIn('immutable', res['Cache-Control'])

    def test_unsigned_expired_and_tampered_media_links_are_rejected(self):
        uploaded = self._upload_local()
        image = Image.objects.get(pk=uploaded['id'])
        name = image.thumbnail.name

        unsigned = self.client.get(f'/media/{name}')
        self.assertEqual(unsigned.status_code, status.HTTP_403_FORBIDDEN)

        past = int(time.time()) - 10
        expired = build_media_path(name, expires_at=past)
        res = self.client.get(expired)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        valid = build_media_path(name)
        self.assertTrue(verify_media_access(name, *parse_qs(
            urlsplit(valid).query)['exp'] + parse_qs(urlsplit(valid).query)['sig']))
        tampered = valid.replace('sig=', 'sig=x')
        res = self.client.get(tampered)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_default_preview_cache_is_outside_media_root(self):
        from pathlib import Path

        with override_settings(DRIVE_PREVIEW_CACHE_DIR=''):
            cache_dir = drive_services._preview_cache_dir().resolve()
        media_root = Path(settings.MEDIA_ROOT).resolve()
        self.assertFalse(cache_dir.is_relative_to(media_root), cache_dir)
        self.assertFalse(
            os.path.abspath(settings.DRIVE_PREVIEW_CACHE_DIR).startswith(
                os.path.abspath(settings.MEDIA_ROOT) + os.sep
            )
        )

    def test_cached_drive_bytes_are_not_served_through_media(self):
        drive_services.store_cached_drive_bytes('blocked-file', b'secret-bytes')
        # A stale legacy cache file under MEDIA_ROOT must be refused too, even
        # with a signed URL, because the prefix is blocked outright.
        legacy_dir = os.path.join(self.media_dir, 'drive-cache', 'ab')
        os.makedirs(legacy_dir, exist_ok=True)
        legacy_name = os.path.join(legacy_dir, 'deadbeef')
        with open(legacy_name, 'wb') as handle:
            handle.write(b'legacy-bytes')

        self.assertEqual(
            self.client.get('/media/drive-cache/ab/deadbeef').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        signed = build_media_path('drive-cache/ab/deadbeef')
        self.assertEqual(
            self.client.get(signed).status_code, status.HTTP_404_NOT_FOUND
        )
        # An expired Drive preview link cannot reach the cached bytes either.
        past = int(time.time()) - 10
        expired = drive_services.build_drive_preview_path(
            'blocked-file', expires_at=past
        )
        self.assertEqual(
            self.client.get(expired).status_code, status.HTTP_403_FORBIDDEN
        )


class AnonymousWriteGuardTests(ArchiveBase):
    def test_cross_origin_anonymous_form_mutations_are_rejected(self):
        before = Image.objects.get(pk=self.img_rain.pk).favourite
        res = self.client.post(
            f'/api/screenshots/{self.img_rain.pk}/toggle_favourite/',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.content)
        self.assertEqual(res.json()['code'], 'CSRF_FAILED')
        self.assertEqual(Image.objects.get(pk=self.img_rain.pk).favourite, before)

        res = self.client.post(
            f'/api/collections/{self.cinematic.pk}/add_image/',
            {'imageId': str(self.img_shrine.pk)},
            format='multipart',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.content)
        self.assertFalse(
            CollectionImage.objects.filter(
                collection=self.cinematic, image=self.img_shrine
            ).exists()
        )

        # Simple urlencoded form and JSON requests from an untrusted origin are
        # rejected the same way.
        res = self.client.post(
            f'/api/collections/{self.cinematic.pk}/add_image/',
            'imageId=' + str(self.img_shrine.pk),
            content_type='application/x-www-form-urlencoded',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.content)
        res = self.client.post(
            f'/api/collections/{self.cinematic.pk}/add_image/',
            {'imageId': str(self.img_shrine.pk)},
            format='json',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.content)
        self.assertFalse(
            CollectionImage.objects.filter(
                collection=self.cinematic, image=self.img_shrine
            ).exists()
        )

    def test_null_origin_and_untrusted_referer_are_rejected(self):
        res = self.client.post(
            f'/api/screenshots/{self.img_rain.pk}/toggle_favourite/',
            HTTP_ORIGIN='null',
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        res = self.client.post(
            f'/api/screenshots/{self.img_rain.pk}/toggle_favourite/',
            HTTP_REFERER='https://evil.example/page',
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_csrftoken_cookie_must_be_echoed_by_anonymous_clients(self):
        url = f'/api/screenshots/{self.img_rain.pk}/toggle_favourite/'
        # Django's real csrftoken is 64 chars; shorter values get rotated.
        token = 'c' * 64
        self.client.cookies['csrftoken'] = token
        res = self.client.post(url)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        res = self.client.post(url, HTTP_X_CSRFTOKEN='wrong')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        res = self.client.post(url, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)

    def test_trusted_and_non_browser_mutations_still_work(self):
        url = f'/api/screenshots/{self.img_rain.pk}/toggle_favourite/'
        res = self.client.post(url, HTTP_ORIGIN='http://localhost:3000')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        res = self.client.post(url, HTTP_ORIGIN='http://testserver')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        res = self.client.post(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        # JSON from a trusted origin and a simple urlencoded form from one both pass.
        res = self.client.post(url, {}, format='json', HTTP_ORIGIN='http://localhost:3000')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        res = self.client.post(
            url,
            '',
            content_type='application/x-www-form-urlencoded',
            HTTP_ORIGIN='http://localhost:3000',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)

        upload = self.client.post(
            '/api/screenshots/',
            {
                'original': make_png(),
                'animeId': str(self.edo.pk),
                'title': 'Trusted Origin Frame',
            },
            format='multipart',
            HTTP_ORIGIN='http://localhost:3000',
        )
        self.assertEqual(upload.status_code, status.HTTP_201_CREATED, upload.content)

    def test_authenticated_session_csrf_is_enforced(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.owner)
        url = f'/api/screenshots/{self.img_rain.pk}/toggle_favourite/'
        before = Image.objects.get(pk=self.img_rain.pk).favourite

        res = client.post(url)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.content)
        self.assertEqual(Image.objects.get(pk=self.img_rain.pk).favourite, before)

        client.get('/api/auth/app-session/')
        token = client.cookies['csrftoken'].value
        res = client.post(url, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)


class AnonymousWriteAttributionTests(ArchiveBase):
    def _connect_owner_drive(self, google_account_id='g-owner-write'):
        from gdrive.models import GoogleDriveConnection

        return GoogleDriveConnection.objects.create(
            user=self.owner,
            google_account_id=google_account_id,
            google_email='owner@example.com',
            drive_folder_id='folder-owner-write',
            is_connected=True,
        )

    def test_anonymous_upload_never_touches_the_owner_drive(self):
        self._connect_owner_drive()
        with mock.patch('gdrive.services.upload_screenshot') as upload_screenshot:
            res = self.upload_frame(animeId=None, seriesName='Anon Show', episodeNumber=1)

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        upload_screenshot.assert_not_called()
        image = Image.objects.get(pk=res.json()['id'])
        self.assertIsNone(image.uploaded_by_id)
        providers = set(
            image.locations.values_list('storage_account__provider', flat=True)
        )
        self.assertEqual(providers, {'local'})

    def test_request_user_normalisation_never_passes_anonymous_users(self):
        from types import SimpleNamespace

        from django.contrib.auth.models import AnonymousUser

        from archive.views import _authenticated_user

        self.assertIsNone(_authenticated_user(SimpleNamespace(user=None)))
        self.assertIsNone(_authenticated_user(SimpleNamespace(user=AnonymousUser())))
        self.assertEqual(
            _authenticated_user(SimpleNamespace(user=self.owner)), self.owner
        )

    def test_anonymous_collection_cover_stays_local_and_ownerless(self):
        self._connect_owner_drive()
        with mock.patch('gdrive.services.upload_screenshot') as upload_screenshot:
            res = self.client.post(
                '/api/collections/',
                {'name': 'Anon Vault', 'cover': make_png('cover.png')},
                format='multipart',
            )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        upload_screenshot.assert_not_called()
        collection = Collection.objects.get(pk=res.json()['id'])
        self.assertIsNone(collection.owner_id)
        self.assertTrue(collection.cover_file)
        self.assertEqual(collection.cover_drive_file_id, '')

    def test_anonymous_import_leaves_collections_ownerless(self):
        self._connect_owner_drive()
        payload = {
            'anime': [],
            'episodes': [],
            'tags': [],
            'collections': [{'name': 'Anon Shelf', 'description': ''}],
            'images': [],
        }
        res = self.client.post('/api/import/', payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertIsNone(Collection.objects.get(name='Anon Shelf').owner_id)

    def test_authenticated_upload_uses_only_the_requesters_drive(self):
        owner_connection = self._connect_owner_drive()
        from gdrive.models import GoogleDriveConnection

        collaborator_connection = GoogleDriveConnection.objects.create(
            user=self.collab,
            google_account_id='g-collab-write',
            google_email='collab@example.com',
            drive_folder_id='folder-collab',
            is_connected=True,
        )
        uploaded = []

        def fake_upload(connection, user, file_obj, filename, mime_type,
                        description='', tags='', series_name=''):
            from types import SimpleNamespace

            uploaded.append((connection.pk, user.pk))
            return SimpleNamespace(google_file_id='drive-auth-1')

        self.client.force_authenticate(user=self.collab)
        with mock.patch('gdrive.services.upload_screenshot', fake_upload):
            res = self.upload_frame()

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(uploaded, [(collaborator_connection.pk, self.collab.pk)])
        self.assertNotEqual(uploaded[0][0], owner_connection.pk)
        image = Image.objects.get(pk=res.json()['id'])
        self.assertEqual(image.uploaded_by_id, self.collab.pk)
