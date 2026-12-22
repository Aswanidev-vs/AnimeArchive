"""App session sign-in tests (the cookie layer OAuth binding relies on)."""

from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sessions.backends.db import SessionStore
from django.middleware.csrf import CSRF_TOKEN_LENGTH, _unmask_cipher_token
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
        # Cross-subdomain SPAs cannot read the API-host cookie, so the token
        # also travels in the body for http.ts to cache and echo as a header.
        # Body tokens are masked and cookie values are the raw secret, so
        # compare the underlying secrets rather than the strings.
        body_token = response.json()['csrfToken']
        cookie_token = response.cookies['csrftoken'].value
        body_secret = _unmask_cipher_token(body_token) if len(body_token) == CSRF_TOKEN_LENGTH else body_token
        self.assertEqual(body_secret, cookie_token)

    def test_login_success_then_session_reports_user(self):
        response = self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': 'pw-test-123'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['username'], 'haruki')
        self.assertIn('isStaff', response.json())
        self.assertIn('sessionid', response.cookies)
        # login() rotates the CSRF token; the body carries the fresh value
        # (masked form of the same secret the cookie holds).
        body_token = response.json()['csrfToken']
        cookie_token = response.cookies['csrftoken'].value
        body_secret = _unmask_cipher_token(body_token) if len(body_token) == CSRF_TOKEN_LENGTH else body_token
        self.assertEqual(body_secret, cookie_token)

        session = self.client.get(SESSION_URL)
        self.assertEqual(session.status_code, status.HTTP_200_OK)
        self.assertEqual(session.json()['username'], 'haruki')
        self.assertIn('isStaff', session.json())

    def test_login_wrong_password_401(self):
        response = self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': 'wrong'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.json()['code'], 'INVALID_CREDENTIALS')

    def test_login_malformed_credential_types_401_not_500(self):
        for payload in (
            {'username': ['haruki'], 'password': 123},
            ['haruki', 'pw-test-123'],
        ):
            # Fresh client per attempt: a 401 login response still mints
            # the csrftoken cookie, which would trip double-submit next time.
            response = self.client_class().post(LOGIN_URL, payload, format='json')
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
            self.assertEqual(response.json()['code'], 'INVALID_CREDENTIALS')

    def test_login_forged_cross_site_form_post_rejected(self):
        # A classic cross-site form posts urlencoded fields, not JSON. The
        # evil Origin is refused before credentials are ever looked at, so
        # no session cookie is minted for the victim's browser.
        response = self.client.post(
            LOGIN_URL,
            urlencode({'username': 'haruki', 'password': 'pw-test-123'}),
            content_type='application/x-www-form-urlencoded',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.json()['code'], 'CSRF_FAILED')
        self.assertNotIn('sessionid', response.cookies)
        self.assertEqual(
            self.client.get(SESSION_URL).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Without any Origin to refuse, the JSON-only parser is the layer
        # that turns the same form POST away.
        attacker = self.client_class()
        response = attacker.post(
            LOGIN_URL,
            urlencode({'username': 'haruki', 'password': 'pw-test-123'}),
            content_type='application/x-www-form-urlencoded',
        )
        self.assertEqual(
            response.status_code, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
        )
        self.assertNotIn('sessionid', response.cookies)

    def test_login_cross_site_json_post_rejected_despite_valid_credentials(self):
        credentials = {'username': 'haruki', 'password': 'pw-test-123'}
        response = self.client.post(
            LOGIN_URL,
            credentials,
            format='json',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.json()['code'], 'CSRF_FAILED')
        self.assertNotIn('sessionid', response.cookies)

        # Origin absent: an untrusted Referer is refused the same way.
        attacker = self.client_class()
        response = attacker.post(
            LOGIN_URL,
            credentials,
            format='json',
            HTTP_REFERER='https://evil.example/phish',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn('sessionid', response.cookies)
        self.assertEqual(
            attacker.get(SESSION_URL).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # A sandboxed document sends the literal Origin "null" — not a
        # trusted origin either.
        sandboxed = self.client_class()
        response = sandboxed.post(
            LOGIN_URL,
            credentials,
            format='json',
            HTTP_ORIGIN='null',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn('sessionid', response.cookies)

    def test_login_spa_style_with_csrf_token_succeeds_and_rotates_session(self):
        # The SPA's real flow: the session query mints the CSRF cookie and
        # the login POST echoes it as a header from a trusted Origin.
        pre_login = self.client.get(SESSION_URL)
        self.assertEqual(pre_login.status_code, status.HTTP_401_UNAUTHORIZED)
        csrf_token = pre_login.cookies['csrftoken'].value

        # A bare anonymous session query sets no sessionid, so seed a real
        # anonymous session to prove login() rotates it (fixation defence).
        anonymous_session = SessionStore()
        anonymous_session.save()
        pre_login_sessionid = anonymous_session.session_key
        self.client.cookies['sessionid'] = pre_login_sessionid

        response = self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': 'pw-test-123'},
            format='json',
            HTTP_ORIGIN=settings.FRONTEND_URL,
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['username'], 'haruki')
        self.assertIn('sessionid', response.cookies)
        self.assertNotEqual(
            response.cookies['sessionid'].value, pre_login_sessionid
        )

        session = self.client.get(SESSION_URL)
        self.assertEqual(session.status_code, status.HTTP_200_OK)
        self.assertEqual(session.json()['username'], 'haruki')

    @override_settings(
        SESSION_COOKIE_SAMESITE='None',
        SESSION_COOKIE_SECURE=True,
        CSRF_COOKIE_SAMESITE='None',
        CSRF_COOKIE_SECURE=True,
    )
    def test_login_cookies_carry_samesite_none_on_cross_site_hosting(self):
        # Wasmer web/API subdomains are cross-site to browsers; with the
        # default Lax the browser drops the session cookie from the login
        # response and every authenticated call 401s. Hosted deploys set
        # SameSite=None + Secure (backend/app.yaml) so the cookie sticks.
        pre_login = self.client.get(SESSION_URL)
        csrf_cookie = pre_login.cookies['csrftoken']
        self.assertEqual(csrf_cookie['samesite'], 'None')
        self.assertTrue(csrf_cookie['secure'])

        response = self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': 'pw-test-123'},
            format='json',
            HTTP_ORIGIN=settings.FRONTEND_URL,
            HTTP_X_CSRFTOKEN=csrf_cookie.value,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        session_cookie = response.cookies['sessionid']
        self.assertEqual(session_cookie['samesite'], 'None')
        self.assertTrue(session_cookie['secure'])

    def test_login_accepts_masked_csrf_token_from_session_body(self):
        # Cross-subdomain SPAs cannot read the API-host cookie, so the SPA
        # caches the masked token returned in the session body and echoes it
        # as X-CSRFToken. The origin guard must unmask it before comparing
        # with the raw cookie secret, or every hosted login 403s.
        pre_login = self.client.get(SESSION_URL)
        masked_token = pre_login.json()['csrfToken']
        self.assertEqual(len(masked_token), 64)
        response = self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': 'pw-test-123'},
            format='json',
            HTTP_ORIGIN=settings.FRONTEND_URL,
            HTTP_X_CSRFTOKEN=masked_token,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['username'], 'haruki')

    def test_login_with_csrf_cookie_but_no_token_header_rejected(self):
        # A trusted Origin alone is not enough once the client holds the
        # CSRF cookie: the token must be echoed back as a header.
        self.client.get(SESSION_URL)
        response = self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': 'pw-test-123'},
            format='json',
            HTTP_ORIGIN=settings.FRONTEND_URL,
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.json()['code'], 'CSRF_FAILED')
        self.assertNotIn('sessionid', response.cookies)
        self.assertEqual(
            self.client.get(SESSION_URL).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_login_same_origin_origin_accepted(self):
        # SPA and API on one origin: the request's own host/scheme is
        # trusted alongside the configured frontend origins.
        pre_login = self.client.get(SESSION_URL)
        csrf_token = pre_login.cookies['csrftoken'].value
        response = self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': 'pw-test-123'},
            format='json',
            HTTP_ORIGIN='http://testserver',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['username'], 'haruki')

    @override_settings(CSRF_TRUSTED_ORIGINS=['https://*.example.com'])
    def test_login_wildcard_trusted_origin_matches_subdomains_only(self):
        # Django's CSRF_TRUSTED_ORIGINS wildcard applies to login too, and
        # covers subdomains — not the bare apex domain.
        credentials = {'username': 'haruki', 'password': 'pw-test-123'}
        response = self.client.post(
            LOGIN_URL,
            credentials,
            format='json',
            HTTP_ORIGIN='https://app.example.com',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        attacker = self.client_class()
        response = attacker.post(
            LOGIN_URL,
            credentials,
            format='json',
            HTTP_ORIGIN='https://example.com',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn('sessionid', response.cookies)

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
