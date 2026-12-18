"""Settings-page password change tests (session-authenticated members only)."""

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from rest_framework import status

from .fakes import GDriveTestCase

CHANGE_URL = '/api/auth/app-change-password/'
SESSION_URL = '/api/auth/app-session/'
LOGIN_URL = '/api/auth/app-login/'

CURRENT_PASSWORD = 'pw-test-123'
NEW_PASSWORD = 'brand-new-pw-987'


class AppChangePasswordTests(GDriveTestCase):
    def setUp(self):
        super().setUp()
        # GDriveTestCase already created haruki/miyu; give haruki a password
        # and sign in through the real session endpoint, not force_authenticate.
        self.member = User.objects.get(username='haruki')
        self.member.set_password(CURRENT_PASSWORD)
        self.member.save(update_fields=['password'])
        response = self.client.post(
            LOGIN_URL,
            {'username': 'haruki', 'password': CURRENT_PASSWORD},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def change(self, **payload):
        return self.client.post(CHANGE_URL, payload, format='json')

    def assert_password_unchanged(self):
        self.member.refresh_from_db()
        self.assertTrue(self.member.check_password(CURRENT_PASSWORD))

    def test_unauthenticated_post_is_forbidden(self):
        # A bare client has no session at all.
        anonymous = self.client_class()
        response = anonymous.post(
            CHANGE_URL,
            {
                'currentPassword': CURRENT_PASSWORD,
                'newPassword': NEW_PASSWORD,
                'confirmPassword': NEW_PASSWORD,
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_wrong_current_password_is_rejected(self):
        response = self.change(
            currentPassword='not-my-password',
            newPassword=NEW_PASSWORD,
            confirmPassword=NEW_PASSWORD,
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        payload = response.json()
        self.assertEqual(payload['code'], 'PASSWORD_CHANGE_FAILED')
        self.assertIn('currentPassword', payload['errors'])
        self.assertTrue(payload['errors']['currentPassword'])
        self.assertIsInstance(payload['message'], str)
        self.assertIn('old password', payload['message'].lower())
        self.assert_password_unchanged()

    def test_mismatched_confirmation_is_rejected(self):
        response = self.change(
            currentPassword=CURRENT_PASSWORD,
            newPassword=NEW_PASSWORD,
            confirmPassword=NEW_PASSWORD + '-typo',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        payload = response.json()
        self.assertEqual(payload['code'], 'PASSWORD_CHANGE_FAILED')
        self.assertIn('confirmPassword', payload['errors'])
        self.assertTrue(payload['errors']['confirmPassword'])
        self.assert_password_unchanged()

    def test_weak_new_password_is_rejected_by_validators(self):
        response = self.change(
            currentPassword=CURRENT_PASSWORD,
            newPassword='12345',
            confirmPassword='12345',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        payload = response.json()
        self.assertEqual(payload['code'], 'PASSWORD_CHANGE_FAILED')
        # Django hangs password-validator failures off `new_password2`, so the
        # messages come back under the confirm key rather than `newPassword`.
        messages = payload['errors'].get('confirmPassword', [])
        self.assertTrue(messages, payload)
        self.assertNotIn('newPassword', payload['errors'])
        self.assertTrue(
            any('short' in message.lower() for message in messages), messages
        )
        self.assert_password_unchanged()

    def test_missing_fields_return_400(self):
        response = self.client.post(CHANGE_URL, {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        payload = response.json()
        self.assertEqual(payload['code'], 'PASSWORD_CHANGE_FAILED')
        self.assertIn('currentPassword', payload['errors'])
        self.assertIn('newPassword', payload['errors'])
        self.assertIn('confirmPassword', payload['errors'])
        self.assertTrue(payload['message'])
        self.assert_password_unchanged()

    def test_partially_missing_fields_return_400(self):
        response = self.change(currentPassword=CURRENT_PASSWORD)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        payload = response.json()
        self.assertIn('newPassword', payload['errors'])
        self.assertIn('confirmPassword', payload['errors'])
        self.assertIsInstance(payload['message'], str)
        self.assert_password_unchanged()

    def test_non_string_values_return_400(self):
        response = self.client.post(
            CHANGE_URL,
            {'currentPassword': None, 'newPassword': None, 'confirmPassword': [1, 2]},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        payload = response.json()
        self.assertEqual(payload['code'], 'PASSWORD_CHANGE_FAILED')
        self.assertIn('currentPassword', payload['errors'])
        self.assert_password_unchanged()

    def test_list_values_are_rejected_not_coerced(self):
        # Coercing with str() would make identical lists "match" and store
        # their repr as the password; non-strings must fail validation.
        repeated = ['a-very-long-unusual-98765']
        response = self.change(
            currentPassword=CURRENT_PASSWORD,
            newPassword=repeated,
            confirmPassword=repeated,
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        payload = response.json()
        self.assertEqual(payload['code'], 'PASSWORD_CHANGE_FAILED')
        self.assertIn('newPassword', payload['errors'])
        self.assertIn('confirmPassword', payload['errors'])
        self.assert_password_unchanged()

    def test_success_changes_password_and_keeps_session(self):
        response = self.change(
            currentPassword=CURRENT_PASSWORD,
            newPassword=NEW_PASSWORD,
            confirmPassword=NEW_PASSWORD,
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.json(), {'ok': True})

        self.member.refresh_from_db()
        self.assertFalse(self.member.check_password(CURRENT_PASSWORD))
        self.assertTrue(self.member.check_password(NEW_PASSWORD))
        self.assertIsNone(
            authenticate(username='haruki', password=CURRENT_PASSWORD)
        )
        self.assertIsNotNone(
            authenticate(username='haruki', password=NEW_PASSWORD)
        )

        # The caller's own session survives the password change.
        session = self.client.get(SESSION_URL)
        self.assertEqual(session.status_code, status.HTTP_200_OK, session.data)
        self.assertEqual(session.json()['username'], 'haruki')

        # ... and so does the ability to make another authenticated POST.
        follow_up = self.change(
            currentPassword=NEW_PASSWORD,
            newPassword='another-new-pw-555',
            confirmPassword='another-new-pw-555',
        )
        self.assertEqual(follow_up.status_code, status.HTTP_200_OK, follow_up.data)
