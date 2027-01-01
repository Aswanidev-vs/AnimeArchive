"""Write path: take an uploaded file and produce an archive entry plus locations.

The bytes land on the configured storage; the database records the location as an
`ImageLocation` row so swapping in the B2 adapter later changes this module only.
"""

import hashlib
import io
import ipaddress
import logging
import socket
import urllib.parse
import urllib.request
from pathlib import Path

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.db import connection, transaction
from PIL import Image as PILImage
from PIL import UnidentifiedImageError
from rest_framework import serializers

from archive.labels import drive_label
from archive.models import Anime, Episode, Image, Tag
from gdrive import services as drive_services
from gdrive.exceptions import GoogleReauthRequired
from gdrive.models import Screenshot as DriveScreenshot
from storage.models import ImageLocation, StorageAccount

logger = logging.getLogger(__name__)

THUMBNAIL_MAX_EDGE = 1200
THUMBNAIL_QUALITY = 82
GRID_THUMBNAIL_MAX_EDGE = 640
GRID_THUMBNAIL_QUALITY = 78
ALLOWED_MIME_PREFIX = 'image/'

# Browser-transcoded media (see issue #147): the client encodes with
# Mediabunny and the server only stores the rendition. Caps live here so a
# hand-rolled request cannot bypass the upload form's checks.
MEDIA_MIME_PREFIXES = ('video/', 'audio/')
MEDIA_MAX_DURATION_SECONDS = {'video': 180, 'audio': 3600}
MEDIA_EXTENSIONS = {
    'video/webm': '.webm',
    'video/mp4': '.mp4',
    'audio/webm': '.webm',
    'audio/mp4': '.m4a',
    'audio/ogg': '.ogg',
    'audio/flac': '.flac',
    'audio/x-flac': '.flac',
    'audio/wav': '.wav',
    'audio/wave': '.wav',
    'audio/x-wav': '.wav',
}

AVIF_QUALITY = 55
WEBP_QUALITY = 82

# Stored format preference: AVIF, with WebP as the fallback for builds whose
# Pillow cannot encode AVIF. Each entry is (Pillow format, mime, ext, options).
STORAGE_FORMATS = (
    ('AVIF', 'image/avif', '.avif', {'quality': AVIF_QUALITY}),
    ('WEBP', 'image/webp', '.webp', {'quality': WEBP_QUALITY, 'method': 4}),
)


def local_account() -> StorageAccount:
    account, _ = StorageAccount.objects.get_or_create(
        provider=StorageAccount.LOCAL,
        account_label='Local archive disk',
        defaults={
            'connection_status': StorageAccount.CONNECTED,
            'quota_bytes': 50 * 1024 * 1024 * 1024,
        },
    )
    return account


def _checksum(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _normalise_frame(source) -> tuple[PILImage.Image, int]:
    """Copy the current frame to a plain RGB(A) image, plus its delay in ms."""
    has_alpha = source.mode in ('RGBA', 'LA') or (
        source.mode == 'P' and 'transparency' in source.info
    )
    frame = source.convert('RGBA' if has_alpha else 'RGB')
    return frame, int(source.info.get('duration') or 0)


def _convert_to_storage_format(upload) -> tuple[bytes, str, str, int, int]:
    """Re-encode the upload as AVIF (or WebP) and return its stored form.

    Returns ``(payload, mime_type, extension, width, height)``. One canonical
    stored copy keeps every location byte-identical, so the format is decided
    once here rather than per storage provider. Every frame of an animated
    GIF/APNG/WebP upload is re-encoded so the animation is not silently
    reduced to its first frame.
    """
    upload.seek(0)
    try:
        with PILImage.open(upload) as source:
            width, height = source.size
            frame_count = getattr(source, 'n_frames', 1) or 1
            frames: list[PILImage.Image] = []
            durations: list[int] = []
            for index in range(frame_count):
                source.seek(index)
                frame, duration = _normalise_frame(source)
                frames.append(frame)
                durations.append(duration)
            loop = source.info.get('loop', 0)
    except (UnidentifiedImageError, OSError) as exc:
        raise serializers.ValidationError(
            {'original': 'That file is not an image the archive can read.'}
        ) from exc
    finally:
        upload.seek(0)

    animated = len(frames) > 1
    for image_format, mime_type, extension, options in STORAGE_FORMATS:
        buffer = io.BytesIO()
        save_options = dict(options)
        if animated:
            save_options.update(
                save_all=True,
                append_images=frames[1:],
                duration=durations,
                loop=loop,
            )
        try:
            frames[0].save(buffer, format=image_format, **save_options)
        except (KeyError, OSError, TypeError, ValueError):
            # This Pillow build cannot encode the format (or its animation):
            # try the next one.
            continue
        return buffer.getvalue(), mime_type, extension, width, height

    raise serializers.ValidationError(
        {'original': 'The image could not be converted for storage.'}
    )


def build_thumbnail(upload) -> ContentFile:
    upload.seek(0)
    with PILImage.open(upload) as source:
        frame = source.convert('RGB')
        frame.thumbnail((THUMBNAIL_MAX_EDGE, THUMBNAIL_MAX_EDGE))
        buffer = io.BytesIO()
        frame.save(buffer, format='JPEG', quality=THUMBNAIL_QUALITY, optimize=True)
    upload.seek(0)
    return ContentFile(buffer.getvalue())


def build_grid_thumbnail(upload) -> ContentFile:
    upload.seek(0)
    with PILImage.open(upload) as source:
        frame = source.convert('RGB')
        frame.thumbnail((GRID_THUMBNAIL_MAX_EDGE, GRID_THUMBNAIL_MAX_EDGE))
        buffer = io.BytesIO()
        frame.save(buffer, format='JPEG', quality=GRID_THUMBNAIL_QUALITY, optimize=True)
    upload.seek(0)
    return ContentFile(buffer.getvalue())


def _placeholder_thumbnail() -> ContentFile:
    """Solid stand-in when a media upload carries no poster frame."""
    buffer = io.BytesIO()
    PILImage.new('RGB', (640, 640), (26, 27, 38)).save(
        buffer, format='JPEG', quality=THUMBNAIL_QUALITY
    )
    return ContentFile(buffer.getvalue())


_COVER_MAX_BYTES = 5 * 1024 * 1024
AUDIO_COVER_SERIES_NAME = 'Audio Covers'


def _validate_cover_url(url: str) -> None:
    """Reject cover URLs that are not public http(s) image endpoints.

    ``cover_url`` is user-supplied (upload form), so fetching it blindly
    would be an SSRF hole: only globally routable addresses on standard
    ports pass, and redirect hops are re-validated the same way.
    """
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname:
        raise ValueError('unsupported cover URL')
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError('unsupported cover port') from exc
    if port not in (None, 80, 443):
        raise ValueError('unsupported cover port')
    hostname = parsed.hostname
    if hostname.lower() == 'localhost':
        raise ValueError('non-public cover host')
    resolved_port = port or (443 if parsed.scheme == 'https' else 80)
    try:
        infos = socket.getaddrinfo(hostname, resolved_port, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError) as exc:
        raise ValueError('unresolvable cover host') from exc
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError('non-public cover host')


class _CoverRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_cover_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _series_cover_bytes(anime) -> bytes | None:
    """Fetch the series cover image bytes, or None when unavailable.

    Used as the artwork for audio uploads without a client poster: the
    cover is the natural artwork for a track from that series. Any fetch
    or decode failure falls back to the placeholder thumbnail.
    """
    url = (getattr(anime, 'cover_url', '') or '').strip()
    if not url.startswith(('http://', 'https://')):
        return None
    try:
        _validate_cover_url(url)
        opener = urllib.request.build_opener(_CoverRedirectHandler())
        with opener.open(url, timeout=5) as response:
            content_type = (response.headers.get('Content-Type') or '').lower()
            if content_type and not content_type.startswith('image/'):
                return None
            payload = response.read(_COVER_MAX_BYTES + 1)
    except Exception:  # noqa: BLE001 - cover is best-effort artwork
        return None
    return payload if len(payload) <= _COVER_MAX_BYTES else None


def _prepare_media(upload, content_type, *, poster, duration_seconds, width, height, anime=None):
    """Validate a browser-transcoded video/audio upload and derive thumbs.

    Returns ``(payload, mime_type, extension, width, height, thumbnail,
    grid_thumbnail)``. The browser did the encoding and poster extraction;
    Wasmer/WASIX cannot decode media server-side, so nothing is transcoded
    here — only caps are enforced and thumbnails derived from the poster.
    """
    kind = content_type.split('/', 1)[0].lower()
    mime_type = content_type.lower()
    extension = MEDIA_EXTENSIONS.get(mime_type)
    if extension is None:
        raise serializers.ValidationError(
            {'original': f'This media type is not supported: {content_type}.'}
        )
    # Duration is required for media: the cap below is meaningless if a
    # hand-rolled request can simply omit it.
    if duration_seconds is None or duration_seconds <= 0:
        raise serializers.ValidationError(
            {'original': 'durationSeconds is required for media uploads.'}
        )
    cap = MEDIA_MAX_DURATION_SECONDS[kind]
    if duration_seconds > cap:
        raise serializers.ValidationError(
            {'original': f'This {kind} clip is longer than {cap // 60} minutes.'}
        )
    upload.seek(0)
    payload = upload.read()
    if poster is not None:
        thumbnail = build_thumbnail(poster)
        grid_thumbnail = build_grid_thumbnail(poster)
    elif kind == 'audio' and (cover := _series_cover_bytes(anime)) is not None:
        try:
            thumbnail = build_thumbnail(io.BytesIO(cover))
            grid_thumbnail = build_grid_thumbnail(io.BytesIO(cover))
        except Exception:  # noqa: BLE001 - undecodable cover: placeholder below
            thumbnail = _placeholder_thumbnail()
            grid_thumbnail = _placeholder_thumbnail()
    else:
        thumbnail = _placeholder_thumbnail()
        grid_thumbnail = _placeholder_thumbnail()
    return payload, mime_type, extension, width, height, thumbnail, grid_thumbnail


def _drive_connection_for(uploader: User | None):
    """The uploader's connected Drive, or None to stay on local storage.

    A connection that exists but needs re-authentication is an error, not
    a silent fallback to local disk: the member asked for Drive storage
    and must hear that it needs reconnecting (and must never spill into
    anyone else's account).
    """
    if uploader is None:
        return None
    connection = drive_services.get_user_connection(uploader)
    if connection is None:
        return None
    if connection.reauth_required or not connection.is_connected:
        raise GoogleReauthRequired()
    return connection


def _drive_account(connection, uploader: User | None) -> StorageAccount:
    # Reuse the connection's existing account (by reference, then an unclaimed
    # legacy owner row) so relabelling old rows can never create a second
    # account for one Drive.
    reference = f'gdrive-connection:{connection.pk}'
    account = StorageAccount.objects.filter(
        provider=StorageAccount.GDRIVE, credentials_reference=reference,
    ).first()
    if account is None and uploader is not None:
        # Only a row with no reference at all is a legacy row this connection
        # may claim; an account bound to another connection's reference is
        # never borrowed.
        account = (
            StorageAccount.objects.filter(
                provider=StorageAccount.GDRIVE,
                owner=uploader,
                credentials_reference='',
            ).order_by('pk').first()
        )
        if account is not None:
            account.credentials_reference = reference
            account.save(update_fields=['credentials_reference'])
    if account is None:
        account = StorageAccount.objects.create(
            provider=StorageAccount.GDRIVE,
            account_label=drive_label(connection),
            owner=uploader,
            connection_status=StorageAccount.CONNECTED,
            credentials_reference=reference,
        )
    return account


_CONNECTION_UNSET = object()


def _persist_image_bytes(
    image, *, payload, mime_type, stored_name, thumbnail, grid_thumbnail=None,
    uploader, connection, drive_description='', drive_tags='',
):
    """Store ``payload`` for ``image`` and record its locations.

    Shared by fresh uploads (``ingest_image``) and full-bundle imports
    (``attach_stored_image``) so both land bytes, thumbnails, preview-cache
    seeds and Drive compensation identically. Local bytes go to the archive
    disk; Drive bytes go to the uploader's own ``ScreenshotLibrary/<series>``
    before the row is saved, and any later failure deletes the landed Drive
    file again. Returns the Drive screenshot row, or None for local storage.
    """
    if connection is None:
        image.original.save(stored_name, ContentFile(payload), save=False)
        image.thumbnail.save(f'{image.pk or "new"}.jpg', thumbnail, save=False)
        if grid_thumbnail is not None:
            image.thumbnail_grid.save(f'{image.pk or "new"}_g.jpg', grid_thumbnail, save=False)
        image.save()

        account = local_account()
        for location_type, field in (
            (ImageLocation.ORIGINAL, image.original),
            (ImageLocation.THUMBNAIL, image.thumbnail),
        ):
            if not field:
                continue
            ImageLocation.objects.get_or_create(
                image=image,
                storage_account=account,
                object_key=field.name,
                defaults={
                    'location_type': location_type,
                    'verification_status': ImageLocation.VERIFIED,
                    'size_bytes': field.size,
                },
            )
        return None

    # Bytes go to the uploader's own Drive, inside ScreenshotLibrary/<series>;
    # the archive row keeps only metadata plus locations pointing at the
    # Drive file ids. Upload before saving the row so a Drive failure
    # leaves no phantom frame.
    drive_folder_name = image.anime.title
    drive_shot = drive_services.upload_screenshot(
        connection,
        uploader,
        ContentFile(payload, name=stored_name),
        stored_name,
        mime_type,
        description=drive_description,
        tags=drive_tags,
        series_name=drive_folder_name,
    )
    # The Drive file has landed; everything from here until the caller's
    # transaction commits must either finish or remove those bytes again,
    # or a failed upload would leave an orphan file in the member's Drive.
    try:
        # Seed the preview cache with the exact uploaded bytes so the first
        # preview request does not need to fetch the file back from Drive.
        # Caching is best-effort and must never fail a landed Drive upload.
        try:
            drive_services.store_cached_drive_bytes(drive_shot.google_file_id, payload)
        except Exception:
            pass
        # A small derived thumbnail stays on local disk so gallery cards never
        # download the full Drive original; Drive remains the source of truth.
        image.thumbnail.save(f'{image.pk or "new"}.jpg', thumbnail, save=False)
        if grid_thumbnail is not None:
            image.thumbnail_grid.save(f'{image.pk or "new"}_g.jpg', grid_thumbnail, save=False)
        image.save()

        account = _drive_account(connection, uploader)
        ImageLocation.objects.create(
            image=image,
            storage_account=account,
            object_key=drive_shot.google_file_id,
            location_type=ImageLocation.ORIGINAL,
            verification_status=ImageLocation.VERIFIED,
            size_bytes=image.file_size,
        )
        if image.thumbnail:
            ImageLocation.objects.create(
                image=image,
                storage_account=local_account(),
                object_key=image.thumbnail.name,
                location_type=ImageLocation.THUMBNAIL,
                verification_status=ImageLocation.VERIFIED,
                size_bytes=image.thumbnail.size,
            )
    except Exception:
        try:
            drive_services.delete_drive_file(
                drive_shot, folder_name=drive_folder_name
            )
        except Exception:
            pass
        raise
    return drive_shot


def attach_stored_image(
    image, *, payload, mime_type, extension, width, height, stored_name,
    uploader, connection=_CONNECTION_UNSET, drive_description='', drive_tags='',
) -> Image:
    """Attach already-canonical stored bytes to an existing ``Image`` row.

    Used by full-archive bundle imports: the bundle carries the archive's
    stored form verbatim (checksum-stable, so re-imports dedupe exactly),
    thumbnails are regenerated like fresh uploads, and bytes land on the
    importing member's own Drive (or local disk when they have no Drive).
    Pass ``connection=None`` to force local storage; omit it to resolve the
    uploader's connection (raising when it needs re-authentication).
    """
    if not payload:
        raise serializers.ValidationError(
            {'original': 'An image file is required.'}
        )
    if not (mime_type or '').lower().startswith(ALLOWED_MIME_PREFIX):
        raise serializers.ValidationError(
            {'original': f'Expected an image, received {mime_type or "unknown"}.'}
        )

    # The stored name must carry the decoded type's extension, not whatever
    # suffix the caller guessed (a bundle path can lie about its contents).
    if not (isinstance(extension, str) and extension.startswith('.')):
        extension = '.img'
    stored_name = f"{Path(stored_name).stem or 'frame'}{extension}"

    upload = io.BytesIO(payload)
    upload.name = stored_name
    thumbnail = build_thumbnail(upload)
    grid_thumbnail = build_grid_thumbnail(upload)
    resolved = (
        _drive_connection_for(uploader)
        if connection is _CONNECTION_UNSET
        else connection
    )

    image.width = width
    image.height = height
    image.mime_type = mime_type
    image.file_size = len(payload)
    image.checksum_sha256 = _checksum(payload)
    image.upload_status = Image.UPLOAD_READY
    _persist_image_bytes(
        image,
        payload=payload,
        mime_type=mime_type,
        stored_name=stored_name,
        thumbnail=thumbnail,
        grid_thumbnail=grid_thumbnail,
        uploader=uploader,
        connection=resolved,
        drive_description=drive_description,
        drive_tags=drive_tags,
    )
    return image


def ingest_image(*, validated_data: dict, uploader: User | None = None) -> Image:
    upload = validated_data.pop('original', None)
    tag_names = validated_data.pop('tags', []) or []
    characters = validated_data.pop('characters', []) or []
    poster = validated_data.pop('poster', None)
    duration_seconds = validated_data.pop('duration_seconds', None)
    client_width = validated_data.pop('width', None) or 0
    client_height = validated_data.pop('height', None) or 0
    cover = validated_data.pop('cover', None)

    if upload is None:
        raise serializers.ValidationError({'original': 'An image file is required.'})

    content_type = getattr(upload, 'content_type', '') or ''
    if content_type.startswith(MEDIA_MIME_PREFIXES):
        (
            payload, mime_type, extension, width, height,
            thumbnail, grid_thumbnail,
        ) = _prepare_media(
            upload, content_type,
            poster=poster,
            duration_seconds=duration_seconds,
            width=client_width,
            height=client_height,
            anime=validated_data.get('anime'),
        )
        # Media cuts are screenshots, never artworks, whatever the client sent.
        validated_data['kind'] = Image.KIND_SCREENSHOT
    elif content_type.startswith(ALLOWED_MIME_PREFIX):
        payload, mime_type, extension, width, height = _convert_to_storage_format(upload)
        duration_seconds = None
        thumbnail = build_thumbnail(upload)
        grid_thumbnail = build_grid_thumbnail(upload)
    else:
        raise serializers.ValidationError(
            {'original': f'Expected an image, received {content_type or "unknown"}.'}
        )
    checksum = _checksum(payload)
    stored_name = f'{Path(upload.name or "frame").stem or "frame"}{extension}'

    connection = _drive_connection_for(uploader)

    image = Image(
        **validated_data,
        characters=characters,
        uploaded_by=uploader,
        width=width,
        height=height,
        mime_type=mime_type,
        file_size=len(payload),
        duration_seconds=duration_seconds,
        checksum_sha256=checksum,
        upload_status=Image.UPLOAD_READY,
    )

    drive_shot = _persist_image_bytes(
        image,
        payload=payload,
        mime_type=mime_type,
        stored_name=stored_name,
        thumbnail=thumbnail,
        grid_thumbnail=grid_thumbnail,
        uploader=uploader,
        connection=connection,
        drive_description=str(
            validated_data.get('description') or validated_data.get('notes') or ''
        ),
        drive_tags=','.join(tag_names),
    )

    try:
        image.tags.set([Tag.objects.get_or_create(name=name.strip())[0] for name in tag_names if name.strip()])
        if cover is not None and (mime_type or '').lower().startswith('audio/'):
            set_custom_cover(image, cover, uploader=uploader)
    except Exception:
        # A landed Drive upload must not outlive a rolled-back archive row.
        if drive_shot is not None:
            try:
                drive_services.delete_drive_file(
                    drive_shot, folder_name=image.anime.title
                )
            except Exception:
                pass
        raise

    return image


def lock_series_name(series_name: str) -> None:
    """Serialize series creation for the same name across concurrent uploads.

    Must be called inside ``transaction.atomic()``. Postgres takes a
    transaction-scoped advisory lock keyed by the normalized name; SQLite's
    IMMEDIATE transaction mode already serializes writers inside the block.
    """
    key = series_name.strip().casefold()
    if not key or connection.vendor != 'postgresql':
        return
    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))',
            [key],
        )


def prune_empty_parents(anime_id, episode_id) -> None:
    """Delete an episode or series once its last cut has moved/deleted away."""
    if episode_id is not None and not Image.objects.filter(episode_id=episode_id).exists():
        Episode.objects.filter(pk=episode_id).delete()
    if anime_id is not None and not Image.objects.filter(anime_id=anime_id).exists():
        Anime.objects.filter(pk=anime_id).delete()


def _delete_local_cover_field(field, name: str, storage) -> None:
    if not name or storage is None:
        return
    try:
        if storage.exists(name):
            storage.delete(name)
    except Exception:
        logger.warning('Could not delete local audio cover %s.', name, exc_info=True)


def _cleanup_drive_cover_file(file_id: str) -> None:
    """Best-effort removal of a Drive-backed audio cover."""
    if not file_id:
        return
    try:
        shot = (
            DriveScreenshot.objects.filter(google_file_id=file_id)
            .select_related('connection')
            .first()
        )
        if shot is not None:
            drive_services.delete_screenshot(
                shot, folder_name=AUDIO_COVER_SERIES_NAME
            )
        else:
            drive_services.delete_cached_drive_file(file_id)
    except Exception:
        logger.warning(
            'Could not clean up Drive audio cover %s.', file_id, exc_info=True
        )


def set_custom_cover(image: Image, upload, *, uploader=None) -> None:
    """Replace an audio cut's member-supplied cover.

    The canonical cover image is uploaded to the acting member's Drive under
    ``ScreenshotLibrary/Audio Covers`` when they have a connected Drive, or
    stored locally otherwise. A derived thumbnail always stays on local disk so
    gallery cards stay light; the uploaded cover is cleaned up when replaced.
    """
    if hasattr(upload, 'seek'):
        upload.seek(0)
    payload = upload.read() if hasattr(upload, 'read') else bytes(upload)
    if len(payload) > _COVER_MAX_BYTES:
        raise serializers.ValidationError(
            {'file': 'That cover is larger than 5 MB.'}
        )
    converted, mime_type, extension, _w, _h = _convert_to_storage_format(
        io.BytesIO(payload)
    )
    thumbnail = build_thumbnail(io.BytesIO(converted))

    owner = uploader if uploader is not None else image.uploaded_by
    connection = _drive_connection_for(owner)
    original_name = getattr(upload, 'name', '') or 'cover'
    stem = Path(original_name).stem or 'cover'
    stored_name = f'{stem}{extension}'

    old_local_name = image.custom_cover.name if image.custom_cover else ''
    old_local_storage = image.custom_cover.storage if image.custom_cover else None
    old_thumb_name = (
        image.custom_cover_thumbnail.name if image.custom_cover_thumbnail else ''
    )
    old_thumb_storage = (
        image.custom_cover_thumbnail.storage if image.custom_cover_thumbnail else None
    )
    old_drive_id = image.custom_cover_drive_file_id or ''

    drive_file_id = ''
    try:
        if connection is not None:
            drive_shot = drive_services.upload_screenshot(
                connection,
                owner,
                ContentFile(converted, name=stored_name),
                stored_name,
                mime_type,
                description=f'Audio cover: {image.title or image.pk}',
                series_name=AUDIO_COVER_SERIES_NAME,
            )
            drive_file_id = drive_shot.google_file_id
            # Seeding the preview cache is best-effort and must never fail a
            # landed Drive upload.
            try:
                drive_services.store_cached_drive_bytes(drive_file_id, converted)
            except Exception:
                pass
            image.custom_cover = ''
            image.custom_cover_drive_file_id = drive_file_id
        else:
            image.custom_cover_drive_file_id = ''
            image.custom_cover.save(
                stored_name, ContentFile(converted), save=False
            )
        image.custom_cover_thumbnail.save(
            f'{image.pk or "cover"}.jpg', thumbnail, save=False
        )
        image.save(update_fields=[
            'custom_cover', 'custom_cover_thumbnail',
            'custom_cover_drive_file_id', 'updated_at',
        ])
    except Exception:
        # A Drive upload that landed before the row save must not be orphaned.
        if drive_file_id:
            _cleanup_drive_cover_file(drive_file_id)
        raise

    if old_local_name and (
        connection is not None or old_local_name != image.custom_cover.name
    ):
        _delete_local_cover_field(image.custom_cover, old_local_name, old_local_storage)
    if old_thumb_name and old_thumb_name != image.custom_cover_thumbnail.name:
        _delete_local_cover_field(
            image.custom_cover_thumbnail, old_thumb_name, old_thumb_storage
        )
    if old_drive_id and old_drive_id != image.custom_cover_drive_file_id:
        _cleanup_drive_cover_file(old_drive_id)


def clear_custom_cover(image: Image) -> None:
    """Remove a cut's custom cover; display falls back to series/AniList."""
    old_local_name = image.custom_cover.name if image.custom_cover else ''
    old_local_storage = image.custom_cover.storage if image.custom_cover else None
    old_thumb_name = (
        image.custom_cover_thumbnail.name if image.custom_cover_thumbnail else ''
    )
    old_thumb_storage = (
        image.custom_cover_thumbnail.storage if image.custom_cover_thumbnail else None
    )
    old_drive_id = image.custom_cover_drive_file_id or ''
    image.custom_cover = ''
    image.custom_cover_thumbnail = ''
    image.custom_cover_drive_file_id = ''
    image.save(update_fields=[
        'custom_cover', 'custom_cover_thumbnail',
        'custom_cover_drive_file_id', 'updated_at',
    ])
    if old_local_name:
        _delete_local_cover_field(image.custom_cover, old_local_name, old_local_storage)
    if old_thumb_name:
        _delete_local_cover_field(
            image.custom_cover_thumbnail, old_thumb_name, old_thumb_storage
        )
    if old_drive_id:
        _cleanup_drive_cover_file(old_drive_id)


def remove_image(image: Image) -> None:
    """Delete a frame from the archive and from wherever its bytes live.

    Every Drive copy is removed first, before any database row is touched: a
    Drive failure part-way through then leaves the archive exactly as it was,
    and a retry re-runs safely because an already-deleted file is a tolerated
    404. The local files and all rows (gdrive Screenshot, locations, tags,
    collection entries, the archive frame) go together in one transaction.
    """
    series_name = image.anime.title if image.anime_id else ''
    drive_deletes = []
    for location in image.locations.select_related('storage_account'):
        if location.storage_account.provider != StorageAccount.GDRIVE:
            continue
        drive_shot = (
            DriveScreenshot.objects.filter(google_file_id=location.object_key)
            .select_related('connection')
            .first()
        )
        if drive_shot is not None:
            drive_deletes.append((drive_shot, series_name))
    if image.custom_cover_drive_file_id:
        cover_shot = (
            DriveScreenshot.objects.filter(
                google_file_id=image.custom_cover_drive_file_id
            )
            .select_related('connection')
            .first()
        )
        if cover_shot is not None:
            drive_deletes.append((cover_shot, AUDIO_COVER_SERIES_NAME))

    for drive_shot, folder_name in drive_deletes:
        # Removing the last file from ScreenshotLibrary/<folder> should also
        # remove that now-empty folder from the member's Drive.
        drive_services.delete_drive_file(drive_shot, folder_name=folder_name)

    anime_id = image.anime_id
    episode_id = image.episode_id

    with transaction.atomic():
        for drive_shot, _folder_name in drive_deletes:
            drive_shot.delete()
        for field in (
            image.original, image.thumbnail,
            image.custom_cover, image.custom_cover_thumbnail,
        ):
            if field:
                field.delete(save=False)
        image.delete()

        # Uploading creates missing series/episodes implicitly, so once their
        # last cut is gone those rows would otherwise linger as empty shells.
        prune_empty_parents(anime_id, episode_id)
