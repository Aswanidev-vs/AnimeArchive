"""Backfill local thumbnails for Drive-backed frames created before thumbnails were cached."""

from io import BytesIO

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Exists, OuterRef

from archive.ingest import build_grid_thumbnail, build_thumbnail, local_account
from archive.models import Image
from gdrive import services as drive_services
from gdrive.models import Screenshot as DriveScreenshot
from storage.models import ImageLocation, StorageAccount


class Command(BaseCommand):
    help = 'Generate local thumbnails for Drive-backed images that do not have one.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--limit', type=int, default=0,
            help='Only process the first N images (0 means all).',
        )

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

    def handle(self, *args, **options):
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
        limit = options.get('limit') or 0
        considered = updated = skipped = failed = 0

        for image in queryset.iterator():
            if not self._needs_backfill(image):
                continue
            if limit > 0 and considered >= limit:
                break
            considered += 1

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
                self.stderr.write(f'Image {image.pk}: no Drive screenshot record; skipped.')
                continue

            # A legacy row can have the local thumbnail file on disk without its
            # ImageLocation row; repair the bookkeeping without re-downloading.
            if image.thumbnail and image.thumbnail.storage.exists(image.thumbnail.name):
                try:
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
                    # Backfill the grid variant alongside the main thumbnail
                    # when it is missing, so gallery cards get the smaller
                    # file without re-downloading from Drive.
                    if not image.thumbnail_grid or not image.thumbnail_grid.storage.exists(image.thumbnail_grid.name):
                        payload = b''.join(drive_services.download_screenshot(drive_shot))
                        drive_services.store_cached_drive_bytes(drive_shot.google_file_id, payload)
                        grid_thumb = build_grid_thumbnail(BytesIO(payload))
                        image.thumbnail_grid.save(f'{image.pk}_g.jpg', grid_thumb, save=False)
                        image.save(update_fields=['thumbnail_grid'])
                    updated += 1
                except Exception as exc:
                    failed += 1
                    self.stderr.write(f'Image {image.pk}: {exc}')
                continue

            saved_name = None
            try:
                payload = b''.join(drive_services.download_screenshot(drive_shot))
                # Seed the preview cache while the bytes are already in memory;
                # caching is best-effort and must not affect backfill outcomes.
                drive_services.store_cached_drive_bytes(drive_shot.google_file_id, payload)
                thumbnail = build_thumbnail(BytesIO(payload))
                grid_thumbnail = build_grid_thumbnail(BytesIO(payload))
                with transaction.atomic():
                    image.thumbnail.save(f'{image.pk}.jpg', thumbnail, save=False)
                    image.thumbnail_grid.save(f'{image.pk}_g.jpg', grid_thumbnail, save=False)
                    saved_name = image.thumbnail.name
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
                    # Regeneration assigns a new object key; drop the stale row
                    # pointing at the deleted file so usage stays accurate.
                    ImageLocation.objects.filter(
                        image=image,
                        storage_account__provider=StorageAccount.LOCAL,
                        location_type=ImageLocation.THUMBNAIL,
                    ).exclude(object_key=image.thumbnail.name).delete()
                updated += 1
            except Exception as exc:  # external Drive/auth failures must not stop the batch
                if saved_name:
                    try:
                        image.thumbnail.storage.delete(saved_name)
                    except Exception:
                        pass
                failed += 1
                self.stderr.write(f'Image {image.pk}: {exc}')

        self.stdout.write(
            self.style.SUCCESS(
                f'Backfilled {updated} thumbnail(s); skipped {skipped}; failed {failed}.'
            )
        )
