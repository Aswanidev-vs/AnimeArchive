"""OAuth endpoint tests: login, callback, status, disconnect."""

from unittest import mock

from django.conf import settings
from django.core.checks import run_checks
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from archive.models import Anime, Collection, Image
from gdrive import services
from gdrive.models import (
    GalleryMember,
    GoogleDriveConnection,
    OAuthState,
    UploadRecord,
)
from storage.models import ImageLocation, StorageAccount

from .fakes import (
    CALLBACK_URL,
    DISCONNECT_URL,
    LOGIN_URL,
    STATUS_URL,
    FakeFlow,
    GDriveTestCase,
    connect_user,
    make_screenshot,
    response_payload,
)


class _DummyUrlopenResponse:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, *args, **kwargs):
        return b'{}'


def _fake_urlopen(*args, **kwargs):
    return _DummyUrlopenResponse()


class _InvalidGrantError(Exception):
    error = 'invalid_grant'


class OAuthEndpointTests(GDriveTestCase):
    def setUp(self):
        super().setUp()
        self.fake = self.make_service(folder_ids=['folder-haru', 'folder-miyu'])
        self.patch_drive_service(self.fake)
        self.patch_credentials()
        self.verify_mock = self.patch_oauth(
            {'sub': 'g-haru', 'email': 'haru@example.com'})

    def _callback(self, user, state, code='auth-code'):
        self.client.force_authenticate(user=user)
        return self.client.get(CALLBACK_URL, {'code': code, 'state': state})

    def test_login_returns_url_and_stores_state(self):
        self.client.force_authenticate(user=self.haruki)
        response = self.client.get(LOGIN_URL)
        self.assertEqual(response.status_code, 200, response_payload(response))
        payload = response_payload(response)
        authorization_url = payload.get('authorization_url', '')
        self.assertIn('accounts.google.com', authorization_url)
        self.assertIn('access_type=offline', authorization_url)
        self.assertTrue(OAuthState.objects.filter(user=self.haruki).exists())
        state_row = OAuthState.objects.get(user=self.haruki)
        self.assertEqual(len(state_row.browser_nonce_hash), 64)
        cookie = response.cookies['aa_google_oauth_nonce']
        self.assertEqual(cookie['path'], '/api/auth/google/')
        self.assertEqual(cookie['samesite'], 'Lax')
        self.assertIn('httponly', cookie)

        self.assertEqual(
            FakeFlow.instances[-1].scopes,
            [
                'openid',
                'https://www.googleapis.com/auth/userinfo.email',
                'https://www.googleapis.com/auth/userinfo.profile',
                'https://www.googleapis.com/auth/drive.file',
            ],
        )

    def test_login_requires_auth(self):
        response = self.client.get(LOGIN_URL)
        self.assertIn(response.status_code, (401, 403))

    @override_settings(
        SESSION_COOKIE_SAMESITE='None',
        SESSION_COOKIE_SECURE=True,
        CSRF_COOKIE_SAMESITE='None',
        CSRF_COOKIE_SECURE=True,
    )
    def test_login_nonce_cookie_carries_cross_site_policy(self):
        # Hosted web/API subdomains are cross-site; a Lax nonce cookie is
        # dropped or never stored by the browser, so the callback's browser
        # nonce check fails with "Invalid or expired OAuth state".
        self.client.force_authenticate(user=self.haruki)
        response = self.client.get(LOGIN_URL)
        self.assertEqual(response.status_code, 200, response_payload(response))
        cookie = response.cookies['aa_google_oauth_nonce']
        self.assertEqual(cookie['samesite'], 'None')
        self.assertTrue(cookie['secure'])
        self.assertIn('httponly', cookie)

    def test_callback_success_creates_connection_and_folder(self):
        state, _ = self.login_state(self.haruki)
        FakeFlow.next_refresh_token = 'rt-new'

        response = self._callback(self.haruki, state)
        self.assertEqual(response.status_code, 200, response_payload(response))
        payload = response_payload(response)
        self.assertTrue(payload.get('connected'))
        self.assertNotIn('google_email', payload)
        self.assertNotIn('haru@example.com', str(payload))
        self.assertEqual(payload.get('google_account_id'), 'g-haru')

        connection = GoogleDriveConnection.objects.get(user=self.haruki)
        raw_access = (
            GoogleDriveConnection.objects.filter(pk=connection.pk)
            .values_list('access_token', flat=True).get()
        )
        raw_refresh = (
            GoogleDriveConnection.objects.filter(pk=connection.pk)
            .values_list('refresh_token', flat=True).get()
        )
        self.assertNotEqual(raw_access, 'ya29.test')
        self.assertNotEqual(raw_refresh, 'rt-new')
        self.assertTrue(raw_access)
        self.assertTrue(raw_refresh)
        self.assertEqual(connection.get_access_token(), 'ya29.test')
        self.assertEqual(connection.get_refresh_token(), 'rt-new')
        self.assertTrue(connection.drive_folder_id)
        self.assertTrue(GalleryMember.objects.filter(user=self.haruki).exists())
        self.assertEqual(
            FakeFlow.instances[-1]._init_kwargs.get('code_verifier'),
            'test-verifier',
        )
        # State is one-time use.
        self.assertFalse(OAuthState.objects.filter(state=state).exists())

    def test_callback_invalid_state_rejected(self):
        response = self._callback(self.haruki, 'bogus-state')
        self.assert_error_response(response, 400, 'INVALID_OAUTH_STATE')
        self.assertFalse(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())

    def test_callback_invalid_google_code_is_actionable(self):
        state, _ = self.login_state(self.haruki)
        with mock.patch.object(
            FakeFlow,
            'fetch_token',
            side_effect=_InvalidGrantError('authorization code was already used'),
        ):
            response = self._callback(self.haruki, state)

        self.assert_error_response(response, 400, 'GOOGLE_AUTH_CODE_INVALID')

    def test_callback_same_browser_cookie_binds_to_state_owner(self):
        # The browser arrives from Google without our session cookie (the
        # redirect host differs from the app host), but it does carry the
        # browser-nonce cookie set at login. That cookie plus the state row
        # bind the connection to miyu, the state owner — no session needed.
        victim = APIClient()
        victim.force_authenticate(user=self.miyu)
        login_response = victim.get(LOGIN_URL)
        self.assertEqual(
            login_response.status_code, 200, response_payload(login_response))
        state = OAuthState.objects.filter(user=self.miyu).order_by('-id').first().state
        # Even if a different app session happens to call the callback, the
        # browser cookie + state row (miyu) decide ownership, not the caller.
        victim.force_authenticate(user=self.haruki)
        response = victim.get(
            CALLBACK_URL, {'code': 'fake-code', 'state': state})
        self.assertEqual(response.status_code, 200, response_payload(response))
        self.assertTrue(
            GoogleDriveConnection.objects.filter(user=self.miyu).exists())
        self.assertFalse(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())

    def test_callback_cross_session_rejected_and_consumes_state(self):
        # A leaked/attacker-used state presented from a different browser
        # (no login cookie) must fail and burn the state, creating nothing.
        victim = APIClient()
        victim.force_authenticate(user=self.miyu)
        victim.get(LOGIN_URL)
        state = OAuthState.objects.filter(user=self.miyu).order_by('-id').first().state

        attacker = APIClient()
        attacker.force_authenticate(user=self.haruki)
        response = attacker.get(
            CALLBACK_URL, {'code': 'fake-code', 'state': state})
        self.assert_error_response(response, 400, 'INVALID_OAUTH_STATE')
        self.assertFalse(
            GoogleDriveConnection.objects.filter(user=self.miyu).exists())
        self.assertFalse(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())
        self.assertFalse(OAuthState.objects.filter(state=state).exists())

    def test_callback_tampered_browser_cookie_rejected(self):
        state, _ = self.login_state(self.haruki)
        attacker = APIClient()
        attacker.cookies['aa_google_oauth_nonce'] = 'tampered:value'
        response = attacker.get(
            CALLBACK_URL, {'code': 'fake-code', 'state': state})
        self.assert_error_response(response, 400, 'INVALID_OAUTH_STATE')
        self.assertFalse(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())
        self.assertFalse(OAuthState.objects.filter(state=state).exists())

    def test_other_browser_error_callback_does_not_consume_state(self):
        # access_denied from a browser without the nonce cookie must not
        # burn the initiating browser's pending state.
        state, _ = self.login_state(self.haruki)
        other = APIClient()
        response = other.get(
            CALLBACK_URL, {'error': 'access_denied', 'state': state})
        self.assert_error_response(response, 400, 'GOOGLE_ACCESS_DENIED')
        self.assertTrue(OAuthState.objects.filter(state=state).exists())

        response = self._callback(self.haruki, state)
        self.assertEqual(response.status_code, 200, response_payload(response))
        self.assertTrue(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())

    def test_callback_anonymous_without_browser_cookie_rejected(self):
        # Valid state, but this browser never did the login step: reject.
        state, _ = self.login_state(self.haruki)
        anonymous = APIClient()
        response = anonymous.get(
            CALLBACK_URL, {'code': 'fake-code', 'state': state})
        self.assert_error_response(response, 400, 'INVALID_OAUTH_STATE')
        self.assertFalse(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())
        self.assertFalse(OAuthState.objects.filter(state=state).exists())

    def test_callback_redirects_browser_back_to_app(self):
        # Google sends the browser here; a JSON body would strand the member
        # on the API origin, so a browser navigation must land on settings.
        state, _ = self.login_state(self.haruki)
        response = self.client.get(
            CALLBACK_URL,
            {'code': 'fake-code', 'state': state},
            HTTP_ACCEPT='text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response['Location'],
            f'{settings.FRONTEND_URL}/settings?google=connected',
        )
        self.assertTrue(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())

    @override_settings(FRONTEND_URL='https://archive.example')
    def test_callback_redirect_uses_configured_frontend_url(self):
        state, _ = self.login_state(self.haruki)
        response = self.client.get(
            CALLBACK_URL,
            {'code': 'fake-code', 'state': state},
            HTTP_ACCEPT='text/html',
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response['Location'],
            'https://archive.example/settings?google=connected',
        )

    def test_callback_browser_failure_returns_to_app_with_reason(self):
        response = self.client.get(
            CALLBACK_URL,
            {'code': 'fake-code', 'state': 'bogus-state'},
            HTTP_ACCEPT='text/html',
        )
        self.assertEqual(response.status_code, 302)
        location = response['Location']
        self.assertTrue(location.startswith(f'{settings.FRONTEND_URL}/settings?'))
        self.assertIn('google=error', location)
        self.assertIn('message=', location)
        self.assertFalse(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())

    def test_callback_access_denied_reports_cancellation(self):
        # Declining consent sends ?error=access_denied with no code; that is
        # the member cancelling, not an invalid state token.
        response = self.client.get(
            CALLBACK_URL,
            {'error': 'access_denied', 'state': 'any-state'},
            HTTP_ACCEPT='text/html',
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn('google=error', response['Location'])
        self.assertIn('cancelled', response['Location'])

        response = self.client.get(
            CALLBACK_URL, {'error': 'access_denied', 'state': 'any-state'})
        self.assert_error_response(response, 400, 'GOOGLE_ACCESS_DENIED')

    def test_cancelled_consent_consumes_the_state(self):
        state, _ = self.login_state(self.haruki)
        self.assertTrue(OAuthState.objects.filter(state=state).exists())

        response = self.client.get(
            CALLBACK_URL,
            {'error': 'access_denied', 'state': state},
            HTTP_ACCEPT='text/html',
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn('cancelled', response['Location'])
        self.assertFalse(OAuthState.objects.filter(state=state).exists())

        # A cancelled flow must not stay replayable by a later callback.
        response = self.client.get(
            CALLBACK_URL, {'code': 'fake-code', 'state': state})
        self.assert_error_response(response, 400, 'INVALID_OAUTH_STATE')
        self.assertFalse(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())

    def test_provider_error_consumes_the_state(self):
        state, _ = self.login_state(self.haruki)
        response = self.client.get(
            CALLBACK_URL, {'error': 'server_error', 'state': state})
        self.assert_error_response(response, 400, 'GOOGLE_OAUTH_ERROR')
        self.assertFalse(OAuthState.objects.filter(state=state).exists())

    def test_callback_id_token_failure_is_actionable(self):
        # verify_oauth2_token raises ValueError for a bad audience/expiry;
        # it must not surface as an unhandled 500.
        state, _ = self.login_state(self.haruki)
        self.verify_mock.side_effect = ValueError('Token has wrong audience')

        response = self.client.get(
            CALLBACK_URL,
            {'code': 'fake-code', 'state': state},
            HTTP_ACCEPT='text/html',
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn('google=error', response['Location'])
        self.assertIn('message=', response['Location'])

        state, _ = self.login_state(self.haruki)
        response = self.client.get(
            CALLBACK_URL, {'code': 'fake-code', 'state': state})
        self.assert_error_response(response, 400, 'GOOGLE_ID_TOKEN_INVALID')
        self.assertFalse(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())

    def test_callback_json_client_still_gets_payload(self):
        # Non-browser callers (scripts, tests) keep the machine-readable body.
        state, _ = self.login_state(self.haruki)
        response = self.client.get(
            CALLBACK_URL, {'code': 'fake-code', 'state': state})
        self.assertEqual(response.status_code, 200, response_payload(response))
        self.assertTrue(response_payload(response).get('connected'))

    def test_callback_preserves_existing_refresh_token(self):
        connection = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-old', access='ya29.old',
        )
        FakeFlow.next_refresh_token = None
        state, _ = self.login_state(self.haruki)

        response = self._callback(self.haruki, state)
        self.assertEqual(response.status_code, 200, response_payload(response))

        connection.refresh_from_db()
        self.assertEqual(connection.get_refresh_token(), 'rt-old')
        self.assertEqual(connection.get_access_token(), 'ya29.test')

    def test_callback_new_refresh_token_replaces(self):
        connection = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-old', access='ya29.old',
        )
        FakeFlow.next_refresh_token = 'rt-new'
        state, _ = self.login_state(self.haruki)

        response = self._callback(self.haruki, state)
        self.assertEqual(response.status_code, 200, response_payload(response))

        connection.refresh_from_db()
        self.assertEqual(connection.get_refresh_token(), 'rt-new')
        self.assertEqual(connection.get_access_token(), 'ya29.test')

    def test_connected_different_account_reconnect_rejected(self):
        connection = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-old', access='ya29.old',
        )
        screenshot = make_screenshot(
            connection, uploaded_by=self.haruki, google_file_id='file-still-old')
        self.verify_mock.return_value = {'sub': 'g-other', 'email': 'other@example.com'}
        FakeFlow.next_refresh_token = 'rt-other'
        state, _ = self.login_state(self.haruki)

        with mock.patch('gdrive.services.urllib.request.urlopen',
                        side_effect=_fake_urlopen) as urlopen_mock:
            response = self._callback(self.haruki, state)

        payload = self.assert_error_response(response, 403, 'PERMISSION_DENIED')
        self.assertIn(
            'Disconnect your current Google account', payload.get('message', ''))
        urlopen_mock.assert_not_called()
        connection.refresh_from_db()
        screenshot.refresh_from_db()
        self.assertEqual(connection.google_account_id, 'g-haru')
        self.assertEqual(connection.google_email, 'haru@example.com')
        self.assertEqual(connection.get_refresh_token(), 'rt-old')
        self.assertEqual(connection.get_access_token(), 'ya29.old')
        self.assertEqual(connection.drive_folder_id, 'folder-haru')
        self.assertTrue(connection.is_connected)
        self.assertEqual(screenshot.status, 'available')

    def test_disconnected_different_account_rebind_cleans_old_artifacts(self):
        connection = connect_user(
            self.haruki, sub='g-old', email='old@example.com',
            folder_id='folder-old-account', refresh='rt-old', access='ya29.old',
        )
        # Explicitly disconnected row with a residual token (defensive path):
        # rebind must revoke it, never carry it to the new account.
        connection.is_connected = False
        connection.last_synced_at = timezone.now()
        connection.save()
        screenshot = make_screenshot(
            connection, uploaded_by=self.haruki, google_file_id='file-old-1')
        self.assertTrue(services.store_cached_drive_bytes('file-old-1', b'old-bytes'))
        self.assertIsNotNone(services.get_cached_drive_path('file-old-1'))
        cover = Collection.objects.create(
            name='Old cover', cover_drive_file_id='file-old-1')
        keep_cover = Collection.objects.create(
            name='Keep cover', cover_drive_file_id='file-keep')
        record = UploadRecord.objects.create(
            user=self.haruki, connection=connection, screenshot=screenshot,
            google_file_id='file-old-1', original_filename='frame.png',
            status='completed')
        anime = Anime.objects.create(title='Frame Anime')
        image = Image.objects.create(anime=anime, uploaded_by=self.haruki)
        drive_account = StorageAccount.objects.create(
            owner=self.haruki, provider=StorageAccount.GDRIVE,
            account_label='old',
            credentials_reference=f'gdrive-connection:{connection.pk}')
        drive_location = ImageLocation.objects.create(
            image=image, storage_account=drive_account, object_key='file-old-1')
        local_account = StorageAccount.objects.create(
            provider=StorageAccount.LOCAL, account_label='local')
        local_location = ImageLocation.objects.create(
            image=image, storage_account=local_account, object_key='local/frame.jpg')

        self.verify_mock.return_value = {'sub': 'g-new', 'email': 'new@example.com'}
        FakeFlow.next_refresh_token = None
        state, _ = self.login_state(self.haruki)
        with mock.patch('gdrive.services.urllib.request.urlopen',
                        side_effect=_fake_urlopen) as urlopen_mock:
            response = self._callback(self.haruki, state)

        self.assertEqual(response.status_code, 200, response_payload(response))
        urlopen_mock.assert_called_once()
        self.assertIn(b'rt-old', urlopen_mock.call_args.kwargs['data'])

        connection.refresh_from_db()
        self.assertEqual(connection.google_account_id, 'g-new')
        self.assertEqual(connection.google_email, 'new@example.com')
        self.assertFalse(connection.get_refresh_token())
        self.assertTrue(connection.reauth_required)
        self.assertTrue(connection.is_connected)
        self.assertTrue(connection.drive_folder_id)
        self.assertNotEqual(connection.drive_folder_id, 'folder-old-account')
        self.assertIsNone(connection.last_synced_at)

        screenshot.refresh_from_db()
        self.assertEqual(screenshot.status, 'disconnected')
        gallery_ids = {
            shot.google_file_id
            for shot in services.gallery_screenshots_for(self.haruki)
        }
        self.assertNotIn('file-old-1', gallery_ids)
        self.assertIsNone(services.get_cached_drive_path('file-old-1'))

        cover.refresh_from_db()
        keep_cover.refresh_from_db()
        self.assertEqual(cover.cover_drive_file_id, '')
        self.assertEqual(keep_cover.cover_drive_file_id, 'file-keep')

        record.refresh_from_db()
        self.assertIsNone(record.connection_id)
        self.assertFalse(ImageLocation.objects.filter(pk=drive_location.pk).exists())
        self.assertTrue(ImageLocation.objects.filter(pk=local_location.pk).exists())
        self.assertTrue(Image.objects.filter(pk=image.pk).exists())

    def test_callback_cannot_steal_other_users_account(self):
        connect_user(
            self.miyu, sub='g-x', email='miyu@example.com',
            folder_id='folder-miyu', refresh='rt-miyu', access='ya29.miyu',
        )
        self.verify_mock.return_value = {'sub': 'g-x', 'email': 'haru@example.com'}
        state, _ = self.login_state(self.haruki)

        response = self._callback(self.haruki, state)
        self.assert_error_response(response, 403, 'PERMISSION_DENIED')
        self.assertFalse(
            GoogleDriveConnection.objects.filter(user=self.haruki).exists())
        miyu_connection = GoogleDriveConnection.objects.get(user=self.miyu)
        self.assertTrue(miyu_connection.is_connected)

    def test_status_endpoints(self):
        self.client.force_authenticate(user=self.haruki)
        response = self.client.get(STATUS_URL)
        self.assertEqual(response.status_code, 200, response_payload(response))
        payload = response_payload(response)
        self.assertFalse(payload.get('connected'))
        self.assertEqual(payload.get('status'), 'not_connected')
        self.assertFalse(payload.get('has_refresh_token'))

        connection = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-haru', access='ya29.haru',
        )
        response = self.client.get(STATUS_URL)
        self.assertEqual(response.status_code, 200, response_payload(response))
        payload = response_payload(response)
        self.assertTrue(payload.get('connected'))
        self.assertNotIn('google_email', payload)
        self.assertNotIn('haru@example.com', str(payload))
        self.assertEqual(payload.get('google_account_id'), 'g-haru')
        self.assertNotEqual(payload.get('status'), 'not_connected')
        self.assertTrue(payload.get('has_refresh_token'))
        self.assertNotIn('access_token', payload)
        self.assertNotIn('refresh_token', payload)
        body = response.content.decode(errors='ignore')
        self.assertNotIn('ya29.haru', body)
        self.assertNotIn('rt-haru', body)
        self.assertTrue(connection.is_connected)

    def test_disconnect_only_affects_own_connection(self):
        haru_conn = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-haru', access='ya29.haru',
        )
        miyu_conn = connect_user(
            self.miyu, sub='g-miyu', email='miyu@example.com',
            folder_id='folder-miyu', refresh='rt-miyu', access='ya29.miyu',
        )
        screenshot = make_screenshot(
            haru_conn, uploaded_by=self.haruki, google_file_id='file-keep')

        self.client.force_authenticate(user=self.haruki)
        with mock.patch('gdrive.services.urllib.request.urlopen',
                        side_effect=_fake_urlopen):
            response = self.client.post(DISCONNECT_URL)
        self.assertEqual(response.status_code, 200, response_payload(response))
        payload = response_payload(response)
        self.assertFalse(payload.get('connected'))
        self.assertNotIn('google_email', payload)
        self.assertNotIn('haru@example.com', str(payload))

        haru_conn.refresh_from_db()
        self.assertFalse(haru_conn.is_connected)
        self.assertFalse(haru_conn.get_access_token())
        self.assertFalse(haru_conn.get_refresh_token())
        self.assertEqual(haru_conn.drive_folder_id, 'folder-haru')
        self.assertTrue(type(screenshot).objects.filter(pk=screenshot.pk).exists())

        miyu_conn.refresh_from_db()
        self.assertTrue(miyu_conn.is_connected)
        self.assertEqual(miyu_conn.get_access_token(), 'ya29.miyu')
        self.assertEqual(miyu_conn.get_refresh_token(), 'rt-miyu')
        self.assertFalse(miyu_conn.reauth_required)


class LoopbackOAuthHostTests(GDriveTestCase):
    """Issue #90: local OAuth must use one loopback hostname end to end."""

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.haruki)

    @override_settings(
        GOOGLE_REDIRECT_URI='http://127.0.0.1:8000/api/auth/google/callback/',
        FRONTEND_URL='http://localhost:3000',
    )
    def test_login_rejects_redirect_uri_loopback_mismatch(self):
        response = self.client.get(LOGIN_URL, HTTP_HOST='localhost:8000')
        self.assert_error_response(response, 400, 'GOOGLE_LOOPBACK_HOST_MISMATCH')
        message = response_payload(response)['message']
        self.assertIn(
            'GOOGLE_REDIRECT_URI=http://localhost:8000/api/auth/google/callback/',
            message,
        )
        self.assertFalse(OAuthState.objects.exists())

    @override_settings(
        GOOGLE_REDIRECT_URI='http://localhost:8000/api/auth/google/callback/',
        FRONTEND_URL='http://127.0.0.1:3000',
    )
    def test_login_rejects_frontend_url_loopback_mismatch(self):
        response = self.client.get(LOGIN_URL, HTTP_HOST='localhost:8000')
        self.assert_error_response(response, 400, 'GOOGLE_LOOPBACK_HOST_MISMATCH')
        message = response_payload(response)['message']
        self.assertIn('FRONTEND_URL=http://localhost:3000', message)
        self.assertFalse(OAuthState.objects.exists())

    @override_settings(
        GOOGLE_REDIRECT_URI='',
        FRONTEND_URL='http://127.0.0.1:3000',
    )
    def test_login_rejects_empty_redirect_uri_falling_back_to_localhost(self):
        # services falls back to the localhost default when the setting is
        # empty, so the guard must assume that same redirect host.
        response = self.client.get(LOGIN_URL, HTTP_HOST='127.0.0.1:8000')
        self.assert_error_response(response, 400, 'GOOGLE_LOOPBACK_HOST_MISMATCH')
        message = response_payload(response)['message']
        self.assertIn('GOOGLE_REDIRECT_URI uses localhost', message)
        self.assertFalse(OAuthState.objects.exists())

    @override_settings(
        GOOGLE_REDIRECT_URI='127.0.0.1:8000/api/auth/google/callback/',
        FRONTEND_URL='http://localhost:3000',
    )
    def test_login_suggests_corrected_schemeless_redirect_uri(self):
        response = self.client.get(LOGIN_URL, HTTP_HOST='localhost:8000')
        self.assert_error_response(response, 400, 'GOOGLE_LOOPBACK_HOST_MISMATCH')
        message = response_payload(response)['message']
        self.assertIn(
            'GOOGLE_REDIRECT_URI=localhost:8000/api/auth/google/callback/',
            message,
        )
        self.assertNotIn('GOOGLE_REDIRECT_URI=127.0.0.1:8000', message)

    @override_settings(
        GOOGLE_REDIRECT_URI='http://127.0.0.1:99999/api/auth/google/callback/',
        FRONTEND_URL='http://localhost:3000',
    )
    def test_login_rejects_invalid_redirect_port_without_crashing(self):
        response = self.client.get(LOGIN_URL, HTTP_HOST='localhost:8000')
        self.assert_error_response(response, 400, 'GOOGLE_LOOPBACK_HOST_MISMATCH')
        self.assertFalse(OAuthState.objects.exists())

    @override_settings(
        GOOGLE_REDIRECT_URI='http://localhost:8000/api/auth/google/callback/',
        FRONTEND_URL='http://localhost:3000',
    )
    def test_login_accepts_aligned_loopback_hosts(self):
        response = self.client.get(LOGIN_URL, HTTP_HOST='localhost:8000')
        self.assertEqual(response.status_code, 200, response_payload(response))
        self.assertIn('authorization_url', response_payload(response))
        self.assertTrue(OAuthState.objects.filter(user=self.haruki).exists())

    @override_settings(
        GOOGLE_REDIRECT_URI='http://127.0.0.1:8000/api/auth/google/callback/',
        FRONTEND_URL='http://127.0.0.1:3000',
    )
    def test_login_accepts_aligned_127_hosts(self):
        response = self.client.get(LOGIN_URL, HTTP_HOST='127.0.0.1:8000')
        self.assertEqual(response.status_code, 200, response_payload(response))
        self.assertIn('authorization_url', response_payload(response))

    @override_settings(
        GOOGLE_REDIRECT_URI='https://animearchive-api.wasmer.app/api/auth/google/callback/',
        FRONTEND_URL='https://animearchive-web.wasmer.app',
    )
    def test_public_hosts_are_not_affected(self):
        response = self.client.get(LOGIN_URL, HTTP_HOST='testserver')
        self.assertEqual(response.status_code, 200, response_payload(response))


class LoopbackOAuthCheckTests(GDriveTestCase):
    """Issue #90: startup check flags mixed loopback hostnames in settings."""

    def _loopback_warnings(self):
        return [
            message for message in run_checks()
            if getattr(message, 'id', '') == 'gdrive.W001'
        ]

    @override_settings(
        GOOGLE_REDIRECT_URI='http://127.0.0.1:8000/api/auth/google/callback/',
        FRONTEND_URL='http://localhost:3000',
    )
    def test_warns_when_redirect_uri_mixes_loopback_hostnames(self):
        warnings = self._loopback_warnings()
        self.assertEqual(len(warnings), 1)
        self.assertIn('GOOGLE_REDIRECT_URI uses 127.0.0.1', warnings[0].msg)
        self.assertIn('FRONTEND_URL uses localhost', warnings[0].msg)

    @override_settings(
        GOOGLE_REDIRECT_URI='http://localhost:8000/api/auth/google/callback/',
        FRONTEND_URL='http://127.0.0.1:3000',
    )
    def test_warns_when_frontend_url_mixes_loopback_hostnames(self):
        warnings = self._loopback_warnings()
        self.assertEqual(len(warnings), 1)
        self.assertIn('GOOGLE_REDIRECT_URI uses localhost', warnings[0].msg)
        self.assertIn('FRONTEND_URL uses 127.0.0.1', warnings[0].msg)

    @override_settings(
        GOOGLE_REDIRECT_URI='',
        FRONTEND_URL='http://127.0.0.1:3000',
    )
    def test_warns_when_empty_redirect_uri_falls_back_to_localhost(self):
        warnings = self._loopback_warnings()
        self.assertEqual(len(warnings), 1)
        self.assertIn('GOOGLE_REDIRECT_URI uses localhost', warnings[0].msg)
        self.assertIn('FRONTEND_URL uses 127.0.0.1', warnings[0].msg)

    @override_settings(
        GOOGLE_REDIRECT_URI='http://localhost:8000/api/auth/google/callback/',
        FRONTEND_URL='http://localhost:3000',
    )
    def test_aligned_loopback_hosts_do_not_warn(self):
        self.assertEqual(self._loopback_warnings(), [])

    @override_settings(
        GOOGLE_REDIRECT_URI='https://animearchive-api.wasmer.app/api/auth/google/callback/',
        FRONTEND_URL='https://animearchive-web.wasmer.app',
    )
    def test_public_hosts_do_not_warn(self):
        self.assertEqual(self._loopback_warnings(), [])

    @override_settings(
        GOOGLE_REDIRECT_URI='http://127.0.0.1:8000/api/auth/google/callback/',
        FRONTEND_URL='https://animearchive-web.wasmer.app',
    )
    def test_only_one_loopback_side_does_not_warn(self):
        self.assertEqual(self._loopback_warnings(), [])
