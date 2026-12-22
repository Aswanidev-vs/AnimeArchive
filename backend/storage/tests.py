"""Storage-info endpoint tests.

Fixtures are built locally (a storage account plus image locations with
`size_bytes`) so `usedBytes` is derived from location rows, not the dev DB.
"""

from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from archive.models import Anime, Image
from gdrive.models import DriveStorageSnapshot, GoogleDriveConnection
from storage.models import ImageLocation, StorageAccount


class StorageInfoTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(username='haruki')
        # Storage info is a staff-only surface.
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.owner)
        self.anime = Anime.objects.create(title='Shadows of Edo')
        self.account = StorageAccount.objects.create(
            owner=self.owner, provider=StorageAccount.LOCAL,
            account_label='Local archive disk',
            connection_status=StorageAccount.CONNECTED,
            quota_bytes=50 * 1024 * 1024 * 1024,
        )

    def test_storage_info_derives_usage_from_locations(self):
        img1 = Image.objects.create(anime=self.anime, title='Frame A', uploaded_by=self.owner)
        img2 = Image.objects.create(anime=self.anime, title='Frame B', uploaded_by=self.owner)
        ImageLocation.objects.create(
            image=img1, storage_account=self.account, object_key='originals/a.png',
            location_type=ImageLocation.ORIGINAL, size_bytes=12345,
        )
        ImageLocation.objects.create(
            image=img2, storage_account=self.account, object_key='originals/b.png',
            location_type=ImageLocation.ORIGINAL, size_bytes=5000,
        )

        res = self.client.get('/api/storage/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        info = res.json()
        self.assertEqual(
            set(info), {'provider', 'connected', 'totalBytes', 'usedBytes', 'volumes'},
        )
        self.assertTrue(info['connected'])
        self.assertGreater(info['usedBytes'], 0)
        self.assertEqual(info['usedBytes'], 17345)
        self.assertEqual(info['totalBytes'], 50 * 1024 * 1024 * 1024)
        self.assertEqual(len(info['volumes']), 1)
        self.assertEqual(info['volumes'][0]['usedBytes'], 17345)

    def test_storage_info_falls_back_to_non_drive_providers(self):
        StorageAccount.objects.all().delete()
        quota = 10 * 1024 ** 3
        b2 = StorageAccount.objects.create(
            owner=self.owner, provider=StorageAccount.B2,
            account_label='Backblaze archive', connection_status=StorageAccount.CONNECTED,
            quota_bytes=quota,
        )
        image = Image.objects.create(anime=self.anime, title='B2 frame', uploaded_by=self.owner)
        ImageLocation.objects.create(
            image=image, storage_account=b2, object_key='b2/a',
            location_type=ImageLocation.ORIGINAL, size_bytes=1234,
        )

        res = self.client.get('/api/storage/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        info = res.json()
        self.assertEqual(info['provider'], 'Backblaze B2')
        self.assertTrue(info['connected'])
        self.assertEqual(info['totalBytes'], quota)
        self.assertEqual(info['usedBytes'], 1234)
        self.assertEqual(info['volumes'], [{
            'name': 'Backblaze archive',
            'usedBytes': 1234,
            'totalBytes': quota,
        }])

    def test_storage_info_without_accounts_reports_disconnected(self):
        StorageAccount.objects.all().delete()
        res = self.client.get('/api/storage/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        info = res.json()
        self.assertEqual(info['volumes'], [])
        self.assertEqual(info['usedBytes'], 0)
        self.assertIs(info['connected'], False)

    def test_storage_info_uses_member_drive_quotas_when_connected(self):
        miyu = User.objects.create_user(username='miyu')
        haruki_conn = GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-haruki',
            google_email='haruki-drive@example.com', is_connected=True,
        )
        miyu_conn = GoogleDriveConnection.objects.create(
            user=miyu, google_account_id='g-miyu',
            google_email='miyu-drive@example.com', is_connected=True,
        )
        quota = 15 * 1024 ** 3
        DriveStorageSnapshot.objects.create(connection=haruki_conn, limit_bytes=quota)
        DriveStorageSnapshot.objects.create(connection=miyu_conn, limit_bytes=quota)

        haruki_account = StorageAccount.objects.create(
            provider=StorageAccount.GDRIVE, account_label='haruki-drive@example.com',
            owner=self.owner,
            credentials_reference=f'gdrive-connection:{haruki_conn.pk}',
            connection_status=StorageAccount.CONNECTED,
        )
        miyu_account = StorageAccount.objects.create(
            provider=StorageAccount.GDRIVE, account_label='miyu-drive@example.com',
            owner=miyu,
            credentials_reference=f'gdrive-connection:{miyu_conn.pk}',
            connection_status=StorageAccount.CONNECTED,
        )
        image = Image.objects.create(anime=self.anime, title='Frame', uploaded_by=self.owner)
        ImageLocation.objects.create(
            image=image, storage_account=haruki_account,
            object_key='drive/a', location_type=ImageLocation.ORIGINAL, size_bytes=1000,
        )
        ImageLocation.objects.create(
            image=image, storage_account=miyu_account,
            object_key='drive/b', location_type=ImageLocation.ORIGINAL, size_bytes=2000,
        )
        ImageLocation.objects.create(
            image=image, storage_account=self.account,
            object_key='local/cache', location_type=ImageLocation.THUMBNAIL, size_bytes=3000,
        )

        res = self.client.get('/api/storage/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        info = res.json()
        self.assertEqual(info['provider'], 'Google Drive')
        self.assertTrue(info['connected'])
        self.assertEqual(info['totalBytes'], 2 * quota)
        self.assertEqual(info['usedBytes'], 3000)
        volumes = {v['name']: v for v in info['volumes']}
        # Labels are member names, never Google account emails.
        self.assertEqual(set(volumes), {"haruki's Drive", "miyu's Drive"})
        self.assertEqual(volumes["haruki's Drive"]['usedBytes'], 1000)
        self.assertEqual(volumes["haruki's Drive"]['totalBytes'], quota)
        self.assertEqual(volumes["miyu's Drive"]['usedBytes'], 2000)
        self.assertEqual(volumes["miyu's Drive"]['totalBytes'], quota)
        self.assertNotIn('example.com', res.content.decode())

    def test_storage_info_falls_back_to_saved_account_quota(self):
        haruki_conn = GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-haruki-2',
            google_email='haruki-drive@example.com', is_connected=True,
        )
        quota = 15 * 1024 ** 3
        StorageAccount.objects.create(
            provider=StorageAccount.GDRIVE, account_label='haruki-drive@example.com',
            owner=self.owner,
            credentials_reference=f'gdrive-connection:{haruki_conn.pk}',
            connection_status=StorageAccount.CONNECTED, quota_bytes=quota,
        )
        res = self.client.get('/api/storage/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        info = res.json()
        self.assertEqual(info['totalBytes'], quota)
        self.assertEqual(len(info['volumes']), 1)
        self.assertEqual(info['volumes'][0]['totalBytes'], quota)

    def test_storage_info_ignores_disconnected_drive_connection_and_uses_local_fallback(self):
        quota = 15 * 1024 ** 3
        stale_conn = GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-stale',
            google_email='stale-drive@example.com', is_connected=False,
        )
        DriveStorageSnapshot.objects.create(connection=stale_conn, limit_bytes=quota)
        stale_account = StorageAccount.objects.create(
            provider=StorageAccount.GDRIVE, account_label='stale-drive@example.com',
            owner=self.owner,
            credentials_reference=f'gdrive-connection:{stale_conn.pk}',
            connection_status=StorageAccount.CONNECTED,
            quota_bytes=99 * 1024 ** 3,
        )
        image = Image.objects.create(anime=self.anime, title='Stale frame', uploaded_by=self.owner)
        ImageLocation.objects.create(
            image=image, storage_account=stale_account,
            object_key='drive/stale', location_type=ImageLocation.ORIGINAL, size_bytes=777,
        )

        res = self.client.get('/api/storage/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        info = res.json()
        self.assertEqual(info['provider'], 'Local disk')
        self.assertTrue(info['connected'])
        self.assertEqual(info['totalBytes'], 50 * 1024 * 1024 * 1024)
        self.assertEqual(info['usedBytes'], 0)
        self.assertEqual(len(info['volumes']), 1)
        self.assertEqual(info['volumes'][0]['name'], 'Local archive disk')
        self.assertEqual(info['volumes'][0]['totalBytes'], 50 * 1024 * 1024 * 1024)

    def test_storage_info_only_reports_connected_member_drive_when_others_disconnected(self):
        miyu = User.objects.create_user(username='miyu')
        quota = 15 * 1024 ** 3
        haruki_conn = GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-haruki-live',
            google_email='haruki-drive@example.com', is_connected=True,
        )
        stale_conn = GoogleDriveConnection.objects.create(
            user=miyu, google_account_id='g-miyu-stale',
            google_email='miyu-drive@example.com', is_connected=False,
        )
        DriveStorageSnapshot.objects.create(connection=haruki_conn, limit_bytes=quota)
        DriveStorageSnapshot.objects.create(connection=stale_conn, limit_bytes=100 * 1024 ** 3)

        haruki_account = StorageAccount.objects.create(
            provider=StorageAccount.GDRIVE, account_label='haruki-drive@example.com',
            owner=self.owner,
            credentials_reference=f'gdrive-connection:{haruki_conn.pk}',
            connection_status=StorageAccount.CONNECTED,
        )
        stale_account = StorageAccount.objects.create(
            provider=StorageAccount.GDRIVE, account_label='miyu-drive@example.com',
            owner=miyu,
            credentials_reference=f'gdrive-connection:{stale_conn.pk}',
            connection_status=StorageAccount.CONNECTED,
            quota_bytes=100 * 1024 ** 3,
        )
        image = Image.objects.create(anime=self.anime, title='Active frame', uploaded_by=self.owner)
        ImageLocation.objects.create(
            image=image, storage_account=haruki_account,
            object_key='drive/live', location_type=ImageLocation.ORIGINAL, size_bytes=1000,
        )
        ImageLocation.objects.create(
            image=image, storage_account=stale_account,
            object_key='drive/stale', location_type=ImageLocation.ORIGINAL, size_bytes=2000,
        )

        res = self.client.get('/api/storage/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        info = res.json()
        self.assertEqual(info['provider'], 'Google Drive')
        self.assertTrue(info['connected'])
        self.assertEqual(info['totalBytes'], quota)
        self.assertEqual(info['usedBytes'], 1000)
        self.assertEqual(
            info['volumes'],
            [{
                'name': "haruki's Drive",
                'usedBytes': 1000,
                'totalBytes': quota,
            }],
        )

    def test_storage_info_with_only_disconnected_drive_reports_not_connected(self):
        StorageAccount.objects.all().delete()
        stale_conn = GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-only-stale',
            google_email='stale-drive@example.com', is_connected=False,
        )
        StorageAccount.objects.create(
            provider=StorageAccount.GDRIVE, account_label='stale-drive@example.com',
            owner=self.owner,
            credentials_reference=f'gdrive-connection:{stale_conn.pk}',
            connection_status=StorageAccount.CONNECTED,
            quota_bytes=99 * 1024 ** 3,
        )

        res = self.client.get('/api/storage/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        info = res.json()
        self.assertEqual(info['provider'], 'Not connected')
        self.assertIs(info['connected'], False)
        self.assertEqual(info['totalBytes'], 0)
        self.assertEqual(info['usedBytes'], 0)
        self.assertEqual(info['volumes'], [])

    def test_storage_info_requires_sign_in(self):
        res = APIClient().get('/api/storage/')
        self.assertIn(res.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_storage_info_rejects_signed_in_non_staff_member(self):
        member = User.objects.create_user(username='miyu')
        self.client.force_authenticate(user=member)
        res = self.client.get('/api/storage/')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.content)
