"""Drive API tests: upload validation/ownership, storage, reauth shape."""

from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.utils import override_settings
from django.utils import timezone

from gdrive.models import GalleryMember, GoogleDriveConnection, Screenshot

from .fakes import (
    FULL_QUOTA,
    REAUTH_REQUIRED_MESSAGE,
    FakeCreds,
    GDriveTestCase,
    connect_user,
    file_create_calls,
    make_png_bytes,
    make_user,
    response_payload,
    STORAGE_URL,
    UPLOAD_URL,
)


class DriveApiTests(GDriveTestCase):
    def setUp(self):
        super().setUp()
        self.fake = self.make_service(folder_ids=['folder-haru', 'folder-miyu'])
        self.build_mock = self.patch_drive_service(self.fake)
        self.patch_credentials()
        self.conn_h = connect_user(
            self.haruki, sub='g-haru', email='haru@example.com',
            folder_id='folder-haru', refresh='rt-haru', access='ya29.haru')
        self.conn_m = connect_user(
            self.miyu, sub='g-miyu', email='miyu@example.com',
            folder_id='folder-miyu', refresh='rt-miyu', access='ya29.miyu')
        self.png_bytes = make_png_bytes()
        self.client.force_authenticate(user=self.haruki)

    # -- helpers ------------------------------------------------------------ #

    def _png_upload(self, name='frame.png', data=None):
        return SimpleUploadedFile(
            name, self.png_bytes if data is None else data,
            content_type='image/png')

    def _post_upload(self, file_obj, **extra):
        data = {'file': file_obj}
        data.update(extra)
        return self.client.post(UPLOAD_URL, data, format='multipart')

    def _per_connection_fakes(self, haruki_fake, miyu_fake):
        return self.patch_build_for_connections(
            {'rt-haru': haruki_fake, 'rt-miyu': miyu_fake},
            default_fake=haruki_fake)

    # -- upload tests ------------------------------------------------------- #

    def test_upload_png_success_201(self):
        response = self._post_upload(
            self._png_upload(), description='Rain over Edo', tags='edo,rain')
        self.assertEqual(response.status_code, 201, response_payload(response))
        payload = response_payload(response)
        self.assertTrue(payload.get('google_file_id'))
        self.assertEqual(payload.get('filename'), 'frame.png')
        self.assertEqual(payload.get('mime_type'), 'image/png')
        self.assertEqual(payload.get('status'), 'available')
        self.assertNotIn('source_google_email', payload)
        self.assertNotIn('haru@example.com', str(payload))
        self.assertEqual(payload.get('uploader_username'), 'haruki')

        creates = file_create_calls(self.fake)
        self.assertEqual(len(creates), 1)
        self.assertEqual(creates[0]['body'].get('parents'), ['folder-haru'])
        self.assertTrue(Screenshot.objects.filter(
            google_file_id=payload['google_file_id'],
            connection=self.conn_h).exists())

    def test_upload_ownership_never_cross_account(self):
        haruki_fake = self.make_service(quota=dict(FULL_QUOTA),
                                        folder_ids=['folder-haru'])
        miyu_fake = self.make_service(folder_ids=['folder-miyu'])
        self._per_connection_fakes(haruki_fake, miyu_fake)

        response = self._post_upload(self._png_upload())
        self.assert_error_response(response, 507, 'STORAGE_QUOTA_EXCEEDED')
        self.assertEqual(file_create_calls(miyu_fake), [])
        self.assertEqual(file_create_calls(haruki_fake), [])
        self.assertFalse(Screenshot.objects.filter(connection=self.conn_h).exists())

    def test_upload_reverse_ownership(self):
        haruki_fake = self.make_service(folder_ids=['folder-haru'])
        miyu_fake = self.make_service(quota=dict(FULL_QUOTA),
                                      folder_ids=['folder-miyu'])
        self._per_connection_fakes(haruki_fake, miyu_fake)

        self.client.force_authenticate(user=self.miyu)
        response = self._post_upload(self._png_upload())
        self.assert_error_response(response, 507, 'STORAGE_QUOTA_EXCEEDED')
        self.assertEqual(file_create_calls(haruki_fake), [])
        self.assertFalse(Screenshot.objects.filter(connection=self.conn_m).exists())

        # Haruki (plentiful quota) can still upload into his own folder.
        self.client.force_authenticate(user=self.haruki)
        response = self._post_upload(self._png_upload())
        self.assertEqual(response.status_code, 201, response_payload(response))
        creates = file_create_calls(haruki_fake)
        self.assertEqual(len(creates), 1)
        self.assertEqual(creates[0]['body'].get('parents'), ['folder-haru'])

    def test_upload_rejects_non_image_mime(self):
        bad = SimpleUploadedFile('notes.txt', b'hello', content_type='text/plain')
        response = self._post_upload(bad)
        self.assert_error_response(response, 415, 'UNSUPPORTED_FILE_TYPE')
        self.assertEqual(file_create_calls(self.fake), [])

    def test_upload_rejects_corrupt_image_bytes(self):
        fake_png = SimpleUploadedFile(
            'frame.png', b'not an image', content_type='image/png')
        response = self._post_upload(fake_png)
        self.assert_error_response(response, 400, 'INVALID_FILE')
        self.assertEqual(file_create_calls(self.fake), [])

    def test_upload_too_large(self):
        big = SimpleUploadedFile(
            'big.png', b'x' * (2 * 1024 * 1024), content_type='image/png')
        with override_settings(GOOGLE_DRIVE_MAX_UPLOAD_MB=1):
            response = self._post_upload(big)
        self.assert_error_response(response, 413, 'FILE_TOO_LARGE')
        self.assertEqual(file_create_calls(self.fake), [])

    def test_upload_requires_connection(self):
        sora = make_user('sora')
        GalleryMember.ensure_member(sora)
        self.client.force_authenticate(user=sora)
        response = self._post_upload(self._png_upload())
        self.assert_error_response(response, 400, 'GOOGLE_NOT_CONNECTED')

    def test_upload_requires_membership(self):
        GalleryMember.objects.filter(user=self.haruki).delete()
        response = self._post_upload(self._png_upload())
        self.assert_error_response(response, 403, 'PERMISSION_DENIED')
        self.assertFalse(Screenshot.objects.filter(connection=self.conn_h).exists())

    # -- storage tests ------------------------------------------------------ #

    def test_storage_endpoint_returns_own_quota_only(self):
        haruki_fake = self.make_service(
            quota={'limit': '10995116277760', 'usage': '12345',
                   'usageInDrive': '10000'},
            folder_ids=['folder-haru'])
        miyu_fake = self.make_service(
            quota={'limit': '2000', 'usage': '500', 'usageInDrive': '400'},
            folder_ids=['folder-miyu'])
        self._per_connection_fakes(haruki_fake, miyu_fake)

        response = self.client.get(STORAGE_URL)
        self.assertEqual(response.status_code, 200, response_payload(response))
        payload = response_payload(response)
        self.assertEqual(payload.get('connection_id'), self.conn_h.id)
        self.assertEqual(payload.get('google_account_id'), 'g-haru')
        self.assertNotIn('google_email', payload)
        self.assertNotIn('haru@example.com', str(payload))
        self.assertEqual(payload.get('limit'), 10995116277760)
        self.assertEqual(payload.get('usage'), 12345)
        self.assertEqual(payload.get('usageInDrive'), 10000)
        self.assertEqual(payload.get('remaining_bytes'), 10995116277760 - 12345)
        self.assertFalse(payload.get('is_unlimited'))

        self.client.force_authenticate(user=self.miyu)
        response = self.client.get(STORAGE_URL)
        self.assertEqual(response.status_code, 200, response_payload(response))
        payload = response_payload(response)
        self.assertEqual(payload.get('connection_id'), self.conn_m.id)
        self.assertEqual(payload.get('google_account_id'), 'g-miyu')
        self.assertNotIn('google_email', payload)
        self.assertEqual(payload.get('limit'), 2000)
        self.assertEqual(payload.get('remaining_bytes'), 1500)

    def test_storage_no_connection_400(self):
        sora = make_user('sora')
        self.client.force_authenticate(user=sora)
        response = self.client.get(STORAGE_URL)
        self.assert_error_response(response, 400, 'GOOGLE_NOT_CONNECTED')

    def test_oauth_reauth_error_shape(self):
        self.conn_h.token_expiry = timezone.now() - timedelta(hours=1)
        self.conn_h.save(update_fields=['token_expiry'])
        FakeCreds.refresh_raises = True

        response = self._post_upload(self._png_upload())
        payload = self.assert_error_response(response, 401, 'GOOGLE_REAUTH_REQUIRED')
        self.assert_error_message(payload, REAUTH_REQUIRED_MESSAGE)

        body = response.content.decode(errors='ignore')
        self.assertNotIn('ya29.haru', body)
        self.assertNotIn('rt-haru', body)
        self.assertNotIn('ya29.refreshed', body)
        self.assertFalse(Screenshot.objects.filter(connection=self.conn_h).exists())
        self.assertTrue(
            GoogleDriveConnection.objects.get(pk=self.conn_h.pk).reauth_required)
