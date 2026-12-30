"""Authenticated admin actions for the in-app `/admin` console.

Read-only summaries live in `archive.overview` and stay open like the rest of
the archive API; these mutations (member roles/staff flags, backup re-queue,
Drive sync trigger) require a signed-in staff member.
"""

from django.contrib.auth.models import User
import logging

logger = logging.getLogger(__name__)
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from archive.models import Profile
from archive.overview import member_row, sync_row
from archive.permissions import STAFF_PERMISSIONS
from gdrive import services as gdrive_services
from gdrive.exceptions import GoogleNotConnected, GoogleReauthRequired
from storage.models import BackupJob

NAME_MAX_LENGTH = User._meta.get_field('first_name').max_length


def _data_dict(request):
    data = getattr(request, 'data', None)
    return data if hasattr(data, 'get') else {}


class AdminMemberListView(APIView):
    """`GET /api/admin/members/` — every member profile with Drive state."""

    permission_classes = STAFF_PERMISSIONS

    def get(self, request):
        profiles = Profile.objects.select_related('user').order_by('pk')
        return Response({'members': [member_row(profile) for profile in profiles]})


class AdminMemberDetailView(APIView):
    """`PATCH /api/admin/members/<public_id>/` — role, name and staff access."""

    permission_classes = STAFF_PERMISSIONS

    def patch(self, request, public_id):
        profile = Profile.objects.select_related('user').filter(public_id=public_id).first()
        if profile is None:
            return Response({'detail': 'Member not found.'}, status=status.HTTP_404_NOT_FOUND)
        data = _data_dict(request)
        user = profile.user

        role = data.get('role', profile.role)
        if role not in {Profile.OWNER, Profile.COLLABORATOR}:
            return Response(
                {'role': 'Use "owner" or "collaborator".'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if profile.role == Profile.OWNER and role != Profile.OWNER:
            other_owners = Profile.objects.filter(role=Profile.OWNER).exclude(pk=profile.pk)
            if not other_owners.exists():
                return Response(
                    {'role': 'At least one owner must remain.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        is_staff = data.get('isStaff', user.is_staff)
        if not isinstance(is_staff, bool):
            return Response(
                {'isStaff': 'Provide true or false.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if user.is_staff and not is_staff:
            if user.pk == request.user.pk:
                return Response(
                    {'isStaff': 'You cannot remove your own staff access.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            other_staff = User.objects.filter(is_staff=True).exclude(pk=user.pk)
            if not other_staff.exists():
                return Response(
                    {'isStaff': 'At least one staff member must remain.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        new_name = None
        if 'name' in data:
            raw_name = data.get('name')
            name = raw_name.strip() if isinstance(raw_name, str) else ''
            if not name:
                return Response(
                    {'name': 'Enter a display name.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if len(name) > NAME_MAX_LENGTH:
                return Response(
                    {'name': f'Keep the name under {NAME_MAX_LENGTH} characters.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            new_name = name

        profile.role = role
        profile.save(update_fields=['role'])
        user.is_staff = is_staff
        update_fields = ['is_staff']
        if new_name is not None:
            user.first_name = new_name
            user.last_name = ''
            update_fields.extend(['first_name', 'last_name'])
        user.save(update_fields=update_fields)
        return Response(member_row(profile))


class AdminBackupRequeueView(APIView):
    """`POST /api/admin/backups/requeue/` — re-queue failed backup jobs.

    Mirrors the Django admin action: failed jobs move back to queued with
    their last error cleared. An optional ``ids`` list limits the selection.
    """

    permission_classes = STAFF_PERMISSIONS

    def post(self, request):
        data = _data_dict(request)
        failed = BackupJob.objects.filter(status=BackupJob.FAILED)
        raw_ids = data.get('ids')
        if raw_ids is not None:
            if not isinstance(raw_ids, list) or not raw_ids:
                return Response(
                    {'ids': 'Provide a non-empty list of backup job ids.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            wanted = {
                int(str(item))
                for item in raw_ids
                if isinstance(item, (int, str)) and str(item).isdigit()
            }
            failed = failed.filter(pk__in=wanted)
        updated = failed.update(
            status=BackupJob.QUEUED, last_error='', completed_at=None
        )
        return Response({'requeued': updated})


class AdminDriveSyncView(APIView):
    """`POST /api/admin/drive/sync/` — run a sync for the signed-in member."""

    permission_classes = STAFF_PERMISSIONS

    def post(self, request):
        data = _data_dict(request)
        sync_type = data.get('syncType', 'full')
        if sync_type not in {'full', 'incremental'}:
            return Response(
                {'syncType': 'Use "full" or "incremental".'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        connection = gdrive_services.get_user_connection(request.user)
        if connection is None:
            raise GoogleNotConnected()
        if connection.reauth_required or not connection.is_connected:
            raise GoogleReauthRequired()
        record = gdrive_services.sync_connection(connection, sync_type=sync_type)
        return Response(sync_row(record), status=status.HTTP_201_CREATED)


from django.core.management import call_command
from io import StringIO


class AdminBackfillThumbnailsView(APIView):
    """`POST /api/admin/thumbnails/backfill/` — generate missing local thumbnails."""
    permission_classes = STAFF_PERMISSIONS

    def post(self, request):
        out = StringIO()
        err = StringIO()
        try:
            call_command('backfill_drive_thumbnails', stdout=out, stderr=err)
        except Exception:  # noqa: BLE001
            logger.exception('Thumbnail backfill failed.')
            return Response(
                {'error': 'Thumbnail backfill failed.', 'stderr': err.getvalue()},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response({'stdout': out.getvalue(), 'stderr': err.getvalue()},
                        status=status.HTTP_200_OK)
