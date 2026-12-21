"""Read-only Admin overview for the in-app `/admin` page.

Django admin stays the write back-office (see docs/DECISIONS.md, 2026-12-20);
this endpoint only summarises what the archive already knows. It follows the
API's open-by-default posture, so it must never expose secrets: no Drive
tokens, OAuth verifiers, sync page tokens or signing keys.
"""

from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.db import connection as _db_connection
from django.db.models import Count
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from archive.models import Anime, Collection, Episode, Image, Profile
from archive.serializers import ImageSerializer
from archive.views import _authenticated_user, image_queryset, storage_summary
from gdrive import services as gdrive_services
from gdrive.models import DriveSyncRecord, UploadRecord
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


class SystemStatusView(APIView):
    """`GET /api/status/` — liveness + database reachability for /status.

    Deliberately minimal: it proves the API process and its database are
    answering without exposing hosts, keys, or configuration.
    """

    def get(self, request):
        try:
            with _db_connection.cursor() as cursor:
                cursor.execute('SELECT 1')
                cursor.fetchone()
            database = 'ok'
        except Exception:
            database = 'error'
        return Response({
            'status': 'ok' if database == 'ok' else 'degraded',
            'database': database,
            'checkedAt': timezone.now(),
        })


def _upload_entry(record):
    detail = (record.error_message or '')[:160]
    if not detail:
        detail = f'{record.mime_type or "image"} · {record.file_size or 0} bytes'
    return {
        'id': f'upload-{record.pk}',
        'kind': 'upload',
        'title': record.original_filename or 'Untitled upload',
        'detail': detail,
        'status': record.status,
        'actor': record.user.username if record.user else '',
        'createdAt': record.started_at,
    }


def _sync_entry(record):
    connection = record.connection
    who = ''
    if connection is not None:
        who = connection.google_email or connection.user.username
    detail = (
        f'{who} · {record.files_processed} files processed'
        f' · {record.error_count} errors'
    )
    if record.status == DriveSyncRecord.FAILED and record.error_details:
        detail += f' · {record.error_details}'[:200]
    return {
        'id': f'sync-{record.pk}',
        'kind': 'sync',
        'title': f'Drive sync ({record.sync_type})',
        'detail': detail,
        'status': record.status,
        'actor': connection.user.username if connection is not None else '',
        'createdAt': record.started_at,
    }


_ADMIN_ACTION_STATUS = {
    ADDITION: 'created',
    CHANGE: 'changed',
    DELETION: 'deleted',
}


def _admin_entry(entry):
    content_type = entry.content_type
    model = f'{content_type.app_label}.{content_type.model}' if content_type else ''
    status = _ADMIN_ACTION_STATUS.get(entry.action_flag, 'changed')
    return {
        'id': f'admin-{entry.pk}',
        'kind': 'admin',
        'title': (entry.object_repr or 'Admin action')[:120],
        'detail': f'{status} · {model}',
        'status': status,
        'actor': entry.user.username if entry.user else '',
        'createdAt': entry.action_time,
    }


ACTIVITY_KINDS = ('all', 'upload', 'sync', 'admin')
ACTIVITY_MAX_LIMIT = 200
ACTIVITY_DETAIL_MAX_LENGTH = 160


class AdminActivityView(APIView):
    """`GET /api/admin/activity/` — merged, newest-first activity ledger.

    Combines Drive upload attempts, Drive sync runs, and Django admin
    actions for the in-app `/log` page. Read-only like the overview: sync
    page tokens and admin change payloads are never included.
    """

    def get(self, request):
        kind = (request.query_params.get('kind') or 'all').strip().lower()
        if kind not in ACTIVITY_KINDS:
            kind = 'all'
        try:
            limit = int(request.query_params.get('limit') or 100)
        except (TypeError, ValueError):
            limit = 100
        try:
            offset = int(request.query_params.get('offset') or 0)
        except (TypeError, ValueError):
            offset = 0
        limit = max(1, min(limit, ACTIVITY_MAX_LIMIT))
        offset = max(0, offset)

        sources = []
        total = 0
        if kind in ('all', 'upload'):
            qs = UploadRecord.objects.select_related('user').order_by('-started_at', '-pk')
            count = qs.count()
            total += count
            sources.append((qs, count, _upload_entry))
        if kind in ('all', 'sync'):
            qs = (
                DriveSyncRecord.objects.select_related('connection__user')
                .order_by('-started_at', '-pk')
            )
            count = qs.count()
            total += count
            sources.append((qs, count, _sync_entry))
        if kind in ('all', 'admin'):
            qs = (
                LogEntry.objects.select_related('user', 'content_type')
                .order_by('-action_time', '-pk')
            )
            count = qs.count()
            total += count
            sources.append((qs, count, _admin_entry))

        if offset >= total:
            entries = []
        else:
            # Each source only needs its top `offset + limit` rows, and no
            # more than it actually has. Huge offsets already returned above,
            # so client input can never trigger an unbounded slice.
            fetch = offset + limit
            entries = []
            for qs, count, mapper in sources:
                entries.extend(mapper(row) for row in qs[:min(fetch, count)])
            entries.sort(key=lambda e: e['createdAt'], reverse=True)
            entries = entries[offset:offset + limit]
        return Response({
            'entries': entries,
            'kind': kind,
            'limit': limit,
            'offset': offset,
            'total': total,
        })
