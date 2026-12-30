"""Gallery API tests: unified listing, membership, detail/preview/download."""

import time
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone
from google.auth.exceptions import RefreshError
from rest_framework.test import APIClient

from .fakes import (
    FILES_URL,
    FakeCreds,
    FakeMediaIoBaseDownload,
    GDriveTestCase,
    connect_user,
    file_url,
    make_png_bytes,
    make_screenshot,
    make_user,
    response_body_bytes,
    response_payload,
)


class GalleryApiTests(GDriveTestCase):
    def setUp(self):
        super().setUp()
        self.fake = self.make_service(folder_ids=['folder-haru', 'folder-miyu'])
        self.patch_drive_service(self.fake)
        self.patch_credentials()
        self.conn_h = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-haru', access='ya29.haru')
        self.conn_m = connect_user(
            self.miyu, sub='g-miyu', email='miyu@example.com',
            folder_id='folder-miyu', refresh='rt-miyu', access='ya29.miyu')
        self.client.force_authenticate(user=self.haruki)

    def _shot(self, connection, user, google_file_id, filename='frame.png',
              mime_type='image/png', days_ago=0):
        return make_screenshot(
            connection, uploaded_by=user, google_file_id=google_file_id,
            filename=filename, mime_type=mime_type,
            drive_created_at=timezone.now() - timedelta(days=days_ago))

    def test_both_members_see_unified_gallery_with_source(self):
        self._shot(self.conn_h, self.haruki, 'file-haru-1', filename='haru.png')
        self._shot(self.conn_m, self.miyu, 'file-miyu-1', filename='miyu.jpg',
                   mime_type='image/jpeg')

        response = self.client.get(FILES_URL)
        self.assertEqual(response.status_code, 200, response_payload(response))
        _, results = self.list_payload(response)
        by_file_id = {item['google_file_id']: item for item in results}
        self.assertIn('file-haru-1', by_file_id)
        self.assertIn('file-miyu-1', by_file_id)

        haru_item = by_file_id['file-haru-1']
        self.assertNotIn('source_google_email', haru_item)
        self.assertNotIn('haru@example.com', str(response_payload(response)))
        self.assertEqual(haru_item['source_google_account_id'], 'g-haru')
        self.assertEqual(haru_item['uploader_id'], self.haruki.id)
        self.assertEqual(haru_item['uploader_username'], 'haruki')

        miyu_item = by_file_id['file-miyu-1']
        self.assertNotIn('source_google_email', miyu_item)
        self.assertEqual(miyu_item['source_google_account_id'], 'g-miyu')
        self.assertEqual(miyu_item['uploader_id'], self.miyu.id)
        self.assertEqual(miyu_item['uploader_username'], 'miyu')

    def test_non_member_cannot_list(self):
        self._shot(self.conn_h, self.haruki, 'file-haru-1')
        sora = make_user('sora')
        self.client.force_authenticate(user=sora)
        response = self.client.get(FILES_URL)
        self.assert_error_response(response, 403, 'PERMISSION_DENIED')

    def test_anonymous_cannot_list(self):
        response = APIClient().get(FILES_URL)
        self.assertIn(response.status_code, (401, 403))

    def test_list_filter_by_connection_and_mime(self):
        self._shot(self.conn_h, self.haruki, 'file-haru-png')
        self._shot(self.conn_m, self.miyu, 'file-miyu-png')
        self._shot(self.conn_m, self.miyu, 'file-miyu-jpg',
                   filename='miyu.jpg', mime_type='image/jpeg')

        response = self.client.get(FILES_URL, {'connection': self.conn_m.id})
        self.assertEqual(response.status_code, 200, response_payload(response))
        _, results = self.list_payload(response)
        ids = {item['google_file_id'] for item in results}
        self.assertEqual(ids, {'file-miyu-png', 'file-miyu-jpg'})

        response = self.client.get(FILES_URL, {'mime_type': 'image/png'})
        self.assertEqual(response.status_code, 200, response_payload(response))
        _, results = self.list_payload(response)
        ids = {item['google_file_id'] for item in results}
        self.assertEqual(ids, {'file-haru-png', 'file-miyu-png'})

    def test_list_pagination(self):
        for index in (1, 2, 3):
            self._shot(self.conn_h, self.haruki, f'file-page-{index}',
                       days_ago=3 - index)

        response = self.client.get(FILES_URL, {'page_size': 2})
        self.assertEqual(response.status_code, 200, response_payload(response))
        payload, results = self.list_payload(response)
        self.assertEqual(payload.get('count'), 3)
        self.assertEqual(len(results), 2)
        self.assertIsNotNone(payload.get('next'))

        response = self.client.get(FILES_URL, {'page': 2, 'page_size': 2})
        self.assertEqual(response.status_code, 200, response_payload(response))
        payload, results = self.list_payload(response)
        self.assertEqual(payload.get('count'), 3)
        self.assertEqual(len(results), 1)

    def test_detail_404_for_unknown_file(self):
        response = self.client.get(file_url('nope'))
        self.assert_error_response(response, 404, 'FILE_NOT_FOUND')

    def test_detail_404_for_other_user_only_file_when_not_member(self):
        self._shot(self.conn_h, self.haruki, 'file-haru-only')
        sora = make_user('sora')
        self.client.force_authenticate(user=sora)
        response = self.client.get(file_url('file-haru-only'))
        self.assert_error_response(response, 403, 'PERMISSION_DENIED')

        self.client.force_authenticate(user=self.haruki)
        response = self.client.get(file_url('nope'))
        self.assert_error_response(response, 404, 'FILE_NOT_FOUND')

    def test_preview_streams_from_correct_connection(self):
        png_bytes = make_png_bytes()
        FakeMediaIoBaseDownload.content_by_file_id['file-miyu-preview'] = png_bytes
        self._shot(self.conn_m, self.miyu, 'file-miyu-preview')
        FakeCreds.instances.clear()
        self.fake.files_resource.get_media_calls.clear()

        response = self.client.get(file_url('file-miyu-preview', 'preview'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            b''.join(response.streaming_content), png_bytes
        )
        content_type = response.headers.get('Content-Type', '')
        self.assertTrue(content_type.startswith('image/png'), content_type)
        self.assertEqual(self.fake.files_resource.get_media_calls[-1],
                         'file-miyu-preview')
        # The drive service must have been built from miyu's credentials.
        refresh_tokens = [creds.refresh_token for creds in FakeCreds.instances]
        self.assertIn('rt-miyu', refresh_tokens)

    def test_download_sets_attachment_and_filename(self):
        png_bytes = make_png_bytes()
        FakeMediaIoBaseDownload.content_by_file_id['file-haru-dl'] = png_bytes
        self._shot(self.conn_h, self.haruki, 'file-haru-dl',
                   filename='haru-frame.png')

        response = self.client.get(file_url('file-haru-dl', 'download'))
        self.assertEqual(response.status_code, 200)
        disposition = response.headers.get('Content-Disposition', '')
        self.assertIn('attachment', disposition)
        self.assertIn('haru-frame.png', disposition)
        self.assertEqual(
            b''.join(response.streaming_content), png_bytes
        )

    def test_preview_second_request_is_served_from_disk_cache(self):
        png_bytes = make_png_bytes()
        FakeMediaIoBaseDownload.content_by_file_id['file-miyu-cached'] = png_bytes
        self._shot(self.conn_m, self.miyu, 'file-miyu-cached')

        first = self.client.get(file_url('file-miyu-cached', 'preview'))
        self.assertEqual(first.status_code, 200)
        self.assertEqual(b''.join(first.streaming_content), png_bytes)
        self.assertEqual(first.headers.get('Cache-Control'), 'private, no-store')
        self.fake.files_resource.get_media_calls.clear()

        second = self.client.get(file_url('file-miyu-cached', 'preview'))
        self.assertEqual(second.status_code, 200)
        self.assertEqual(b''.join(second.streaming_content), png_bytes)
        self.assertEqual(self.fake.files_resource.get_media_calls, [])

    def test_preview_revoked_token_returns_401_and_marks_reauth(self):
        self._shot(self.conn_h, self.haruki, 'file-revoked-preview')
        with mock.patch.object(
            FakeMediaIoBaseDownload,
            'next_chunk',
            side_effect=RefreshError('invalid_grant: Token has been expired or revoked.'),
        ):
            response = self.client.get(file_url('file-revoked-preview', 'preview'))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['code'], 'GOOGLE_REAUTH_REQUIRED')
        self.conn_h.refresh_from_db()
        self.assertTrue(self.conn_h.reauth_required)

    def test_preview_stalled_download_times_out_with_504(self):
        self._shot(self.conn_m, self.miyu, 'file-miyu-stalled')

        def stalled(shot):
            time.sleep(2)
            yield b'stalled-bytes'

        started = time.monotonic()
        with override_settings(DRIVE_PREVIEW_FIRST_CHUNK_TIMEOUT_SECONDS=0.2):
            with mock.patch(
                'gdrive.services.download_screenshot',
                side_effect=lambda shot: stalled(shot),
            ):
                response = self.client.get(file_url('file-miyu-stalled', 'preview'))
        elapsed = time.monotonic() - started
        self.assertEqual(response.status_code, 504)
        self.assertEqual(response.json()['code'], 'GOOGLE_PREVIEW_TIMEOUT')
        # Must fail fast, not after the generator's 2s sleep.
        self.assertLess(elapsed, 1.5)

    def test_preview_disconnected_connection_returns_400(self):
        self._shot(self.conn_m, self.miyu, 'file-miyu-disc')
        self.conn_m.is_connected = False
        self.conn_m.save(update_fields=['is_connected'])

        response = self.client.get(file_url('file-miyu-disc', 'preview'))
        self.assert_error_response(response, 400, 'GOOGLE_NOT_CONNECTED')
