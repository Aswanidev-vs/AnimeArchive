"""Move legacy local audio custom covers into each uploader's Drive.

Before custom covers were mirrored to Drive they were stored only on the
instance's local disk. This command uploads each still-local cover to the
uploader's ``ScreenshotLibrary/Audio Covers`` folder, records the Drive file
id and removes the old local original while keeping its derived thumbnail.
Run it after deploying the Drive-backed audio cover change::

    python manage.py backfill_audio_covers
"""

import io

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from PIL import Image as PILImage

from archive.ingest import (
    AUDIO_COVER_SERIES_NAME,
    _cleanup_drive_cover_file,
    _drive_connection_for,
)
from archive.models import Image
from gdrive import services as drive_services
from gdrive.exceptions import GoogleReauthRequired


class Command(BaseCommand):
    help = 'Upload local audio custom covers to ScreenshotLibrary/Audio Covers.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Report what would be moved without uploading anything.',
        )
        parser.add_argument(
            '--limit', type=int, default=0,
            help='Only process the first N covers (0 means all).',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        queryset = (
            Image.objects.filter(
                mime_type__startswith='audio/',
                custom_cover_drive_file_id='',
            )
            .exclude(custom_cover='')
            .select_related('uploaded_by')
            .order_by('pk')
        )
        limit = options.get('limit') or 0
        considered = moved = would_move = skipped = failed = 0

        for image in queryset.iterator():
            if limit > 0 and considered >= limit:
                break
            considered += 1
            label = f'Image {image.pk} ({image.title or "untitled"})'

            if image.uploaded_by_id is None:
                skipped += 1
                self.stderr.write(f'{label}: no uploader; skipped.')
                continue
            try:
                connection = _drive_connection_for(image.uploaded_by)
            except GoogleReauthRequired:
                skipped += 1
                self.stderr.write(
                    f'{label}: Drive needs reconnecting; skipped.'
                )
                continue
            if connection is None:
                skipped += 1
                self.stderr.write(
                    f'{label}: uploader has no connected Drive; skipped.'
                )
                continue

            old_name = image.custom_cover.name
            old_storage = image.custom_cover.storage
            try:
                if not old_storage.exists(old_name):
                    raise FileNotFoundError(old_name)
                with image.custom_cover.open('rb') as handle:
                    payload = handle.read()
                if not payload:
                    raise ValueError('empty cover file')
                with PILImage.open(io.BytesIO(payload)) as probe:
                    mime_type = (
                        PILImage.MIME.get(probe.format or '', '') or 'image/jpeg'
                    )
                    extension = {
                        'image/avif': '.avif',
                        'image/webp': '.webp',
                        'image/png': '.png',
                        'image/jpeg': '.jpg',
                        'image/gif': '.gif',
                    }.get(mime_type, '.img')
            except Exception as exc:  # noqa: BLE001 - report and continue batch
                failed += 1
                self.stderr.write(f'{label}: could not read local cover ({exc}); skipped.')
                continue

            if dry_run:
                would_move += 1
                self.stdout.write(
                    f'Would move {label} to {image.uploaded_by.username}\'s '
                    f'Drive ({AUDIO_COVER_SERIES_NAME}).'
                )
                continue

            filename = f'{image.pk}-cover{extension}'
            drive_file_id = ''
            try:
                drive_shot = drive_services.upload_screenshot(
                    connection,
                    image.uploaded_by,
                    ContentFile(payload, name=filename),
                    filename,
                    mime_type,
                    description=f'Audio cover: {image.title or image.pk}',
                    series_name=AUDIO_COVER_SERIES_NAME,
                )
                drive_file_id = drive_shot.google_file_id
                try:
                    drive_services.store_cached_drive_bytes(drive_file_id, payload)
                except Exception:  # noqa: BLE001 - cache seeding is best-effort
                    pass
                image.custom_cover = ''
                image.custom_cover_drive_file_id = drive_file_id
                image.save(update_fields=[
                    'custom_cover', 'custom_cover_drive_file_id', 'updated_at',
                ])
            except Exception as exc:  # noqa: BLE001 - continue batch
                if drive_file_id:
                    _cleanup_drive_cover_file(drive_file_id)
                failed += 1
                self.stderr.write(f'{label}: Drive upload failed ({exc}); skipped.')
                continue

            try:
                if old_storage.exists(old_name):
                    old_storage.delete(old_name)
            except Exception as exc:  # noqa: BLE001 - old local file is harmless
                self.stderr.write(f'{label}: uploaded, could not delete old local cover ({exc}).')
            moved += 1

        prefix = 'Dry run: would move' if dry_run else 'Moved'
        count = would_move if dry_run else moved
        self.stdout.write(self.style.SUCCESS(
            f'{prefix} {count} cover(s); skipped {skipped}; failed {failed}.'
        ))
