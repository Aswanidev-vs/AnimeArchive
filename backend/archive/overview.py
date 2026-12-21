"""Admin overview for the in-app `/admin` page.

Django admin stays the write back-office for low-level model edits (see
docs/DECISIONS.md); this endpoint summarises what the archive already knows
and feeds the in-app admin console. It is staff-only, and it still never
exposes secrets or email addresses: no Drive tokens, OAuth verifiers, sync
page tokens, signing keys or Google account emails.
"""

from django.db.models import Count
from rest_framework.response import Response
from rest_framework.views import APIView

from archive.labels import account_label, member_label
from archive.models import Anime, Collection, Episode, Image, Profile
from archive.permissions import STAFF_PERMISSIONS
from archive.serializers import ImageSerializer
from archive.views import _authenticated_user, image_queryset, storage_summary
from gdrive import services as gdrive_services
from gdrive.models import DriveSyncRecord
from storage.models import BackupJob

RECENT_UPLOAD_LIMIT = 6
BACKUP_ERROR_MAX_LENGTH = 240
CONSOLE_ROW_LIMIT = 10


def _drive_state(user):
    connection = gdrive_services.get_user_connection(user)
    if connection is None:
        status = 'not_connected'
    elif connection.reauth_required:
        status = 'reauth_required'
    elif connection.is_connected:
        status = 'connected'
    else:
        status = 'disconnected'
    return {
        'status': status,
        'connected': bool(connection and connection.is_connected),
        'reauthRequired': bool(connection and connection.reauth_required),
        'lastSyncedAt': connection.last_synced_at if connection else None,
    }


def member_row(profile):
    user = profile.user
    return {
        'id': profile.public_id,
        'username': user.username,
        'name': profile.display_name,
        'role': profile.role,
        'isStaff': bool(user.is_staff),
        'drive': _drive_state(user),
    }


def member_rows():
    profiles = Profile.objects.select_related('user').order_by('pk')
    return [member_row(profile) for profile in profiles]


def sync_row(record):
    connection = record.connection
    return {
        # Display name, never the Google account email.
        'connection': member_label(connection.user),
        'syncType': record.sync_type,
        'status': record.status,
        'startedAt': record.started_at,
        'completedAt': record.completed_at,
        'filesProcessed': record.files_processed,
        'errorCount': record.error_count,
        'errorDetails': (record.error_details or '')[:BACKUP_ERROR_MAX_LENGTH],
    }


def recent_drive_syncs(limit=CONSOLE_ROW_LIMIT):
    records = (
        DriveSyncRecord.objects.select_related(
            'connection', 'connection__user', 'connection__user__profile'
        )
        .order_by('-started_at', '-pk')[:limit]
    )
    return [sync_row(record) for record in records]


def backup_job_row(job):
    return {
        'id': job.pk,
        'imageId': str(job.image_id),
        'imageTitle': job.image.title,
        'destination': account_label(job.destination_account),
        'status': job.status,
        'attempts': job.attempts,
        'lastError': (job.last_error or '')[:BACKUP_ERROR_MAX_LENGTH],
        'createdAt': job.created_at,
        'completedAt': job.completed_at,
    }


def _backup_summary():
    counts = {
        row['status']: row['count']
        for row in BackupJob.objects.values('status').annotate(count=Count('id'))
    }
    total = sum(counts.values())
    if not total:
        return None
    jobs = (
        BackupJob.objects.select_related(
            'image', 'destination_account', 'destination_account__owner',
            'destination_account__owner__profile',
        )
        .order_by('-created_at', '-pk')[:CONSOLE_ROW_LIMIT]
    )
    rows = [backup_job_row(job) for job in jobs]
    return {
        'total': total,
        'queued': counts.get(BackupJob.QUEUED, 0),
        'running': counts.get(BackupJob.RUNNING, 0),
        'verified': counts.get(BackupJob.VERIFIED, 0),
        'failed': counts.get(BackupJob.FAILED, 0),
        'latest': rows[0],
        'jobs': rows,
    }


class AdminOverviewView(APIView):
    """`GET /api/admin/overview/` — staff-only summary for the in-app admin page."""

    permission_classes = STAFF_PERMISSIONS

    def get(self, request):
        recent = image_queryset()[:RECENT_UPLOAD_LIMIT]
        syncs = recent_drive_syncs()
        return Response({
            'counts': {
                'cuts': Image.objects.count(),
                'series': Anime.objects.count(),
                'episodes': Episode.objects.count(),
                'collections': Collection.objects.visible_to(
                    _authenticated_user(request)
                ).count(),
                'favourites': Image.objects.filter(favourite=True).count(),
                'members': Profile.objects.count(),
            },
            'storage': storage_summary(),
            'members': member_rows(),
            'recentUploads': ImageSerializer(
                recent, many=True, context={'request': request}
            ).data,
            'driveSync': syncs[0] if syncs else None,
            'driveSyncs': syncs,
            'backups': _backup_summary(),
        })
