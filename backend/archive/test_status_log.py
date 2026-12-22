"""GET /api/status/ and /api/admin/activity/ — /status and /log pages."""

from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
from rest_framework import status

from gdrive.models import DriveSyncRecord, GoogleDriveConnection, UploadRecord

from .tests import ArchiveBase


class SystemStatusTests(ArchiveBase):
    def test_status_reports_ok_and_database(self):
        res = self.client.get('/api/status/')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        data = res.json()
        self.assertEqual(data['status'], 'ok')
        self.assertEqual(data['database'], 'ok')
        self.assertIn('checkedAt', data)


class AdminActivityTests(ArchiveBase):
    def setUp(self):
        super().setUp()
        # The activity ledger is a staff-only admin surface.
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.owner)

    def activity(self, params=''):
        res = self.client.get(f'/api/admin/activity/{params}')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        return res.json(), res.content.decode()

    def test_activity_requires_staff(self):
        self.assertIn(
            self.anon_client.get('/api/admin/activity/').status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )
        self.client.force_authenticate(user=self.collab)
        self.assertEqual(
            self.client.get('/api/admin/activity/').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def make_connection(self, user, email):
        return GoogleDriveConnection.objects.create(
            user=user, google_account_id=email, google_email=email, is_connected=True)

    def test_activity_merges_uploads_syncs_and_admin_newest_first(self):
        now = timezone.now()
        connection = self.make_connection(self.owner, 'haruki@example.com')
        UploadRecord.objects.create(
            user=self.owner, connection=connection,
            original_filename='rain.png', file_size=2048, mime_type='image/png',
            status=UploadRecord.COMPLETED, started_at=now,
        )
        DriveSyncRecord.objects.create(
            connection=connection, sync_type=DriveSyncRecord.FULL,
            status=DriveSyncRecord.COMPLETED, files_processed=7,
            started_at=now, last_page_token='SECRET-PAGE-TOKEN',
        )
        LogEntry.objects.create(
            user=self.owner,
            content_type=ContentType.objects.get_for_model(self.owner.__class__),
            object_id=str(self.owner.pk),
            object_repr='haruki',
            action_flag=ADDITION,
            action_time=now,
        )

        data, body = self.activity()
        kinds = [e['kind'] for e in data['entries']]
        self.assertEqual(set(kinds), {'upload', 'sync', 'admin'})
        self.assertEqual(data['total'], 3)
        times = [e['createdAt'] for e in data['entries']]
        self.assertEqual(times, sorted(times, reverse=True))
        upload = next(e for e in data['entries'] if e['kind'] == 'upload')
        self.assertEqual(upload['title'], 'rain.png')
        self.assertEqual(upload['status'], 'completed')
        self.assertEqual(upload['actor'], 'haruki')
        # Sync rows identify the member by name, never by Google email.
        self.assertNotIn('haruki@example.com', body)
        sync = next(e for e in data['entries'] if e['kind'] == 'sync')
        self.assertIn('Haruki', sync['detail'])
        self.assertNotIn('SECRET-PAGE-TOKEN', body)
        self.assertNotIn('last_page_token', body)

    def test_activity_kind_filter_and_pagination(self):
        now = timezone.now()
        connection = self.make_connection(self.owner, 'haruki@example.com')
        for index in range(3):
            UploadRecord.objects.create(
                user=self.owner, connection=connection,
                original_filename=f'f{index}.png', status=UploadRecord.FAILED,
                error_code='X', error_message='boom', started_at=now,
            )

        data, _ = self.activity('?kind=upload&limit=2&offset=0')
        self.assertEqual(len(data['entries']), 2)
        self.assertEqual(data['total'], 3)
        self.assertTrue(all(e['kind'] == 'upload' for e in data['entries']))
        self.assertEqual(data['entries'][0]['detail'], 'boom')

        page2, _ = self.activity('?kind=upload&limit=2&offset=2')
        self.assertEqual(len(page2['entries']), 1)

        syncs, _ = self.activity('?kind=sync')
        self.assertEqual(syncs['entries'], [])
        self.assertEqual(syncs['total'], 0)

    def test_activity_invalid_params_fall_back_to_defaults(self):
        data, _ = self.activity('?kind=bogus&limit=9999&offset=-5')
        self.assertEqual(data['kind'], 'all')
        self.assertEqual(data['limit'], 200)
        self.assertEqual(data['offset'], 0)

    def test_activity_huge_offset_returns_empty_without_unbounded_slice(self):
        connection = self.make_connection(self.owner, 'haruki@example.com')
        UploadRecord.objects.create(
            user=self.owner, connection=connection,
            original_filename='rain.png', status=UploadRecord.COMPLETED,
        )
        with self.assertNumQueries(3):  # three source counts, no row fetches
            data, _ = self.activity('?offset=1000000000')
        self.assertEqual(data['entries'], [])
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['offset'], 1000000000)
