"""Public archive member list used for collaborator names and header avatars."""

from django.contrib.auth.models import User
from rest_framework import status

from .tests import ArchiveBase

MEMBERS_URL = '/api/members/'


class MemberListTests(ArchiveBase):
    def test_members_list_is_public_and_lists_only_profiles(self):
        User.objects.create_user(username='outsider', email='outsider@example.com')
        res = self.client.get(MEMBERS_URL)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        members = res.json()
        self.assertEqual(
            members,
            [
                {
                    'id': 'u1',
                    'username': 'haruki',
                    'name': 'Haruki',
                    'avatarUrl': '',
                    'role': 'owner',
                },
                {
                    'id': 'u2',
                    'username': 'miyu',
                    'name': 'Miyu',
                    'avatarUrl': '',
                    'role': 'collaborator',
                },
            ],
        )

    def test_members_list_exposes_no_sensitive_fields(self):
        body = self.client.get(MEMBERS_URL).content.decode()
        for forbidden in ('password', 'email', 'token'):
            self.assertNotIn(forbidden, body)
