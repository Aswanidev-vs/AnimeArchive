"""Settings → Active sessions (`GET /api/auth/app-sessions/`)."""

from datetime import timedelta

from django.contrib.auth.models import User
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.test import override_settings
from django.utils import timezone
from rest_framework import status

from .fakes import GDriveTestCase

LOGIN_URL = '/api/auth/app-login/'
SESSIONS_URL = '/api/auth/app-sessions/'

DESKTOP_UA = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/125.0 Safari/537.36'
)
MOBILE_UA = (
    'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 '
    '(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1'
)


class AppSessionsTests(GDriveTestCase):
    def setUp(self):
        super().setUp()
        self.member = User.objects.get(username='haruki')
        self.member.set_password('pw-test-123')
        self.member.save(update_fields=['password'])

    def login(self, *, username='haruki', password='pw-test-123', agent=DESKTOP_UA, client=None):
        client = client or self.client
        response = client.post(
            LOGIN_URL,
            {'username': username, 'password': password},
            format='json',
            HTTP_USER_AGENT=agent,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        return client

    def list_sessions(self, client=None, agent=DESKTOP_UA):
        client = client or self.client
        response = client.get(SESSIONS_URL, HTTP_USER_AGENT=agent)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        return response.json(), response.content.decode()

    def test_requires_authentication(self):
        response = self.client.get(SESSIONS_URL)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_single_current_session_is_desktop_and_hides_session_key(self):
        self.login()
        sessions, body = self.list_sessions()
        self.assertEqual(len(sessions), 1)
        session = sessions[0]
        self.assertTrue(session['current'])
        self.assertEqual(session['device'], 'desktop')
        self.assertIsNotNone(session['startedAt'])
        self.assertIsNotNone(session['lastSeenAt'])
        # Opaque id only: never leak the persistent session key or raw UA.
        self.assertEqual(len(session['id']), 16)
        self.assertNotEqual(session['id'], self.client.cookies['sessionid'].value)
        self.assertNotIn(self.client.cookies['sessionid'].value, body)
        self.assertNotIn('Mozilla/5.0', body)

    def test_multiple_devices_current_marked_and_mobile_detected(self):
        phone = self.login(client=self.client_class(), agent=MOBILE_UA)
        desktop = self.login(client=self.client_class(), agent=DESKTOP_UA)

        # Desktop view: its own session first and marked current; phone listed
        # as a non-current mobile session.
        sessions, _ = self.list_sessions(desktop, agent=DESKTOP_UA)
        self.assertEqual(len(sessions), 2)
        self.assertTrue(sessions[0]['current'])
        self.assertEqual(sessions[0]['device'], 'desktop')
        self.assertFalse(sessions[1]['current'])
        self.assertEqual(sessions[1]['device'], 'mobile')

        # Phone view flips the current marker to the phone session.
        phone_sessions, _ = self.list_sessions(phone, agent=MOBILE_UA)
        self.assertTrue(phone_sessions[0]['current'])
        self.assertEqual(phone_sessions[0]['device'], 'mobile')
        self.assertFalse(phone_sessions[1]['current'])

    def test_other_members_and_expired_sessions_are_excluded(self):
        other = User.objects.get(username='miyu')
        other.set_password('pw-other-456')
        other.save(update_fields=['password'])
        self.login()
        self.login(username='miyu', password='pw-other-456', client=self.client_class())

        # Expired session rows still in the table must not be listed.
        expired = SessionStore()
        expired['_auth_user_id'] = str(self.member.pk)
        expired['_auth_user_backend'] = 'django.contrib.auth.backends.ModelBackend'
        expired['_auth_user_hash'] = self.member.get_session_auth_hash()
        expired['aa_device'] = 'mobile'
        expired.save()
        Session.objects.filter(session_key=expired.session_key).update(
            expire_date=timezone.now() - timedelta(days=1)
        )

        sessions, _ = self.list_sessions()
        self.assertEqual(len(sessions), 1)
        self.assertTrue(sessions[0]['current'])

    def test_signed_out_session_is_removed_from_list(self):
        self.login()
        response = self.client.post('/api/auth/app-logout/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        fresh = self.login(client=self.client_class())  # fresh session
        sessions, _ = self.list_sessions(fresh)
        self.assertEqual(len(sessions), 1)
        self.assertTrue(sessions[0]['current'])

    def test_legacy_session_without_metadata_is_backfilled_on_request(self):
        self.login()
        session_key = self.client.cookies['sessionid'].value
        store = SessionStore(session_key=session_key)
        store.load()
        for key in ('aa_device', 'aa_started_at', 'aa_last_seen_at'):
            store.pop(key, None)
        store.save()

        # Next authenticated request stamps the device category again.
        sessions, _ = self.list_sessions(agent=MOBILE_UA)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]['device'], 'mobile')

    def test_legacy_session_without_metadata_hidden_until_next_active(self):
        phone = self.login(client=self.client_class(), agent=MOBILE_UA)
        phone_key = phone.cookies['sessionid'].value
        store = SessionStore(session_key=phone_key)
        store.load()
        for key in ('aa_device', 'aa_started_at', 'aa_last_seen_at'):
            store.pop(key, None)
        store.save()

        desktop = self.login(client=self.client_class(), agent=DESKTOP_UA)
        sessions, _ = self.list_sessions(desktop)
        self.assertEqual(len(sessions), 1)
        self.assertTrue(sessions[0]['current'])

        # Once the phone uses its session again, the middleware backfills it
        # and the desktop view lists it as a real mobile session.
        phone_response = phone.get('/api/status/', HTTP_USER_AGENT=MOBILE_UA)
        self.assertEqual(phone_response.status_code, status.HTTP_200_OK)
        sessions, _ = self.list_sessions(desktop)
        self.assertEqual(len(sessions), 2)
        phone_row = next(row for row in sessions if not row['current'])
        self.assertEqual(phone_row['device'], 'mobile')
        self.assertIsNotNone(phone_row['lastSeenAt'])

    @override_settings(SESSION_COOKIE_AGE=3600)
    def test_session_stays_listed_until_expiry(self):
        self.login()
        sessions, _ = self.list_sessions()
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]['device'], 'desktop')
