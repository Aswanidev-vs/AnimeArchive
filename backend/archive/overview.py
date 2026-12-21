"""Read-only Admin overview for the in-app `/admin` page.

Django admin stays the write back-office (see docs/DECISIONS.md, 2026-12-20);
this endpoint only summarises what the archive already knows. It follows the
API's open-by-default posture, so it must never expose secrets: no Drive
tokens, OAuth verifiers, sync page tokens or signing keys.
"""

from django.db.models import Count
from rest_framework.response import Response
from rest_framework.views import APIView

from archive.models import Anime, Collection, Episode, Image, Profile
from archive.serializers import ImageSerializer
from archive.views import _authenticated_user, image_queryset, storage_summary
from gdrive import services as gdrive_services
from gdrive.models import DriveSyncRecord
from storage.models import BackupJob

RECENT_UPLOAD_LIMIT = 6
BACKUP_ERROR_MAX_LENGTH = 240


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
        'googleEmail': connection.google_email if connection else '',
        'lastSyncedAt': connection.last_synced_at if connection else None,
    }


def _member_rows():
    rows = []
    for profile in Profile.objects.select_related('user').order_by('pk'):
        user = profile.user
        rows.append({
            'id': profile.public_id,
            'username': user.username,
            'name': profile.display_name,
            'role': profile.role,
            'isStaff': bool(user.is_staff),
            'drive': _drive_state(user),
        })
    return rows


def _latest_drive_sync():
    record = (
        DriveSyncRecord.objects.select_related('connection', 'connection__user')
        .order_by('-started_at', '-pk')
        .first()
    )
    if record is None:
        return None
    connection = record.connection
    return {
        'connection': connection.google_email or connection.user.username,
        'syncType': record.sync_type,
        'status': record.status,
        'startedAt': record.started_at,
        'completedAt': record.completed_at,
        'filesProcessed': record.files_processed,
        'errorCount': record.error_count,
    }


def _backup_summary():
    counts = {
        row['status']: row['count']
        for row in BackupJob.objects.values('status').annotate(count=Count('id'))
    }
    total = sum(counts.values())
    if not total:
        return None
    latest = (
        BackupJob.objects.select_related('image').order_by('-created_at', '-pk').first()
    )
    return {
        'total': total,
        'queued': counts.get(BackupJob.QUEUED, 0),
        'running': counts.get(BackupJob.RUNNING, 0),
        'verified': counts.get(BackupJob.VERIFIED, 0),
        'failed': counts.get(BackupJob.FAILED, 0),
        'latest': {
            'id': latest.pk,
            'imageId': str(latest.image_id),
            'imageTitle': latest.image.title,
            'status': latest.status,
            'attempts': latest.attempts,
            'lastError': (latest.last_error or '')[:BACKUP_ERROR_MAX_LENGTH],
            'createdAt': latest.created_at,
        },
    }


class AdminOverviewView(APIView):
    """`GET /api/admin/overview/` — read-only summary for the in-app admin page."""

    def get(self, request):
        recent = image_queryset()[:RECENT_UPLOAD_LIMIT]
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
            'members': _member_rows(),
            'recentUploads': ImageSerializer(
                recent, many=True, context={'request': request}
            ).data,
            'driveSync': _latest_drive_sync(),
            'backups': _backup_summary(),
        })
