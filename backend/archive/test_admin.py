"""Admin access tests for the archive members (issue #42)."""

import os
from unittest import mock

from django.contrib import admin
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.urls import reverse

from archive.member_access import MEMBER_GROUP_NAME, ensure_member_admin_group
from archive.models import Profile
from gdrive.models import (
    DriveStorageSnapshot,
    DriveSyncRecord,
    Gallery,
    GalleryMember,
    GoogleDriveConnection,
    OAuthState,
    Screenshot,
    UploadRecord,
)

GDRIVE_MODELS = [
    GoogleDriveConnection,
    OAuthState,
    Gallery,
    GalleryMember,
    Screenshot,
    UploadRecord,
    DriveStorageSnapshot,
    DriveSyncRecord,
]

MEMBER_CHANGELISTS = [
    'archive_anime',
    'archive_episode',
    'archive_image',
    'archive_collection',
    'archive_tag',
    'archive_profile',
    'storage_storageaccount',
    'storage_imagelocation',
    'storage_backupjob',
    'api_access_apitoken',
    'gdrive_googledriveconnection',
    'gdrive_oauthstate',
    'gdrive_gallery',
    'gdrive_gallerymember',
    'gdrive_screenshot',
    'gdrive_uploadrecord',
    'gdrive_drivestoragesnapshot',
    'gdrive_drivesyncrecord',
]


def make_member(username='haruki', public_id='u1') -> User:
    user = User.objects.create_user(username=username, password='pw-test-12345', is_staff=True)
    Profile.objects.create(user=user, public_id=public_id)
    return user


class MemberAdminAccessTests(TestCase):
    def setUp(self):
        self.member = make_member('haruki', 'u1')
        ensure_member_admin_group()
        self.client.force_login(self.member)

    def test_member_group_grants_admin_permissions(self):
        self.member.refresh_from_db()
        self.assertTrue(self.member.groups.filter(name=MEMBER_GROUP_NAME).exists())
        for perm in (
            'archive.view_image', 'archive.add_image', 'archive.change_image',
            'archive.delete_image', 'archive.change_anime', 'archive.change_profile',
            'storage.view_storageaccount', 'storage.add_backupjob',
            'api_access.view_apitoken', 'api_access.delete_apitoken',
            'gdrive.view_screenshot', 'gdrive.view_googledriveconnection',
        ):
            self.assertTrue(self.member.has_perm(perm), perm)
        for perm in (
            'gdrive.change_screenshot', 'gdrive.delete_screenshot',
            'gdrive.add_googledriveconnection', 'auth.change_user',
        ):
            self.assertFalse(self.member.has_perm(perm), perm)

    def test_member_changelists_open(self):
        index = self.client.get(reverse('admin:index'))
        self.assertEqual(index.status_code, 200)
        self.assertNotIn('permission to view or edit', index.content.decode())
        for name in MEMBER_CHANGELISTS:
            res = self.client.get(reverse(f'admin:{name}_changelist'))
            self.assertEqual(res.status_code, 200, name)

    def test_gdrive_detail_views_hide_tokens_and_block_add(self):
        connection = GoogleDriveConnection.objects.create(
            user=self.member,
            google_account_id='acct@example.com',
            access_token='SECRET-ACCESS',
            refresh_token='SECRET-REFRESH',
        )
        change = self.client.get(
            reverse('admin:gdrive_googledriveconnection_change', args=[connection.pk])
        )
        self.assertEqual(change.status_code, 200)
        body = change.content.decode()
        self.assertNotIn('SECRET-ACCESS', body)
        self.assertNotIn('SECRET-REFRESH', body)
        for name in ('gdrive_googledriveconnection_add', 'gdrive_screenshot_add'):
            res = self.client.get(reverse(f'admin:{name}'))
            self.assertEqual(res.status_code, 403, name)


class MemberGroupScopeTests(TestCase):
    def test_group_is_idempotent_and_limited_to_staff_members(self):
        member = make_member('haruki', 'u1')
        outsider = User.objects.create_user('outsider', password='pw-test-12345', is_staff=True)
        guest = User.objects.create_user('guest', password='pw-test-12345')
        Profile.objects.create(user=guest, public_id='u3')
        ensure_member_admin_group()
        ensure_member_admin_group()
        self.assertEqual(Group.objects.filter(name=MEMBER_GROUP_NAME).count(), 1)
        group = Group.objects.get(name=MEMBER_GROUP_NAME)
        self.assertTrue(member.groups.filter(pk=group.pk).exists())
        self.assertFalse(outsider.groups.filter(pk=group.pk).exists())
        self.assertFalse(guest.groups.filter(pk=group.pk).exists())
        self.assertFalse(outsider.has_perm('archive.view_image'))

    def test_superuser_stays_out_of_the_group(self):
        root = User.objects.create_superuser('root', 'root@example.com', 'pw-test-12345')
        ensure_member_admin_group()
        self.assertFalse(root.groups.filter(name=MEMBER_GROUP_NAME).exists())

    def test_seed_archive_grants_members_access(self):
        with mock.patch.dict(os.environ, {'ANIMEARCHIVE_SEED_DEMO': 'false'}):
            call_command('seed_archive', verbosity=0)
        for username in ('haruki', 'miyu'):
            user = User.objects.get(username=username)
            self.assertTrue(user.is_staff)
            self.assertTrue(user.groups.filter(name=MEMBER_GROUP_NAME).exists(), username)
            self.assertTrue(user.has_perm('archive.change_image'), username)


class GdriveAdminTests(TestCase):
    def setUp(self):
        self.root = User.objects.create_superuser('root', 'root@example.com', 'pw-test-12345')
        self.client.force_login(self.root)
        self.request = RequestFactory().get('/admin/')
        self.request.user = self.root

    def test_every_gdrive_model_is_registered_and_read_only(self):
        for model in GDRIVE_MODELS:
            self.assertIn(model, admin.site._registry, model.__name__)
            model_admin = admin.site._registry[model]
            self.assertFalse(model_admin.has_add_permission(self.request), model.__name__)
            self.assertFalse(model_admin.has_delete_permission(self.request), model.__name__)

    def test_superuser_can_open_gdrive_changelists(self):
        for name in MEMBER_CHANGELISTS:
            if not name.startswith('gdrive_'):
                continue
            res = self.client.get(reverse(f'admin:{name}_changelist'))
            self.assertEqual(res.status_code, 200, name)

    def test_token_fields_are_excluded_from_admin_forms(self):
        connection = GoogleDriveConnection.objects.create(
            user=self.root,
            google_account_id='root@example.com',
            access_token='SECRET-ACCESS',
            refresh_token='SECRET-REFRESH',
        )
        oauth = OAuthState.objects.create(
            user=self.root, state='SECRET-STATE', code_verifier='SECRET-PKCE'
        )
        sync = DriveSyncRecord.objects.create(connection=connection, last_page_token='SECRET-PAGE')

        def field_names(model, obj):
            model_admin = admin.site._registry[model]
            return list(model_admin.get_fields(self.request, obj))

        self.assertNotIn('access_token', field_names(GoogleDriveConnection, connection))
        self.assertNotIn('refresh_token', field_names(GoogleDriveConnection, connection))
        self.assertNotIn('code_verifier', field_names(OAuthState, oauth))
        self.assertNotIn('state', field_names(OAuthState, oauth))
        self.assertNotIn('last_page_token', field_names(DriveSyncRecord, sync))

        pages = [
            reverse('admin:gdrive_googledriveconnection_change', args=[connection.pk]),
            reverse('admin:gdrive_oauthstate_change', args=[oauth.pk]),
            reverse('admin:gdrive_drivesyncrecord_change', args=[sync.pk]),
        ]
        secrets = ('SECRET-ACCESS', 'SECRET-REFRESH', 'SECRET-STATE', 'SECRET-PKCE', 'SECRET-PAGE')
        for page in pages:
            res = self.client.get(page)
            self.assertEqual(res.status_code, 200, page)
            body = res.content.decode()
            for secret in secrets:
                self.assertNotIn(secret, body, f'{secret} leaked on {page}')
