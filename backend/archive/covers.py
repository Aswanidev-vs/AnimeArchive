"""Collection cover upload, storage and cleanup helpers.

A collection's custom cover lives on the uploader's own Google Drive when they
have a connected Drive, and on the local archive disk otherwise. Uploads are
re-encoded to AVIF (or WebP) at a bounded edge so collection cards stay light.
"""

import io
import logging
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image as PILImage
from PIL import UnidentifiedImageError
from rest_framework import serializers

from archive.ingest import AVIF_QUALITY, WEBP_QUALITY, _drive_connection_for
from gdrive import services as drive_services
from gdrive.models import Screenshot as DriveScreenshot

logger = logging.getLogger(__name__)

COVER_MAX_EDGE = 1600
COVER_SERIES_NAME = 'Collection Covers'
COVER_FORMATS = (
    ('AVIF', 'image/avif', '.avif', {'quality': AVIF_QUALITY}),
    ('WEBP', 'image/webp', '.webp', {'quality': WEBP_QUALITY, 'method': 4}),
)


def convert_cover_upload(upload) -> tuple[bytes, str, str]:
    """Validate an uploaded cover and convert it to AVIF (WebP fallback).

    Returns ``(payload, mime_type, extension)``. Raises a DRF ValidationError
    keyed under ``cover`` so callers surface field errors in the same shape as
    the rest of the API.
    """
    content_type = getattr(upload, 'content_type', '') or ''
    if not content_type.lower().startswith('image/'):
        raise serializers.ValidationError(
            {'cover': f'Expected an image, received {content_type or "unknown"}.'}
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if getattr(upload, 'size', 0) > max_bytes:
        raise serializers.ValidationError(
            {'cover': f'Maximum upload size is {settings.MAX_UPLOAD_SIZE_MB} MB.'}
        )

    try:
        upload.seek(0)
        with PILImage.open(upload) as source:
            # Collection covers are static: keep the first frame, as RGB.
            frame = source.convert('RGB')
            frame.thumbnail((COVER_MAX_EDGE, COVER_MAX_EDGE))
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise serializers.ValidationError(
            {'cover': 'That file is not an image the archive can read.'}
        ) from exc
    finally:
        try:
            upload.seek(0)
        except Exception:
            pass

    payload = None
    mime_type = ''
    extension = ''
    try:
        for image_format, candidate_mime, candidate_extension, options in COVER_FORMATS:
            buffer = io.BytesIO()
            try:
                frame.save(buffer, format=image_format, **options)
            except (KeyError, OSError, TypeError, ValueError):
                # This Pillow build cannot encode the format; try the next one.
                continue
            payload = buffer.getvalue()
            mime_type = candidate_mime
            extension = candidate_extension
            break
    finally:
        frame.close()

    if payload is None:
        raise serializers.ValidationError(
            {'cover': 'The cover image could not be converted for storage.'}
        )
    return payload, mime_type, extension


def cleanup_cover_assets(*, local_name='', drive_file_id='', storage=None) -> None:
    """Best-effort removal of uploaded cover bytes.

    Never touches archive `Image` rows: `cover_image` is only a reference.
    Cleanup failures are logged and swallowed so replacing or removing a cover
    succeeds even if an old Drive file cannot be deleted.
    """
    if drive_file_id:
        try:
            shot = (
                DriveScreenshot.objects.filter(google_file_id=drive_file_id)
                .select_related('connection')
                .first()
            )
            if shot is not None:
                drive_services.delete_screenshot(
                    shot, folder_name=COVER_SERIES_NAME
                )
            else:
                drive_services.delete_cached_drive_file(drive_file_id)
        except Exception:
            logger.warning(
                'Could not clean up Drive collection cover %s.',
                drive_file_id,
                exc_info=True,
            )
    if local_name:
        try:
            (storage or default_storage).delete(local_name)
        except Exception:
            logger.warning(
                'Could not delete local collection cover %s.',
                local_name,
                exc_info=True,
            )


def _uploaded_cover_state(collection) -> tuple[str, str, object]:
    local_name = collection.cover_file.name if collection.cover_file else ''
    storage = collection.cover_file.storage if collection.cover_file else None
    drive_file_id = collection.cover_drive_file_id or ''
    return local_name, drive_file_id, storage


def apply_cover(collection, upload, uploader) -> None:
    """Replace a collection's cover with an uploaded custom image.

    The upload is stored on the uploader's connected Drive when present, or
    locally otherwise. Existing `cover_image`/`cover_url` references are
    replaced; the previous uploaded asset is cleaned up only after the new
    cover has been saved.
    """
    payload, mime_type, extension = convert_cover_upload(upload)
    connection = _drive_connection_for(uploader)

    old_local_name, old_drive_file_id, old_storage = _uploaded_cover_state(collection)

    original_name = getattr(upload, 'name', '') or 'cover'
    stem = Path(original_name).stem or 'cover'
    stored_name = f'{stem}{extension}'

    if connection is not None:
        drive_shot = drive_services.upload_screenshot(
            connection,
            uploader,
            ContentFile(payload, name=stored_name),
            stored_name,
            mime_type,
            description=f'Collection cover: {collection.name}',
            series_name=COVER_SERIES_NAME,
        )
        # Seeding the preview cache is best-effort and must never fail a
        # landed Drive upload.
        try:
            drive_services.store_cached_drive_bytes(
                drive_shot.google_file_id, payload
            )
        except Exception:
            pass
        collection.cover_drive_file_id = drive_shot.google_file_id
        collection.cover_file = ''
    else:
        collection.cover_file.save(stored_name, ContentFile(payload), save=False)
        collection.cover_drive_file_id = ''

    collection.cover_image = None
    collection.cover_url = ''
    collection.save()

    cleanup_cover_assets(
        local_name=old_local_name,
        drive_file_id=old_drive_file_id,
        storage=old_storage,
    )


def clear_cover(collection) -> None:
    """Remove a collection's cover, keeping archive Image rows untouched."""
    old_local_name, old_drive_file_id, old_storage = _uploaded_cover_state(collection)
    collection.cover_file = ''
    collection.cover_drive_file_id = ''
    collection.cover_image = None
    collection.cover_url = ''
    collection.save()

    cleanup_cover_assets(
        local_name=old_local_name,
        drive_file_id=old_drive_file_id,
        storage=old_storage,
    )
