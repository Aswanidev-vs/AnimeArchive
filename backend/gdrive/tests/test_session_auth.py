"""App session sign-in tests (the cookie layer OAuth binding relies on)."""

from django.contrib.auth.models import User
from django.test import override_settings
from rest_framework import status

from .fakes import GDriveTestCase

LOGIN_URL = '/api/auth/app-login/'
SESSION_URL = '/api/auth/app-session/'
LOGOUT_URL = '/api/auth/app-logout/'
GOOGLE_LOGIN_URL = '/api/auth/google/login/'
GOOGLE_STATUS_URL = '/api/auth/google/status/'


class AppSessionAuthTests(GDriveTestCase):
    def setUp(self):
        super().setUp()
        # GDriveTestCase already created haruki/miyu; give haruki a password.
        self.member = User.objects.get(username='haruki')
        self.member.set_password('pw-test-123')
        self.member.save(update_fields=['password'])

    def test_session_anonymous_401_and_sets_csrf_cookie(self):
        response = self.client.get(SESSION_URL)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.json()['code'], 'NOT_AUTHENTICATED')
        self.assertIn('csrftoken', response.cookies)

    def test_login_success_then_session_reports_user(self):
        response = self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': 'pw-test-123'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['username'], 'haruki')
        self.assertIn('sessionid', response.cookies)

        session = self.client.get(SESSION_URL)
        self.assertEqual(session.status_code, status.HTTP_200_OK)
        self.assertEqual(session.json()['username'], 'haruki')

    def test_login_wrong_password_401(self):
        response = self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': 'wrong'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.json()['code'], 'INVALID_CREDENTIALS')

    def test_logout_clears_session(self):
        self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': 'pw-test-123'},
            format='json',
        )
        self.assertEqual(self.client.get(SESSION_URL).status_code, status.HTTP_200_OK)

        self.client.post(LOGOUT_URL, {}, format='json')
        self.assertEqual(
            self.client.get(SESSION_URL).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_google_endpoints_require_sign_in(self):
        # No force_authenticate: a bare client has no session at all.
        self.assertEqual(
            self.client.get(GOOGLE_STATUS_URL).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(GOOGLE_LOGIN_URL).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    @override_settings(GOOGLE_CLIENT_ID='', GOOGLE_CLIENT_SECRET='')
    def test_google_login_unconfigured_returns_503(self):
        self.client.force_authenticate(user=self.member)
        response = self.client.get(GOOGLE_LOGIN_URL)
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()['code'], 'GOOGLE_NOT_CONFIGURED')
