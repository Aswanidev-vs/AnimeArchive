"""Service-layer tests for gdrive (folder, quota, credentials, upload, sync)."""

import time
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.utils import override_settings
from django.utils import timezone

from gdrive import services
from gdrive.exceptions import (
    GoogleAPIError,
    GoogleRateLimited,
    GoogleReauthRequired,
    StorageQuotaExceeded,
)
from gdrive.models import DriveStorageSnapshot, DriveSyncRecord, Screenshot, UploadRecord

from .fakes import (
    FULL_QUOTA,
    REAUTH_REQUIRED_MESSAGE,
    FakeCreds,
    GDriveTestCase,
    connect_user,
    make_http_error,
    make_png_bytes,
    make_screenshot,
    file_create_calls,
)


class ServiceFolderTests(GDriveTestCase):
    def setUp(self):
        super().setUp()
        # No folders pre-registered: search-first ensure must create/reuse
        # based on what each test registers in the fake itself.
        self.fake = self.make_service()
        self.build_mock = self.patch_drive_service(self.fake)
        self.patch_credentials()
        self.conn = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-haru', access='ya29.haru',
        )

    def test_ensure_folder_creates_when_missing(self):
        conn = connect_user(
            self.miyu, sub='g-miyu', email='miyu@example.com',
            folder_id='', refresh='rt-miyu',
        )
        folder_id = services.ensure_screenshot_library_folder(conn, self.fake)
        self.assertTrue(folder_id)
        conn.refresh_from_db()
        self.assertEqual(conn.drive_folder_id, folder_id)
        creates = self.fake.files_resource.create_calls
        self.assertEqual(len(creates), 1)
        body = creates[0]['body']
        self.assertEqual(body.get('name'), 'ScreenshotLibrary')
        self.assertEqual(body.get('mimeType'), 'application/vnd.google-apps.folder')

    def test_ensure_folder_reuses_existing_search_result(self):
        conn = connect_user(
            self.miyu, sub='g-miyu', email='miyu@example.com',
            folder_id='', refresh='rt-miyu',
        )
        self.fake.files_resource.register_folder('folder-found')
        folder_id = services.ensure_screenshot_library_folder(conn, self.fake)
        self.assertEqual(folder_id, 'folder-found')
        self.assertEqual(self.fake.files_resource.create_calls, [])
        conn.refresh_from_db()
        self.assertEqual(conn.drive_folder_id, 'folder-found')

    def test_ensure_folder_reuses_saved_id(self):
        self.fake.files_resource.register_folder('folder-haru')
        self.fake.files_resource.list_calls.clear()
        self.fake.files_resource.create_calls.clear()
        folder_id = services.ensure_screenshot_library_folder(self.conn, self.fake)
        self.assertEqual(folder_id, 'folder-haru')
        self.assertEqual(self.fake.files_resource.create_calls, [])
        self.assertEqual(self.fake.files_resource.list_calls, [])
        self.assertIn('folder-haru',
                      [c['fileId'] for c in self.fake.files_resource.get_calls])

    def test_ensure_folder_recreates_when_saved_id_404(self):
        conn = connect_user(
            self.miyu, sub='g-miyu', email='miyu@example.com',
            folder_id='folder-gone', refresh='rt-miyu',
        )
        folder_id = services.ensure_screenshot_library_folder(conn, self.fake)
        self.assertTrue(folder_id)
        self.assertNotEqual(folder_id, 'folder-gone')
        conn.refresh_from_db()
        self.assertEqual(conn.drive_folder_id, folder_id)
        self.assertEqual(len(self.fake.files_resource.create_calls), 1)


class ServiceQuotaAndCredentialsTests(GDriveTestCase):
    def setUp(self):
        super().setUp()
        self.fake = self.make_service(folder_ids=['folder-haru'])
        self.patch_drive_service(self.fake)
        self.patch_credentials()
        self.conn = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-haru', access='ya29.haru',
        )

    def test_get_storage_quota_limited(self):
        self.fake.about_resource.quota = {
            'limit': '1000', 'usage': '400', 'usageInDrive': '300',
        }
        result = services.get_storage_quota(self.conn, self.fake)
        self.assertEqual(result['connection_id'], self.conn.id)
        self.assertEqual(result['google_account_id'], 'g-haru')
        self.assertNotIn('google_email', result)
        self.assertEqual(result['limit'], 1000)
        self.assertEqual(result['usage'], 400)
        self.assertEqual(result['usageInDrive'], 300)
        self.assertEqual(result['remaining_bytes'], 600)
        self.assertFalse(result['is_unlimited'])

        snapshot = DriveStorageSnapshot.objects.get(connection=self.conn)
        self.assertEqual(snapshot.limit_bytes, 1000)
        self.assertEqual(snapshot.usage_bytes, 400)
        self.assertEqual(snapshot.usage_in_drive_bytes, 300)
        self.assertEqual(snapshot.remaining_bytes, 600)
        self.assertFalse(snapshot.is_unlimited)

    def test_get_storage_quota_unlimited_when_limit_omitted(self):
        self.fake.about_resource.quota = {'usage': '400', 'usageInDrive': '300'}
        result = services.get_storage_quota(self.conn, self.fake)
        self.assertIsNone(result['limit'])
        self.assertIsNone(result['remaining_bytes'])
        self.assertTrue(result['is_unlimited'])
        self.assertEqual(result['usage'], 400)

    def _expire(self, connection):
        from datetime import timedelta
        connection.token_expiry = timezone.now() - timedelta(hours=1)
        connection.save(update_fields=['token_expiry'])
        return connection

    def test_expired_token_refreshes_and_preserves_refresh(self):
        from datetime import timedelta
        self._expire(self.conn)
        FakeCreds.refresh_raises = False
        FakeCreds.refreshed_refresh_token = None

        credentials = services.get_credentials(self.conn)
        self.assertEqual(credentials.token, 'ya29.refreshed')

        self.conn.refresh_from_db()
        self.assertEqual(self.conn.get_access_token(), 'ya29.refreshed')
        self.assertEqual(self.conn.get_refresh_token(), 'rt-haru')
        self.assertGreater(self.conn.token_expiry, timezone.now() - timedelta(seconds=5))
        self.assertFalse(credentials.expired)

    def test_revoked_refresh_token_marks_reauth(self):
        self._expire(self.conn)
        FakeCreds.refresh_raises = True

        with self.assertRaises(GoogleReauthRequired) as caught:
            services.get_credentials(self.conn)
        self.assertEqual(str(caught.exception), REAUTH_REQUIRED_MESSAGE)

        self.conn.refresh_from_db()
        self.assertTrue(self.conn.reauth_required)

    def test_lazy_refresh_failure_marks_reauth(self):
        # Local expiry is still in the future, so get_credentials returns
        # credentials without refreshing; the lazy refresh during an API call
        # must still mark the connection and raise GoogleReauthRequired.
        FakeCreds.refresh_raises = True
        credentials = services.get_credentials(self.conn)
        with self.assertRaises(GoogleReauthRequired):
            credentials.refresh(None)
        self.conn.refresh_from_db()
        self.assertTrue(self.conn.reauth_required)


class ServiceUploadAndSyncTests(GDriveTestCase):
    def setUp(self):
        super().setUp()
        self.fake = self.make_service(folder_ids=['folder-haru', 'folder-miyu'])
        self.patch_drive_service(self.fake)
        self.patch_credentials()
        self.conn = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-haru', access='ya29.haru',
        )
        self.png_bytes = make_png_bytes()

    def _upload(self, connection, user, filename='frame.png', data=None):
        upload = SimpleUploadedFile(
            filename, data if data is not None else self.png_bytes,
            content_type='image/png',
        )
        return services.upload_screenshot(
            connection, user, upload, filename, 'image/png',
            description='rainy frame', tags='edo',
        )

    def test_upload_success_uses_own_folder(self):
        screenshot = self._upload(self.conn, self.haruki)
        self.assertTrue(screenshot.google_file_id)
        self.assertTrue(
            Screenshot.objects.filter(pk=screenshot.pk, connection=self.conn).exists())

        creates = file_create_calls(self.fake)
        self.assertEqual(len(creates), 1)
        self.assertEqual(creates[0]['body'].get('parents'), ['folder-haru'])
        media_body = creates[0]['media_body']
        self.assertIsNotNone(media_body)
        self.assertTrue(getattr(media_body, 'resumable', getattr(media_body, '_resumable', False)))

        record = UploadRecord.objects.get(connection=self.conn, screenshot=screenshot)
        self.assertEqual(record.status, 'completed')
        self.assertEqual(record.google_file_id, screenshot.google_file_id)

    def test_upload_storage_quota_precheck_blocks(self):
        self.fake.about_resource.quota = dict(FULL_QUOTA)
        with self.assertRaises(StorageQuotaExceeded):
            self._upload(self.conn, self.haruki)
        self.assertEqual(file_create_calls(self.fake), [])
        self.assertFalse(Screenshot.objects.filter(connection=self.conn).exists())

        record = UploadRecord.objects.filter(connection=self.conn).order_by('-id').first()
        self.assertIsNotNone(record)
        self.assertEqual(record.status, 'failed')
        self.assertEqual(record.error_code, 'STORAGE_QUOTA_EXCEEDED')

    def test_upload_http_storage_quota_exceeded_maps_507(self):
        self.fake.files_resource.create_error = make_http_error(
            403, 'storageQuotaExceeded', 'Storage quota exceeded')
        with self.assertRaises(StorageQuotaExceeded):
            self._upload(self.conn, self.haruki)

        record = UploadRecord.objects.filter(connection=self.conn).order_by('-id').first()
        self.assertEqual(record.status, 'failed')
        self.assertEqual(record.error_code, 'STORAGE_QUOTA_EXCEEDED')

    def test_upload_rate_limit_maps_429_not_507(self):
        self.fake.files_resource.create_error = make_http_error(
            403, 'rateLimitExceeded', 'Rate limit exceeded')
        with self.assertRaises(GoogleRateLimited):
            self._upload(self.conn, self.haruki)

        record = UploadRecord.objects.filter(connection=self.conn).order_by('-id').first()
        self.assertEqual(record.status, 'failed')
        self.assertEqual(record.error_code, 'GOOGLE_RATE_LIMITED')

    def test_upload_unexpected_failure_is_audited_and_mapped(self):
        self.conn.drive_folder_id = ''
        self.conn.save(update_fields=['drive_folder_id'])
        with mock.patch.object(
            services,
            'ensure_screenshot_library_folder',
            side_effect=RuntimeError('temporary Drive transport failure'),
        ):
            with self.assertRaises(GoogleAPIError) as raised:
                self._upload(self.conn, self.haruki)

        self.assertEqual(raised.exception.code, 'GOOGLE_UPLOAD_FAILED')
        self.assertEqual(raised.exception.http_status, 502)
        record = UploadRecord.objects.filter(connection=self.conn).order_by('-id').first()
        self.assertIsNotNone(record)
        self.assertEqual(record.status, 'failed')
        self.assertEqual(record.error_code, 'GOOGLE_UPLOAD_FAILED')
        self.assertFalse(Screenshot.objects.filter(connection=self.conn).exists())

    def test_sync_upserts_and_marks_missing(self):
        self.fake.files_resource.register_file(
            file_id='file-a', name='a.png', mime_type='image/png', size=111,
            created_time='2026-01-01T01:00:00.000Z', parents=['folder-haru'])
        self.fake.files_resource.register_file(
            file_id='file-b', name='b.png', mime_type='image/png', size=222,
            created_time='2026-01-01T02:00:00.000Z', parents=['folder-haru'])
        stale = make_screenshot(
            self.conn, uploaded_by=self.haruki, google_file_id='file-old',
            filename='old.png', status='available')

        record = services.sync_connection(self.conn, 'full')

        shot_a = Screenshot.objects.get(connection=self.conn, google_file_id='file-a')
        shot_b = Screenshot.objects.get(connection=self.conn, google_file_id='file-b')
        self.assertEqual(shot_a.status, 'available')
        self.assertEqual(shot_b.status, 'available')
        stale.refresh_from_db()
        self.assertEqual(stale.status, 'missing')

        self.assertEqual(record.status, 'completed')
        self.assertGreaterEqual(record.files_processed, 2)
        self.assertGreaterEqual(record.files_updated, 2)
        self.assertTrue(
            DriveSyncRecord.objects.filter(pk=record.pk, status='completed').exists())

    def test_sync_recurses_into_series_subfolders(self):
        # Real uploads live in ScreenshotLibrary/<series>/ subfolders. A
        # full sync must descend into them; listing only the library root
        # marks every real screenshot missing (breaking preview URLs).
        self.fake.files_resource.register_file(
            file_id='series-edo', name='Shadows of Edo',
            mime_type='application/vnd.google-apps.folder', size=0,
            parents=['folder-haru'])
        self.fake.files_resource.register_file(
            file_id='file-c', name='c.png', mime_type='image/png', size=333,
            created_time='2026-01-01T03:00:00.000Z', parents=['series-edo'])
        # Previously wrongly marked missing by a root-only full sync.
        shot_c = make_screenshot(
            self.conn, uploaded_by=self.haruki, google_file_id='file-c',
            filename='c.png', status='missing')
        stale = make_screenshot(
            self.conn, uploaded_by=self.haruki, google_file_id='file-gone',
            filename='gone.png', status='available')

        record = services.sync_connection(self.conn, 'full')

        shot_c.refresh_from_db()
        self.assertEqual(shot_c.status, 'available')
        stale.refresh_from_db()
        self.assertEqual(stale.status, 'missing')
        # The series folder itself must not be upserted as a screenshot.
        self.assertFalse(
            Screenshot.objects.filter(
                connection=self.conn, google_file_id='series-edo').exists())
        self.assertEqual(record.status, 'completed')


class SeriesFolderAndDeleteTests(GDriveTestCase):
    """Per-series subfolders under ScreenshotLibrary, and Drive deletion."""

    def setUp(self):
        super().setUp()
        self.fake = self.make_service(folder_ids=['folder-haru'])
        self.patch_drive_service(self.fake)
        self.patch_credentials()
        self.conn = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-haru', access='ya29.haru',
        )
        self.png_bytes = make_png_bytes()

    def _upload(self, series_name=''):
        upload = SimpleUploadedFile('frame.png', self.png_bytes, content_type='image/png')
        return services.upload_screenshot(
            self.conn, self.haruki, upload, 'frame.png', 'image/png',
            series_name=series_name,
        )

    def test_upload_creates_series_subfolder_under_screenshot_library(self):
        self._upload(series_name='Shadows of Edo')

        folder_ids = [
            entry['id'] for entry in self.fake.files_resource.files.values()
            if entry.get('name') == 'Shadows of Edo'
        ]
        self.assertEqual(len(folder_ids), 1)
        series_folder = self.fake.files_resource.files[folder_ids[0]]
        self.assertEqual(series_folder.get('parents'), ['folder-haru'])

        creates = file_create_calls(self.fake)
        file_creates = [c for c in creates if c['body'].get('parents') != ['folder-haru']]
        self.assertEqual(file_creates[0]['body'].get('parents'), [folder_ids[0]])

    def test_series_subfolder_is_reused_for_the_next_upload(self):
        self._upload(series_name='Shadows of Edo')
        self._upload(series_name='Shadows of Edo')

        folders = [
            entry for entry in self.fake.files_resource.files.values()
            if entry.get('name') == 'Shadows of Edo'
        ]
        self.assertEqual(len(folders), 1)

    def test_upload_without_series_name_lands_in_the_library_root(self):
        self._upload(series_name='')
        creates = file_create_calls(self.fake)
        self.assertEqual(creates[0]['body'].get('parents'), ['folder-haru'])

    def test_upload_recovers_when_saved_library_folder_is_gone(self):
        # A stale drive_folder_id (folder deleted in Drive) used to be taken
        # on trust; the upload must re-discover the library instead.
        self.conn.drive_folder_id = 'folder-deleted'
        self.conn.save(update_fields=['drive_folder_id'])

        screenshot = self._upload(series_name='Shadows of Edo')

        self.assertTrue(screenshot.google_file_id)
        self.conn.refresh_from_db()
        self.assertNotEqual(self.conn.drive_folder_id, 'folder-deleted')
        self.assertIn(self.conn.drive_folder_id, self.fake.files_resource.files)

    def test_delete_screenshot_removes_drive_file_and_row(self):
        screenshot = self._upload(series_name='Shadows of Edo')
        self.assertIn(screenshot.google_file_id, self.fake.files_resource.files)

        services.delete_screenshot(screenshot)

        self.assertEqual(
            self.fake.files_resource.delete_calls,
            [{'fileId': screenshot.google_file_id}],
        )
        self.assertNotIn(screenshot.google_file_id, self.fake.files_resource.files)
        self.assertFalse(Screenshot.objects.filter(pk=screenshot.pk).exists())

    def test_delete_screenshot_tolerates_missing_drive_file(self):
        screenshot = self._upload(series_name='Shadows of Edo')
        folder_id = self._folder_by_name('Shadows of Edo')[0]['id']
        self.fake.files_resource.files.pop(screenshot.google_file_id)

        services.delete_screenshot(screenshot, folder_name='Shadows of Edo')

        self.assertFalse(Screenshot.objects.filter(pk=screenshot.pk).exists())
        self.assertNotIn(folder_id, self.fake.files_resource.files)

    def _folder_by_name(self, name):
        return [
            entry for entry in self.fake.files_resource.files.values()
            if entry.get('name') == name
            and entry.get('mimeType') == 'application/vnd.google-apps.folder'
        ]

    def test_delete_removes_empty_series_folder_only_after_last_file(self):
        first = self._upload(series_name='Shadows of Edo')
        second = self._upload(series_name='Shadows of Edo')
        folder_id = self._folder_by_name('Shadows of Edo')[0]['id']

        services.delete_screenshot(first, folder_name='Shadows of Edo')
        self.assertIn(folder_id, self.fake.files_resource.files)

        services.delete_screenshot(second, folder_name='Shadows of Edo')
        self.assertNotIn(folder_id, self.fake.files_resource.files)
        self.assertIn('folder-haru', self.fake.files_resource.files)

    def test_delete_removes_empty_collection_covers_folder(self):
        screenshot = self._upload(series_name='Collection Covers')
        folder_id = self._folder_by_name('Collection Covers')[0]['id']

        services.delete_screenshot(screenshot, folder_name='Collection Covers')

        self.assertNotIn(folder_id, self.fake.files_resource.files)
        self.assertIn('folder-haru', self.fake.files_resource.files)

    def test_folder_cleanup_failure_does_not_fail_delete(self):
        screenshot = self._upload(series_name='Shadows of Edo')
        folder_id = self._folder_by_name('Shadows of Edo')[0]['id']

        with mock.patch.object(
            self.fake.files_resource, 'list',
            side_effect=RuntimeError('drive list down'),
        ):
            services.delete_screenshot(screenshot, folder_name='Shadows of Edo')

        self.assertFalse(Screenshot.objects.filter(pk=screenshot.pk).exists())
        self.assertNotIn(screenshot.google_file_id, self.fake.files_resource.files)
        self.assertIn(folder_id, self.fake.files_resource.files)

    def test_prune_empty_drive_folders_command(self):
        import io

        from django.core.management import call_command

        library = self.fake.files_resource
        for folder_id, name in (
            ('folder-pokemon', 'Pokémon: Ultimate Journeys'),
            ('folder-covers', 'Collection Covers'),
            ('folder-keep', 'Keep Me'),
        ):
            library.register_folder(folder_id, name=name)
            library.files[folder_id]['parents'] = ['folder-haru']
        library.register_file(
            file_id='file-keep', name='frame.png', parents=['folder-keep'],
        )

        removed = services.prune_empty_series_folders(self.conn, dry_run=True)
        self.assertCountEqual(
            removed, ['Pokémon: Ultimate Journeys', 'Collection Covers']
        )
        self.assertIn('folder-pokemon', library.files)
        self.assertIn('folder-covers', library.files)

        out = io.StringIO()
        call_command('prune_empty_drive_folders', '--dry-run', stdout=out)
        self.assertIn('Dry run: would remove 2 empty folder(s).', out.getvalue())
        self.assertIn('folder-pokemon', library.files)

        out = io.StringIO()
        call_command('prune_empty_drive_folders', stdout=out)
        self.assertIn('Removed 2 empty folder(s).', out.getvalue())
        self.assertNotIn('folder-pokemon', library.files)
        self.assertNotIn('folder-covers', library.files)
        self.assertIn('folder-keep', library.files)
        self.assertIn('file-keep', library.files)
        self.assertIn('folder-haru', library.files)


class PreviewSigningAndCacheTests(GDriveTestCase):
    def setUp(self):
        super().setUp()
        self.fake = self.make_service(folder_ids=['folder-haru'])
        self.patch_drive_service(self.fake)
        self.patch_credentials()
        self.conn = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-haru', access='ya29.haru',
        )

    def test_signed_preview_is_stable_within_its_window(self):
        with override_settings(DRIVE_PREVIEW_URL_TTL_SECONDS=3600):
            base = (int(time.time()) // 3600) * 3600
            expiry = services.preview_expiry(now=base)
            self.assertEqual(expiry, (base // 3600 + 2) * 3600)
            self.assertEqual(services.preview_expiry(now=base + 3599), expiry)

            signature = services.sign_drive_preview('file-sig', expires_at=expiry)
            self.assertEqual(
                signature, services.sign_drive_preview('file-sig', expires_at=expiry)
            )
            self.assertTrue(
                services.verify_drive_preview('file-sig', signature, expires_at=expiry)
            )
            self.assertFalse(
                services.verify_drive_preview('file-other', signature, expires_at=expiry)
            )
            self.assertFalse(
                services.verify_drive_preview(
                    'file-sig', signature, expires_at=expiry + 3600
                )
            )

            past = int(time.time()) - 10
            expired = services.sign_drive_preview('file-sig', expires_at=past)
            self.assertFalse(
                services.verify_drive_preview('file-sig', expired, expires_at=past)
            )

    def test_stream_cache_stores_and_respects_file_size_limit(self):
        yielded = b''.join(
            services.stream_cached_drive_bytes(
                'file-cache', iter([b'abc', b'def'])
            )
        )
        self.assertEqual(yielded, b'abcdef')
        cached = services.get_cached_drive_path('file-cache')
        self.assertIsNotNone(cached)
        self.assertEqual(cached.read_bytes(), b'abcdef')

        with override_settings(DRIVE_PREVIEW_CACHE_MAX_FILE_BYTES=2):
            yielded = b''.join(
                services.stream_cached_drive_bytes(
                    'file-cache-too-big', iter([b'abc', b'def'])
                )
            )
        self.assertEqual(yielded, b'abcdef')
        self.assertIsNone(services.get_cached_drive_path('file-cache-too-big'))

    def test_store_cached_drive_bytes_seeds_cache_atomically(self):
        stored = services.store_cached_drive_bytes('file-seed', b'seeded-bytes')
        self.assertTrue(stored)
        cached = services.get_cached_drive_path('file-seed')
        self.assertIsNotNone(cached)
        self.assertEqual(cached.read_bytes(), b'seeded-bytes')
        cache_dir = services._preview_cache_dir()
        tmp_files = [p for p in cache_dir.rglob('*.tmp') if p.is_file()]
        self.assertEqual(tmp_files, [])

    def test_store_cached_drive_bytes_rejects_oversized_payload(self):
        with override_settings(DRIVE_PREVIEW_CACHE_MAX_FILE_BYTES=2):
            stored = services.store_cached_drive_bytes('file-seed-big', b'abc')
        self.assertFalse(stored)
        self.assertIsNone(services.get_cached_drive_path('file-seed-big'))

    def test_store_cached_drive_bytes_skips_when_cache_limits_disabled(self):
        for setting, value in (
            ('DRIVE_PREVIEW_CACHE_TTL_SECONDS', 0),
            ('DRIVE_PREVIEW_CACHE_TTL_SECONDS', -1),
            ('DRIVE_PREVIEW_CACHE_MAX_BYTES', 0),
            ('DRIVE_PREVIEW_CACHE_MAX_BYTES', -1),
        ):
            file_id = f'file-seed-off-{setting.casefold()}-{value}'
            with self.subTest(setting=setting, value=value):
                with override_settings(**{setting: value}):
                    stored = services.store_cached_drive_bytes(file_id, b'abc')
                self.assertFalse(stored)
                self.assertIsNone(services.get_cached_drive_path(file_id))
                self.assertFalse(services._preview_cache_path(file_id).exists())

    def test_store_cached_drive_bytes_skips_empty_payload(self):
        self.assertFalse(services.store_cached_drive_bytes('file-seed-empty', b''))
        self.assertIsNone(services.get_cached_drive_path('file-seed-empty'))
        self.assertFalse(services._preview_cache_path('file-seed-empty').exists())

    def test_store_cached_drive_bytes_tolerates_replace_failure(self):
        with mock.patch.object(services.os, 'replace', side_effect=OSError('disk full')):
            stored = services.store_cached_drive_bytes('file-seed-error', b'abc')
        self.assertFalse(stored)
        self.assertIsNone(services.get_cached_drive_path('file-seed-error'))
        cache_dir = services._preview_cache_dir()
        tmp_files = [p for p in cache_dir.rglob('*.tmp') if p.is_file()]
        self.assertEqual(tmp_files, [])

    def test_store_cached_drive_bytes_prunes_to_max_total_bytes(self):
        with override_settings(DRIVE_PREVIEW_CACHE_MAX_BYTES=5):
            self.assertTrue(
                services.store_cached_drive_bytes('file-evict-a', b'aaaa')
            )
            services.store_cached_drive_bytes('file-evict-b', b'bbbb')
            cache_dir = services._preview_cache_dir()
            remaining = [
                p for p in cache_dir.rglob('*')
                if p.is_file() and not p.name.endswith('.tmp')
            ]
            self.assertEqual(len(remaining), 1)
            self.assertLessEqual(sum(p.stat().st_size for p in remaining), 5)

    def test_delete_drive_file_removes_cached_copy(self):
        self.fake.register_file(
            file_id='file-cache-del', name='frame.png', parents=['folder-haru']
        )
        shot = make_screenshot(
            self.conn, uploaded_by=self.haruki, google_file_id='file-cache-del'
        )
        cached = services._preview_cache_path('file-cache-del')
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(b'cached')

        services.delete_drive_file(shot)

        self.assertFalse(cached.exists())

