"""Storage-info endpoint tests.

Fixtures are built locally (a storage account plus image locations with
`size_bytes`) so `usedBytes` is derived from location rows, not the dev DB.
"""

from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from archive.models import Anime, Image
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
