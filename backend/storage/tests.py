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
        self.assertEqual(set(volumes), {'haruki-drive@example.com', 'miyu-drive@example.com'})
        self.assertEqual(volumes['haruki-drive@example.com']['usedBytes'], 1000)
        self.assertEqual(volumes['haruki-drive@example.com']['totalBytes'], quota)
        self.assertEqual(volumes['miyu-drive@example.com']['usedBytes'], 2000)
        self.assertEqual(volumes['miyu-drive@example.com']['totalBytes'], quota)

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
