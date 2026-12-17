"""Backfill local thumbnails for Drive-backed frames created before thumbnails were cached."""

from io import BytesIO

from django.core.management.base import BaseCommand

from archive.ingest import build_thumbnail, local_account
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

    def handle(self, *args, **options):
        queryset = (
            Image.objects.filter(thumbnail='')
            .filter(
                locations__location_type=ImageLocation.ORIGINAL,
                locations__storage_account__provider=StorageAccount.GDRIVE,
            )
            .distinct()
            .order_by('pk')
        )
        limit = options.get('limit') or 0
        if limit > 0:
            queryset = queryset[:limit]

        updated = skipped = failed = 0
        for image in queryset.iterator():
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

            try:
                payload = b''.join(drive_services.download_screenshot(drive_shot))
                thumbnail = build_thumbnail(BytesIO(payload))
                image.thumbnail.save(f'{image.pk}.jpg', thumbnail, save=False)
                image.save(update_fields=['thumbnail'])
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
                updated += 1
            except Exception as exc:  # external Drive/auth failures must not stop the batch
                failed += 1
                self.stderr.write(f'Image {image.pk}: {exc}')

        self.stdout.write(
            self.style.SUCCESS(
                f'Backfilled {updated} thumbnail(s); skipped {skipped}; failed {failed}.'
            )
        )
