"""Member profile avatar upload, re-encoding and cleanup.

Avatars are small square images stored on the archive media volume
(``MEDIA_ROOT/avatars``, i.e. ``/data/media/avatars`` on Wasmer — not Google
Drive). Both members must be able to load each other's avatars in the header,
so they live with the rest of the archive's local media. Uploads are
re-encoded to a bounded 256px WebP/PNG so untrusted files are never served
as-is.
"""

import io
import logging
import uuid

from django.core.files.base import ContentFile
from PIL import Image as PILImage
from PIL import ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

AVATAR_EDGE = 256
AVATAR_MAX_BYTES = 5 * 1024 * 1024
AVATAR_MAX_PIXELS = 25_000_000
AVATAR_MIME_TYPES = {'image/png', 'image/jpeg', 'image/webp', 'image/gif'}
AVATAR_FORMATS = (
    ('WEBP', '.webp', {'quality': 86, 'method': 4}),
    ('PNG', '.png', {'optimize': True}),
)


class AvatarError(Exception):
    """The uploaded avatar could not be accepted or decoded."""


def render_avatar(upload) -> tuple[bytes, str]:
    """Validate an uploaded avatar and return ``(payload, extension)``."""
    content_type = (getattr(upload, 'content_type', '') or '').lower()
    if content_type not in AVATAR_MIME_TYPES:
        raise AvatarError('Unsupported image type.')
    if getattr(upload, 'size', 0) > AVATAR_MAX_BYTES:
        raise AvatarError('Image is too large.')

    framed = None
    fitted = None
    try:
        upload.seek(0)
        with PILImage.open(upload) as source:
            if source.width * source.height > AVATAR_MAX_PIXELS:
                raise AvatarError('Image dimensions are too large.')
            framed = ImageOps.exif_transpose(source).convert('RGBA')
            fitted = ImageOps.fit(
                framed,
                (AVATAR_EDGE, AVATAR_EDGE),
                method=PILImage.Resampling.LANCZOS,
            )
    except AvatarError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
        PILImage.DecompressionBombError,
    ) as exc:
        raise AvatarError('Unreadable image.') from exc
    finally:
        try:
            upload.seek(0)
        except Exception:
            pass

    payload = None
    extension = ''
    try:
        for image_format, candidate_extension, options in AVATAR_FORMATS:
            buffer = io.BytesIO()
            try:
                fitted.save(buffer, format=image_format, **options)
            except (KeyError, OSError, TypeError, ValueError):
                # This Pillow build cannot encode the format; try the next one.
                continue
            payload = buffer.getvalue()
            extension = candidate_extension
            break
    finally:
        fitted.close()
        framed.close()

    if payload is None:
        raise AvatarError('Image conversion failed.')
    return payload, extension


def _delete_avatar_file(storage, name: str) -> None:
    if not storage or not name:
        return
    try:
        storage.delete(name)
    except Exception:
        logger.warning('Could not delete profile avatar %s.', name, exc_info=True)


def apply_avatar(profile, upload) -> None:
    """Replace ``profile``'s avatar with a processed upload and clean up the old file."""
    payload, extension = render_avatar(upload)
    old_name = profile.avatar.name if profile.avatar else ''
    old_storage = profile.avatar.storage if profile.avatar else None
    filename = f'{profile.public_id}-{uuid.uuid4().hex[:12]}{extension}'
    profile.avatar.save(filename, ContentFile(payload), save=False)
    profile.avatar_url = ''
    profile.save(update_fields=['avatar', 'avatar_url'])
    if old_name and old_name != profile.avatar.name:
        _delete_avatar_file(old_storage, old_name)


def clear_avatar(profile) -> None:
    """Remove both an uploaded avatar and any legacy external avatar URL."""
    old_name = profile.avatar.name if profile.avatar else ''
    old_storage = profile.avatar.storage if profile.avatar else None
    profile.avatar = ''
    profile.avatar_url = ''
    profile.save(update_fields=['avatar', 'avatar_url'])
    _delete_avatar_file(old_storage, old_name)
