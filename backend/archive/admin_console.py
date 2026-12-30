"""Authenticated admin actions for the in-app `/admin` console.

Read-only summaries live in `archive.overview` and stay open like the rest of
the archive API; these mutations (member roles/staff flags, backup re-queue,
Drive sync trigger) require a signed-in staff member.
"""

from django.contrib.auth.models import User
import logging

logger = logging.getLogger(__name__)
import json
from io import StringIO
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

from django.http import StreamingHttpResponse

class AdminBackfillThumbnailsView(APIView):
    """`POST /api/admin/thumbnails/backfill/` — generate missing local thumbnails.

    Streams newline-delimited JSON progress so the UI can show a bar instead
    of a spinner: ``{"done": N, "total": M, "message": "..."}`` per file, then
    a final ``{"status": "done", "updated": U, "skipped": S, "failed": F}``.
    """
    permission_classes = STAFF_PERMISSIONS

    def post(self, request):
        def stream():
            from archive.ingest import build_grid_thumbnail, build_thumbnail, local_account
            from archive.models import Image
            from storage.models import ImageLocation
            from django.db import transaction
            from django.db.models import Exists, OuterRef
            from gdrive import services as drive_services
            from gdrive.models import Screenshot as DriveScreenshot
            from io import BytesIO
            from storage.models import StorageAccount

            local_thumbnail_locations = ImageLocation.objects.filter(
                image=OuterRef('pk'),
                location_type=ImageLocation.THUMBNAIL,
                storage_account__provider=StorageAccount.LOCAL,
                object_key=OuterRef('thumbnail'),
            )
            queryset = (
                Image.objects.filter(
                    locations__location_type=ImageLocation.ORIGINAL,
                    locations__storage_account__provider=StorageAccount.GDRIVE,
                )
                .annotate(has_local_thumbnail=Exists(local_thumbnail_locations))
                .distinct()
                .order_by('pk')
            )
            images = [img for img in queryset if self._needs_backfill(img)]
            total = len(images)
            updated = skipped = failed = 0
            yield json.dumps({'done': 0, 'total': total, 'message': f'Starting backfill of {total} thumbnail(s)…'}) + '\n'

            for index, image in enumerate(images, start=1):
                message = f'Image {image.pk}'
                try:
                    location = (
                        image.locations.filter(
                            location_type=ImageLocation.ORIGINAL,
                            storage_account__provider=StorageAccount.GDRIVE,
                        )
                        .order_by('-created_at')
                        .first()
                    )
                    drive_shot = (
                        DriveScreenshot.objects.filter(google_file_id=location.object_key)
                        .select_related('connection')
                        .first()
                        if location is not None
                        else None
                    )
                    if drive_shot is None:
                        skipped += 1
                        message = f'Image {image.pk}: no Drive screenshot record; skipped.'
                    elif image.thumbnail and image.thumbnail.storage.exists(image.thumbnail.name):
                        # Healthy main thumbnail: repair bookkeeping and add the
                        # grid variant without re-downloading when possible.
                        with transaction.atomic():
                            ImageLocation.objects.get_or_create(
                                image=image,
                                storage_account=local_account(),
                                object_key=image.thumbnail.name,
                                defaults={
                                    'location_type': ImageLocation.THUMBNAIL,
                                    'verification_status': ImageLocation.VERIFIED,
                                    'size_bytes': image.thumbnail.size,
                                },
                            )
                        if not image.thumbnail_grid or not image.thumbnail_grid.storage.exists(image.thumbnail_grid.name):
                            payload = b''.join(drive_services.download_screenshot(drive_shot))
                            drive_services.store_cached_drive_bytes(drive_shot.google_file_id, payload)
                            grid_thumb = build_grid_thumbnail(BytesIO(payload))
                            image.thumbnail_grid.save(f'{image.pk}_g.jpg', grid_thumb, save=False)
                            image.save(update_fields=['thumbnail_grid'])
                        updated += 1
                        message = f'Image {image.pk}: grid variant added.'
                    else:
                        payload = b''.join(drive_services.download_screenshot(drive_shot))
                        drive_services.store_cached_drive_bytes(drive_shot.google_file_id, payload)
                        thumbnail = build_thumbnail(BytesIO(payload))
                        grid_thumbnail = build_grid_thumbnail(BytesIO(payload))
                        with transaction.atomic():
                            image.thumbnail.save(f'{image.pk}.jpg', thumbnail, save=False)
                            image.thumbnail_grid.save(f'{image.pk}_g.jpg', grid_thumbnail, save=False)
                            image.save(update_fields=['thumbnail', 'thumbnail_grid'])
                            ImageLocation.objects.get_or_create(
                                image=image,
                                storage_account=local_account(),
                                object_key=image.thumbnail.name,
                                defaults={
                                    'location_type': ImageLocation.THUMBNAIL,
                                    'verification_status': ImageLocation.VERIFIED,
                                    'size_bytes': image.thumbnail.size,
                                },
                            )
                            ImageLocation.objects.filter(
                                image=image,
                                storage_account__provider=StorageAccount.LOCAL,
                                location_type=ImageLocation.THUMBNAIL,
                            ).exclude(object_key=image.thumbnail.name).delete()
                        updated += 1
                        message = f'Image {image.pk}: thumbnail generated.'
                except Exception as exc:  # noqa: BLE001
                    failed += 1
                    logger.exception('Thumbnail backfill failed for image %s.', image.pk)
                    message = f'Image {image.pk}: failed.'
                yield json.dumps({'done': index, 'total': total, 'message': message,
                                 'updated': updated, 'skipped': skipped, 'failed': failed}) + '\n'

            yield json.dumps({'status': 'done', 'done': total, 'total': total,
                             'updated': updated, 'skipped': skipped, 'failed': failed,
                             'message': f'Backfilled {updated} thumbnail(s); skipped {skipped}; failed {failed}.'}) + '\n'

        @staticmethod
        def _needs_backfill(image):
            if not image.thumbnail:
                return True
            if not image.has_local_thumbnail:
                return True
            if not image.thumbnail.storage.exists(image.thumbnail.name):
                return True
            if not image.thumbnail_grid or not image.thumbnail_grid.storage.exists(image.thumbnail_grid.name):
                return True
            return False

        return StreamingHttpResponse(stream(), content_type='application/x-ndjson', status=200)




def _needs_backfill(image):
    if not image.thumbnail:
        return True
    try:
        if not image.thumbnail.storage.exists(image.thumbnail.name):
            return True
    except Exception:  # noqa: BLE001
        return True
    if not image.thumbnail_grid or not image.thumbnail_grid.storage.exists(image.thumbnail_grid.name):
        return True
    return False


class AdminBackfillThumbnailsView(APIView):
    """POST /api/admin/thumbnails/backfill/ -- stream missing-thumbnail backfill."""

    permission_classes = STAFF_PERMISSIONS

    def post(self, request):
        from django.http import StreamingHttpResponse

        NL = chr(10)

        def stream():
            from archive.ingest import build_grid_thumbnail, build_thumbnail, local_account
            from archive.models import Image, ImageLocation
            from django.db import transaction
            from django.db.models import Exists, OuterRef
            from gdrive import services as drive_services
            from gdrive.models import Screenshot as DriveScreenshot
            from io import BytesIO
            from storage.models import StorageAccount

            local_thumbnail_locations = ImageLocation.objects.filter(
                image=OuterRef('pk'),
                location_type=ImageLocation.THUMBNAIL,
                storage_account__provider=StorageAccount.LOCAL,
                object_key=OuterRef('thumbnail'),
            )
            queryset = (
                Image.objects.filter(
                    locations__location_type=ImageLocation.ORIGINAL,
                    locations__storage_account__provider=StorageAccount.GDRIVE,
                )
                .annotate(has_local_thumbnail=Exists(local_thumbnail_locations))
                .distinct()
                .order_by('pk')
            )
            images = [img for img in queryset if _needs_backfill(img)]
            total = len(images)
            updated = skipped = failed = 0
            yield json.dumps({'done': 0, 'total': total,
                             'message': 'Starting backfill of %d thumbnail(s)...' % total}) + NL

            for index, image in enumerate(images, start=1):
                message = 'Image %s' % image.pk
                try:
                    location = (
                        image.locations.filter(
                            location_type=ImageLocation.ORIGINAL,
                            storage_account__provider=StorageAccount.GDRIVE,
                        )
                        .order_by('-created_at')
                        .first()
                    )
                    drive_shot = (
                        DriveScreenshot.objects.filter(google_file_id=location.object_key)
                        .select_related('connection')
                        .first()
                        if location is not None
                        else None
                    )
                    if drive_shot is None:
                        skipped += 1
                        message = 'Image %s: no Drive screenshot record; skipped.' % image.pk
                    elif image.thumbnail and image.thumbnail.storage.exists(image.thumbnail.name):
                        with transaction.atomic():
                            ImageLocation.objects.get_or_create(
                                image=image,
                                storage_account=local_account(),
                                object_key=image.thumbnail.name,
                                defaults={
                                    'location_type': ImageLocation.THUMBNAIL,
                                    'verification_status': ImageLocation.VERIFIED,
                                    'size_bytes': image.thumbnail.size,
                                },
                            )
                        if not image.thumbnail_grid or not image.thumbnail_grid.storage.exists(image.thumbnail_grid.name):
                            payload = b''.join(drive_services.download_screenshot(drive_shot))
                            drive_services.store_cached_drive_bytes(drive_shot.google_file_id, payload)
                            grid_thumb = build_grid_thumbnail(BytesIO(payload))
                            image.thumbnail_grid.save('%s_g.jpg' % image.pk, grid_thumb, save=False)
                            image.save(update_fields=['thumbnail_grid'])
                        updated += 1
                        message = 'Image %s: grid variant added.' % image.pk
                    else:
                        payload = b''.join(drive_services.download_screenshot(drive_shot))
                        drive_services.store_cached_drive_bytes(drive_shot.google_file_id, payload)
                        thumbnail = build_thumbnail(BytesIO(payload))
                        grid_thumbnail = build_grid_thumbnail(BytesIO(payload))
                        with transaction.atomic():
                            image.thumbnail.save('%s.jpg' % image.pk, thumbnail, save=False)
                            image.thumbnail_grid.save('%s_g.jpg' % image.pk, grid_thumbnail, save=False)
                            image.save(update_fields=['thumbnail', 'thumbnail_grid'])
                            ImageLocation.objects.get_or_create(
                                image=image,
                                storage_account=local_account(),
                                object_key=image.thumbnail.name,
                                defaults={
                                    'location_type': ImageLocation.THUMBNAIL,
                                    'verification_status': ImageLocation.VERIFIED,
                                    'size_bytes': image.thumbnail.size,
                                },
                            )
                            ImageLocation.objects.filter(
                                image=image,
                                storage_account__provider=StorageAccount.LOCAL,
                                location_type=ImageLocation.THUMBNAIL,
                            ).exclude(object_key=image.thumbnail.name).delete()
                        updated += 1
                        message = 'Image %s: thumbnail generated.' % image.pk
                except Exception:  # noqa: BLE001
                    failed += 1
                    logger.exception('Thumbnail backfill failed for image %s.', image.pk)
                    message = 'Image %s: failed.' % image.pk
                yield json.dumps({'done': index, 'total': total, 'message': message,
                                 'updated': updated, 'skipped': skipped, 'failed': failed}) + NL

            yield json.dumps({'status': 'done', 'done': total, 'total': total,
                             'updated': updated, 'skipped': skipped, 'failed': failed,
                             'message': 'Backfilled %d thumbnail(s); skipped %d; failed %d.' % (updated, skipped, failed)}) + NL

        return StreamingHttpResponse(stream(), content_type='application/x-ndjson', status=200)
