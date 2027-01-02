"""Full-archive bundle export/import (``.zip``): metadata plus image bytes.

A bundle is a ZIP holding ``manifest.json`` (the same sections as the
metadata-only JSON export, with signed URLs stripped and per-file references
added) and ``files/`` with the canonical stored bytes of every cut and
collection cover whose bytes this instance can read.

Import reuses the metadata importer (``archive.importer``) for rows, then
attaches each verified file to its imported cut through the ingest storage
helpers, so restored cuts land in the importing member's own Drive
``ScreenshotLibrary/<series>`` (or local disk when they have none) exactly
like fresh uploads. Bytes are stored verbatim — they already are the
archive's canonical form — which keeps ``checksum_sha256`` stable and makes
re-imports dedupe exactly. Per-file failures (bad checksum, zip-slip path,
non-image bytes, Drive outage) are reported as warnings and never abort the
rest of the import. No tokens, secrets, signed URLs or session data are ever
written into a bundle.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

from django.conf import settings
from PIL import Image as PILImage
from PIL import UnidentifiedImageError

from archive.covers import apply_cover
from archive.importer import ArchiveImportError, _clean_collection_cover_url, _run_import
from archive.ingest import _drive_connection_for, attach_stored_image, set_custom_cover
from archive.serializers import (
    AnimeSerializer,
    CollectionSerializer,
    EpisodeSerializer,
    ImageSerializer,
    TagSerializer,
)
from gdrive import services as drive_services
from gdrive.exceptions import GoogleReauthRequired
from gdrive.models import Screenshot as DriveScreenshot
from storage.models import ImageLocation

logger = logging.getLogger(__name__)

BUNDLE_FORMAT = 'animearchive-full'
BUNDLE_VERSION = 1
MANIFEST_NAME = 'manifest.json'
# Hard cap on decompressed manifest size, enforced while streaming (not just
# from the central-directory header, which can lie). Real manifests are the
# metadata sections only — far below this even for very large archives.
MANIFEST_MAX_BYTES = 64 * 1024 * 1024

_EXT_BY_MIME = {
    'image/avif': '.avif',
    'image/webp': '.webp',
    'image/png': '.png',
    'image/jpeg': '.jpg',
    'image/gif': '.gif',
    'image/bmp': '.bmp',
    'image/tiff': '.tif',
}


class ArchiveBundleError(ValueError):
    """Raised when an uploaded ZIP is not a usable archive bundle."""


def _sniff_mime(payload: bytes) -> str:
    try:
        with PILImage.open(io.BytesIO(payload)) as image:
            return (PILImage.MIME.get(image.format or '', '') or '').lower()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        return ''


def _extension_for(mime_type: str, fallback_name: str = '') -> str:
    extension = _EXT_BY_MIME.get((mime_type or '').lower())
    if extension:
        return extension
    suffix = Path(fallback_name or '').suffix.lower()
    return suffix if suffix in _EXT_BY_MIME.values() else '.img'


def _read_local_field(field) -> bytes | None:
    if not field or not getattr(field, 'name', ''):
        return None
    try:
        if not field.storage.exists(field.name):
            return None
    except (OSError, ValueError):
        return None
    chunks = []
    with field.open('rb') as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
    return b''.join(chunks)


def _read_drive_bytes(google_file_id: str) -> bytes | None:
    """Bytes for a Drive file id: preview cache first, then a Drive download."""
    if not google_file_id:
        return None
    cached_path = drive_services.get_cached_drive_path(google_file_id)
    if cached_path is not None:
        try:
            return cached_path.read_bytes()
        except OSError:
            pass
    shot = (
        DriveScreenshot.objects.filter(google_file_id=google_file_id)
        .select_related('connection')
        .first()
    )
    if shot is None:
        return None
    return b''.join(drive_services.download_screenshot(shot))


def _drive_object_key_for(image):
    """Object key of a cut's Drive-backed original location, or None."""
    for location in image.locations.all():
        if (
            location.location_type == ImageLocation.ORIGINAL
            and location.storage_account.provider == 'gdrive'
        ):
            return location.object_key
    return None


def _drive_shot_for(image):
    """The Drive screenshot backing a cut's original, or None.

    DB access lives here (caller thread); the download itself is
    :func:`_drive_payload`, safe to run in a worker thread.
    """
    object_key = _drive_object_key_for(image)
    if object_key is None:
        return None
    return (
        DriveScreenshot.objects.filter(google_file_id=object_key)
        .select_related('connection')
        .first()
    )


def _drive_shots_by_object_key(images):
    """Batch-resolve the Drive shots behind many cuts in one query.

    Per-cut lookups here were the export's silent phase: thousands of
    sequential round trips before the first progress event. Locations come
    from the image queryset's prefetch, so this is a single extra query.
    """
    keys = {
        object_key
        for image in images
        if (object_key := _drive_object_key_for(image)) is not None
    }
    if not keys:
        return {}
    return {
        shot.google_file_id: shot
        for shot in DriveScreenshot.objects.filter(
            google_file_id__in=keys
        ).select_related('connection')
    }


def _drive_payload(shot) -> bytes:
    """Bytes for a Drive shot: preview cache first, then download."""
    cached_path = drive_services.get_cached_drive_path(shot.google_file_id)
    if cached_path is not None:
        try:
            return cached_path.read_bytes()
        except OSError:
            pass
    return b''.join(drive_services.download_screenshot(shot))


def _mime_for(image, payload) -> str:
    mime_type = (image.mime_type or '').lower()
    return mime_type if mime_type.startswith('image/') else _sniff_mime(payload)


def _image_payload(image) -> tuple[bytes, str] | None:
    """``(bytes, mime_type)`` for a cut's stored original, or None."""
    payload = _read_local_field(image.original)
    if payload is None:
        shot = _drive_shot_for(image)
        if shot is not None:
            payload = _drive_payload(shot)
    if payload is None:
        return None
    return payload, _mime_for(image, payload)


def _custom_cover_payload(image) -> tuple[bytes, str] | None:
    """``(bytes, fallback_filename)`` for an audio cut's custom cover."""
    payload = _read_local_field(image.custom_cover)
    fallback_name = getattr(image.custom_cover, 'name', '') or ''
    if payload is None and image.custom_cover_drive_file_id:
        payload = _read_drive_bytes(image.custom_cover_drive_file_id)
        shot = DriveScreenshot.objects.filter(
            google_file_id=image.custom_cover_drive_file_id
        ).first()
        if shot is not None:
            fallback_name = shot.filename
    if payload is None:
        return None
    return payload, fallback_name


def _collection_cover_payload(collection) -> tuple[bytes, str, str] | None:
    """``(bytes, mime_type, fallback_filename)`` for an uploaded cover.

    The mime type comes only from sniffing the bytes — never from a file
    extension — so ``mimeType`` in the manifest is honest even when the
    stored cover bytes cannot be decoded (the importer will skip them).
    """
    payload = _read_local_field(collection.cover_file)
    fallback_name = getattr(collection.cover_file, 'name', '') or ''
    if payload is None and collection.cover_drive_file_id:
        payload = _read_drive_bytes(collection.cover_drive_file_id)
        shot = DriveScreenshot.objects.filter(
            google_file_id=collection.cover_drive_file_id
        ).first()
        if shot is not None:
            fallback_name = shot.filename
    if payload is None:
        return None
    return payload, _sniff_mime(payload), fallback_name


def _portable_cover_url(value: str) -> str:
    """External cover URLs only; instance-local/signed paths never bundle."""
    cleaned = _clean_collection_cover_url(value)
    return cleaned


def _file_ref(path_prefix: str, owner_pk, payload: bytes, mime_type: str,
              fallback_name: str = '') -> dict:
    checksum = hashlib.sha256(payload).hexdigest()
    extension = _extension_for(mime_type, fallback_name)
    return {
        'path': f'{path_prefix}{owner_pk}-{checksum[:12]}{extension}',
        'checksum_sha256': checksum,
        'mimeType': mime_type or '',
        'size': len(payload),
    }


def _bundle_spool_events(request, stamp, *, anime_qs, episode_qs, tag_qs,
                         collection_qs, image_qs):
    """Build the bundle ZIP spool, yielding progress events as it goes.

    Events are ``{'stage': 'metadata'|'bundling'|'finalizing',
    'done', 'total'}`` dicts,
    ending with ``{'stage': 'ready', 'token', 'spoolPath', 'filename',
    'bytes'}``. The spool is complete before 'ready' is yielded; on any
    failure (including the consumer going away) the spool is deleted and
    the exception propagates. Consume via :func:`build_bundle_spool` when
    no progress reporting is needed.

    Entries are STORED, not deflated: payloads are already-compressed
    AVIF/WebP/JPEG, so recompressing them burns CPU for ~0 gain while the
    manifest checksums (over the payloads) stay identical either way.
    """
    context = {'request': request}
    warnings: list[str] = []

    # Announce the total before materialising the queryset, then report
    # resolution progress as each cut's bytes are located — this phase used
    # to run silently to completion, so the drawer froze on "Gathering…".
    yield {'stage': 'metadata', 'done': 0, 'total': image_qs.count()}
    images = list(image_qs)
    total = len(images)
    shots_by_key = _drive_shots_by_object_key(images)
    # Resolve where each cut's bytes live on this thread (DB stays here);
    # Drive downloads then run in a small pool ahead of consumption, bounded
    # to a 3-file window so memory stays flat on large archives.
    tasks: list[tuple[str, object]] = []
    resolve_step = max(1, total // 100) if total else 1
    for index, image in enumerate(images):
        exists = False
        if image.original and getattr(image.original, 'name', ''):
            try:
                exists = image.original.storage.exists(image.original.name)
            except (OSError, ValueError):
                exists = False
        if exists:
            tasks.append(('local', image))
        else:
            object_key = _drive_object_key_for(image)
            shot = shots_by_key.get(object_key) if object_key else None
            tasks.append(('drive', shot) if shot is not None else ('none', None))
        if (index + 1) % resolve_step == 0 or index + 1 == total:
            yield {'stage': 'metadata', 'done': index + 1, 'total': total}
    has_drive = any(kind == 'drive' for kind, _ in tasks)
    executor = ThreadPoolExecutor(max_workers=3) if has_drive else None
    futures: dict[int, object] = {}
    submitted = 0

    def _ensure_submitted(upto: int) -> None:
        nonlocal submitted
        if executor is None:
            return
        while submitted < min(upto, total):
            kind, data = tasks[submitted]
            if kind == 'drive':
                futures[submitted] = executor.submit(_drive_payload, data)
            submitted += 1

    def _payload_at(index: int):
        kind, data = tasks[index]
        if kind == 'local':
            payload = _read_local_field(data.original)
            return (payload, _mime_for(data, payload)) if payload is not None else None
        if kind == 'drive':
            # Pop so the completed future (and its payload bytes) is released
            # instead of being retained for the whole export.
            payload = futures.pop(index).result()
            return payload, _mime_for(images[index], payload)
        return None

    spool = tempfile.NamedTemporaryFile(
        prefix='animearchive-bundle-', suffix='.zip', delete=False
    )
    spool_path = spool.name
    try:
        with zipfile.ZipFile(spool, 'w', zipfile.ZIP_STORED) as archive:
            yield {'stage': 'metadata', 'done': total, 'total': total}
            images_data = []
            file_bytes_total = 0
            missing_file_count = 0
            step = max(1, total // 100)
            for index, image in enumerate(images):
                _ensure_submitted(index + 3)
                row = dict(ImageSerializer(image, context=context).data)
                row['thumbUrl'] = ''
                row['thumbGridUrl'] = ''
                row['customCoverUrl'] = ''
                row['originalUrl'] = ''
                ref = None
                try:
                    found = _payload_at(index)
                except Exception:
                    logger.warning(
                        'Bundle export could not read bytes for image %s.',
                        image.pk, exc_info=True,
                    )
                    warnings.append(
                        f'Cut {image.pk} ({image.title or "untitled"}): stored '
                        'bytes could not be read; exported without the file.'
                    )
                    found = None
                if found is not None:
                    payload, mime_type = found
                    ref = _file_ref('files/', image.pk, payload, mime_type,
                                    getattr(image.original, 'name', ''))
                    archive.writestr(ref['path'], payload)
                    file_bytes_total += len(payload)
                else:
                    missing_file_count += 1
                row['file'] = ref
                cover_ref = None
                try:
                    found_cover = _custom_cover_payload(image)
                except Exception:
                    logger.warning(
                        'Bundle export could not read the custom cover for '
                        'cut %s.',
                        image.pk, exc_info=True,
                    )
                    warnings.append(
                        f'Cut {image.pk} ({image.title or "untitled"}): custom '
                        'cover bytes could not be read; exported without the '
                        'cover file.'
                    )
                    found_cover = None
                if found_cover is not None:
                    cover_payload, cover_name = found_cover
                    cover_ref = _file_ref(
                        'files/custom-covers/', image.pk, cover_payload,
                        _sniff_mime(cover_payload), cover_name,
                    )
                    archive.writestr(cover_ref['path'], cover_payload)
                    file_bytes_total += len(cover_payload)
                row['customCoverFile'] = cover_ref
                images_data.append(row)
                if (index + 1) % step == 0 or index + 1 == total:
                    yield {'stage': 'bundling', 'done': index + 1, 'total': total}

            if missing_file_count:
                warnings.append(
                    f'{missing_file_count} cut(s) were exported without image '
                    'files because no stored bytes were readable on this '
                    'instance.'
                )

            yield {'stage': 'finalizing'}
            collections_data = []
            for collection in collection_qs.iterator(chunk_size=200):
                row = dict(CollectionSerializer(collection, context=context).data)
                row['coverUrl'] = _portable_cover_url(collection.cover_url or '')
                if collection.cover_image_id:
                    row['coverImageId'] = str(collection.cover_image_id)
                ref = None
                try:
                    found = _collection_cover_payload(collection)
                except Exception:
                    logger.warning(
                        'Bundle export could not read the cover for '
                        'collection %s.',
                        collection.pk, exc_info=True,
                    )
                    warnings.append(
                        f'Collection "{collection.name}": cover bytes could '
                        'not be read; exported without the cover file.'
                    )
                    found = None
                if found is not None:
                    payload, mime_type, fallback_name = found
                    ref = _file_ref('files/covers/', collection.pk, payload,
                                    mime_type, fallback_name)
                    archive.writestr(ref['path'], payload)
                    file_bytes_total += len(payload)
                row['coverFile'] = ref
                collections_data.append(row)

            manifest = {
                'exportedAt': stamp.isoformat(),
                'format': BUNDLE_FORMAT,
                'version': BUNDLE_VERSION,
                'anime': [
                    {
                        **dict(AnimeSerializer(obj, context=context).data),
                        'coverUrl': _portable_cover_url(obj.cover_url or ''),
                    }
                    for obj in anime_qs.iterator(chunk_size=200)
                ],
                'episodes': [
                    EpisodeSerializer(obj, context=context).data
                    for obj in episode_qs.iterator(chunk_size=200)
                ],
                'tags': [
                    TagSerializer(obj, context=context).data
                    for obj in tag_qs.iterator(chunk_size=200)
                ],
                'collections': collections_data,
                'images': images_data,
                'exportWarnings': warnings,
            }
            archive.writestr(
                MANIFEST_NAME, json.dumps(manifest, default=str).encode('utf-8')
            )
    except BaseException:
        spool.close()
        Path(spool_path).unlink(missing_ok=True)
        raise
    finally:
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)
    spool.close()
    try:
        yield {
            'stage': 'ready',
            'token': Path(spool_path).name,
            'spoolPath': spool_path,
            'filename': f'animearchive-bundle-{stamp:%Y%m%d-%H%M}.zip',
            'bytes': Path(spool_path).stat().st_size,
        }
    except GeneratorExit:
        # Consumer went away before/at ready: nobody will download this
        # spool, so delete it instead of leaking it in the temp directory.
        Path(spool_path).unlink(missing_ok=True)
        raise


def build_bundle_spool(request, stamp, *, anime_qs, episode_qs, tag_qs,
                       collection_qs, image_qs):
    """Write the full bundle ZIP to a temp spool file and return its path.

    The caller streams the spool to the client and deletes it. Metadata rows
    reuse the exact serializers the JSON export uses; only ``coverUrl`` /
    ``thumbnail`` URLs are normalised to their portable values, and cuts
    whose bytes this instance cannot read are exported metadata-only with an
    ``exportWarnings`` entry.
    """
    result = None
    for event in _bundle_spool_events(
        request, stamp, anime_qs=anime_qs, episode_qs=episode_qs, tag_qs=tag_qs,
        collection_qs=collection_qs, image_qs=image_qs,
    ):
        result = event
    return result['spoolPath']


def _bundle_limits() -> tuple[int, int]:
    total_mb = int(getattr(settings, 'ARCHIVE_BUNDLE_MAX_UPLOAD_MB', 512))
    file_mb = int(
        getattr(
            settings,
            'ARCHIVE_BUNDLE_MAX_FILE_MB',
            getattr(settings, 'MAX_UPLOAD_SIZE_MB', 50),
        )
    )
    return total_mb * 1024 * 1024, file_mb * 1024 * 1024


def _safe_entry_path(value) -> str | None:
    """Manifest paths must stay under ``files/`` — the zip-slip guard."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or '\\' in value:
        return None
    parts = PurePosixPath(value).parts
    if not parts or parts[0] != 'files':
        return None
    if any(part in {'', '.', '..'} for part in parts):
        return None
    if ':' in parts[0]:
        return None
    return value


class _EntryTooLarge(Exception):
    """A ZIP entry decompressed past the caller's byte cap mid-stream."""


def _read_entry_capped(archive: zipfile.ZipFile, info, cap: int) -> bytes:
    """Read one entry, aborting as soon as more than ``cap`` bytes decompress.

    ``ZipInfo.file_size`` comes from the archive's central directory and can
    lie, so streaming with a hard cap — not a header check alone — is what
    keeps a crafted entry from expanding unbounded in worker memory.
    """
    chunks = []
    total = 0
    with archive.open(info, 'r') as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > cap:
                raise _EntryTooLarge
            chunks.append(chunk)
    return b''.join(chunks)


def _read_manifest(archive: zipfile.ZipFile) -> dict:
    try:
        info = archive.getinfo(MANIFEST_NAME)
    except KeyError:
        raise ArchiveBundleError(
            'This ZIP is not an AnimeArchive bundle: manifest.json is missing.'
        ) from None
    if info.file_size > MANIFEST_MAX_BYTES:
        raise ArchiveBundleError('The bundle manifest is too large.')
    try:
        raw = _read_entry_capped(archive, info, MANIFEST_MAX_BYTES)
        payload = json.loads(raw.decode('utf-8-sig'))
    except _EntryTooLarge:
        raise ArchiveBundleError('The bundle manifest is too large.') from None
    except (UnicodeDecodeError, json.JSONDecodeError, zipfile.BadZipFile) as exc:
        raise ArchiveBundleError(
            'The bundle manifest is not valid JSON.'
        ) from exc
    if not isinstance(payload, dict):
        raise ArchiveBundleError('The bundle manifest must be a JSON object.')
    if payload.get('format') != BUNDLE_FORMAT:
        raise ArchiveBundleError(
            'This ZIP is not an AnimeArchive full-archive bundle.'
        )
    version = payload.get('version', 1)
    if not isinstance(version, int) or version < 1 or version > BUNDLE_VERSION:
        raise ArchiveBundleError(
            f'Unsupported bundle version {version!r}; this server reads '
            f'version {BUNDLE_VERSION}.'
        )
    return payload


def _manifest_file_refs(manifest: dict) -> list[dict]:
    refs = []
    for section, key in (
        ('images', 'file'), ('images', 'customCoverFile'), ('collections', 'coverFile')
    ):
        rows = manifest.get(section)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get(key), dict):
                refs.append(row[key])
    return refs


def _verified_entry_bytes(archive, ref, *, label, warnings, max_file_bytes):
    """Read one manifest-referenced entry after path/size/checksum checks."""
    path = _safe_entry_path(ref.get('path'))
    if path is None:
        warnings.append(
            f'{label}: manifest file path is missing or unsafe; skipped.'
        )
        return None
    try:
        info = archive.getinfo(path)
    except KeyError:
        warnings.append(f'{label}: bundled file {path} is missing; skipped.')
        return None
    if info.file_size > max_file_bytes:
        warnings.append(
            f'{label}: bundled file exceeds the per-file bundle limit; skipped.'
        )
        return None
    try:
        payload = _read_entry_capped(archive, info, max_file_bytes)
    except _EntryTooLarge:
        warnings.append(
            f'{label}: bundled file exceeds the per-file bundle limit; skipped.'
        )
        return None
    except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
        warnings.append(f'{label}: bundled file could not be read; skipped.')
        logger.warning('Bundle import could not read %s: %s', path, exc)
        return None
    expected_size = ref.get('size')
    if isinstance(expected_size, int) and expected_size != len(payload):
        warnings.append(
            f'{label}: bundled file size does not match the manifest; skipped.'
        )
        return None
    expected_checksum = str(ref.get('checksum_sha256') or '').strip().lower()
    if len(expected_checksum) != 64 or any(
        char not in '0123456789abcdef' for char in expected_checksum
    ):
        warnings.append(
            f'{label}: manifest checksum is invalid; bundled file skipped.'
        )
        return None
    if hashlib.sha256(payload).hexdigest() != expected_checksum:
        warnings.append(
            f'{label}: bundled file checksum does not match the manifest; '
            'skipped.'
        )
        return None
    return payload


def _decode_image(payload, *, label, warnings):
    """Pillow decode-check; returns ``(mime_type, width, height)`` or None."""
    try:
        with PILImage.open(io.BytesIO(payload)) as image:
            image.load()
            image_format = image.format or ''
            width, height = image.size
    except Exception:
        warnings.append(f'{label}: bundled file is not a readable image; skipped.')
        return None
    mime_type = (PILImage.MIME.get(image_format, '') or '').lower()
    if not mime_type.startswith('image/'):
        warnings.append(f'{label}: bundled file is not a readable image; skipped.')
        return None
    return mime_type, width, height


def _has_stored_bytes(image) -> bool:
    if image.original and getattr(image.original, 'name', ''):
        return True
    return image.locations.filter(
        location_type=ImageLocation.ORIGINAL
    ).exists()


class _BundleUpload(io.BytesIO):
    """Minimal uploaded-file shape for ``covers.apply_cover``."""

    def __init__(self, payload: bytes, name: str, content_type: str):
        super().__init__(payload)
        self.name = name
        self.content_type = content_type


def _resolve_import_connection(user, warnings):
    """Decide once where restored bytes go: importer's Drive, local, or skip.

    Mirrors fresh-upload rules: no Drive connection means local storage,
    while a connection that needs re-authentication is never silently
    replaced by anyone else's account — image restore is skipped with one
    clear warning and the metadata import still stands.
    """
    try:
        connection = _drive_connection_for(user)
    except GoogleReauthRequired:
        warnings.append(
            'Google Drive needs reconnecting, so bundled images and covers '
            'were not restored. Reconnect Drive and import the bundle again '
            'to restore them.'
        )
        return 'skip', None
    return ('drive' if connection is not None else 'local'), connection


def import_bundle(zip_fileobj, *, user=None) -> dict:
    """Import a full-archive bundle ZIP; return the metadata result + ``files``.

    Raises ``ArchiveBundleError`` when the file is not a usable bundle and
    ``ArchiveImportError`` (from the metadata importer) when the manifest's
    sections are structurally invalid — both before anything is written.
    Once metadata commits, each file is restored independently: failures are
    collected in ``warnings`` and counted in ``files.failed``.
    """
    max_total_bytes, max_file_bytes = _bundle_limits()
    try:
        zip_fileobj.seek(0)
    except (OSError, ValueError, AttributeError):
        pass
    try:
        archive = zipfile.ZipFile(zip_fileobj)
    except zipfile.BadZipFile as exc:
        raise ArchiveBundleError(
            'The uploaded file is not a readable ZIP archive.'
        ) from exc

    with archive:
        manifest = _read_manifest(archive)

        # Expansion guard over manifest-referenced entries only (unreferenced
        # entries are never read). Checked before any row is written.
        declared_total = 0
        for ref in _manifest_file_refs(manifest):
            path = _safe_entry_path(ref.get('path'))
            if path is None:
                continue
            try:
                declared_total += archive.getinfo(path).file_size
            except KeyError:
                continue
        if declared_total > max_total_bytes:
            raise ArchiveBundleError(
                'This bundle expands beyond the '
                f'{max_total_bytes // (1024 * 1024)} MB bundle limit; '
                'import a smaller archive.'
            )

        result, _anime_map, _episode_map, image_map, collection_map = (
            _run_import(manifest, user=user)
        )
        warnings = result['warnings']
        export_warnings = manifest.get('exportWarnings')
        if isinstance(export_warnings, list):
            for entry in export_warnings:
                if isinstance(entry, str) and entry.strip():
                    warnings.append(f'Export: {entry.strip()}')

        files = {'stored': 0, 'existing': 0, 'failed': 0, 'coversStored': 0}
        result['files'] = files
        image_ref_rows = [
            row for row in (manifest.get('images') or [])
            if isinstance(row, dict) and isinstance(row.get('file'), dict)
        ]

        mode, connection = _resolve_import_connection(user, warnings)
        if mode == 'skip':
            files['failed'] += len(image_ref_rows)
            return result

        drive_broken = False
        for raw in image_ref_rows:
            label = f"Cut {raw.get('title') or raw.get('id') or '(untitled)'}"
            if drive_broken:
                files['failed'] += 1
                continue
            target = image_map.get(str(raw.get('id')))
            if target is None:
                warnings.append(f'{label}: no imported cut matches it; skipped.')
                files['failed'] += 1
                continue
            ref = raw['file']
            if _has_stored_bytes(target):
                manifest_checksum = str(
                    ref.get('checksum_sha256') or ''
                ).strip().lower()
                if not target.checksum_sha256 or (
                    manifest_checksum
                    and target.checksum_sha256.lower() == manifest_checksum
                ):
                    files['existing'] += 1
                    continue
                warnings.append(
                    f'{label}: already has different image bytes; left '
                    'unchanged.'
                )
                files['failed'] += 1
                continue
            payload = _verified_entry_bytes(
                archive, ref, label=label, warnings=warnings,
                max_file_bytes=max_file_bytes,
            )
            if payload is None:
                files['failed'] += 1
                continue
            decoded = _decode_image(payload, label=label, warnings=warnings)
            if decoded is None:
                files['failed'] += 1
                continue
            mime_type, width, height = decoded
            safe_path = _safe_entry_path(ref.get('path')) or 'files/frame.img'
            stored_name = PurePosixPath(safe_path).name
            drive_tags = ','.join(
                str(tag) for tag in (raw.get('tags') or [])
                if isinstance(tag, str)
            )
            try:
                attach_stored_image(
                    target,
                    payload=payload,
                    mime_type=mime_type,
                    extension=_extension_for(mime_type, stored_name),
                    width=width,
                    height=height,
                    stored_name=stored_name,
                    uploader=user,
                    connection=connection,
                    drive_description=str(
                        raw.get('description') or raw.get('notes') or ''
                    ),
                    drive_tags=drive_tags,
                )
            except GoogleReauthRequired:
                drive_broken = True
                files['failed'] += 1
                warnings.append(
                    'Google Drive stopped accepting uploads during the '
                    'import (reconnect needed); remaining bundled images '
                    'were not restored.'
                )
                continue
            except Exception:
                logger.warning(
                    'Bundle import could not store %s.', label, exc_info=True
                )
                warnings.append(f'{label}: image could not be stored; skipped.')
                files['failed'] += 1
                continue
            files['stored'] += 1

        # Custom covers ride along independently of the main file restore:
        # a cut whose main bytes already existed (or were skipped) can still
        # regain its cover. Stored through the same convert+thumbnail path as
        # a fresh upload (importer's Drive when connected, local otherwise).
        custom_cover_drive_warned = False
        for raw in manifest.get('images') or []:
            if not isinstance(raw, dict) or not isinstance(raw.get('customCoverFile'), dict):
                continue
            label = f"Cut {raw.get('title') or raw.get('id') or '(untitled)'}"
            target = image_map.get(str(raw.get('id')))
            if target is None:
                continue
            if drive_broken:
                if not custom_cover_drive_warned:
                    custom_cover_drive_warned = True
                    warnings.append(
                        'Custom covers were not restored because Drive '
                        'stopped accepting uploads during the import.'
                    )
                continue
            payload = _verified_entry_bytes(
                archive, raw['customCoverFile'], label=label,
                warnings=warnings, max_file_bytes=max_file_bytes,
            )
            if payload is None:
                continue
            try:
                set_custom_cover(target, io.BytesIO(payload), uploader=user)
            except GoogleReauthRequired:
                drive_broken = True
                if not custom_cover_drive_warned:
                    custom_cover_drive_warned = True
                    warnings.append(
                        'Custom covers were not restored because Drive '
                        'stopped accepting uploads during the import.'
                    )
                continue
            except Exception:
                logger.warning(
                    'Bundle import could not store custom cover for %s.',
                    label, exc_info=True,
                )
                warnings.append(f'{label}: custom cover could not be stored; skipped.')

        cover_warned = False
        for raw in manifest.get('collections') or []:
            if not isinstance(raw, dict):
                continue
            ref = raw.get('coverFile')
            if not isinstance(ref, dict):
                continue
            label = f"Collection {raw.get('name') or raw.get('id') or '(unnamed)'}"
            target = collection_map.get(str(raw.get('id')))
            if target is None:
                warnings.append(f'{label}: no imported collection matches it; '
                                'cover skipped.')
                continue
            if target.cover_file or target.cover_drive_file_id:
                continue
            if drive_broken:
                if not cover_warned:
                    cover_warned = True
                    warnings.append(
                        'Collection covers were not restored because Drive '
                        'stopped accepting uploads during the import.'
                    )
                continue
            payload = _verified_entry_bytes(
                archive, ref, label=label, warnings=warnings,
                max_file_bytes=max_file_bytes,
            )
            if payload is None:
                continue
            decoded = _decode_image(payload, label=label, warnings=warnings)
            if decoded is None:
                continue
            mime_type, _width, _height = decoded
            safe_path = _safe_entry_path(ref.get('path')) or 'files/covers/cover.img'
            upload = _BundleUpload(
                payload, PurePosixPath(safe_path).name, mime_type
            )
            try:
                apply_cover(target, upload, user)
            except GoogleReauthRequired:
                drive_broken = True
                warnings.append(
                    f'{label}: Drive needs reconnecting; cover not restored.'
                )
                continue
            except Exception:
                logger.warning(
                    'Bundle import could not store the cover for %s.',
                    label, exc_info=True,
                )
                warnings.append(f'{label}: cover could not be stored; skipped.')
                continue
            files['coversStored'] += 1

    return result
