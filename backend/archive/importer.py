"""Metadata-only, idempotent import for AnimeArchive export files.

The importer consumes the JSON document produced by ``GET /api/export/``:
missing rows are created, matching rows are updated in place, and nothing is
ever deleted. A whole import runs inside one database transaction.

Security and storage notes:

* Only text metadata is imported. Image bytes are never fetched, created or
  referenced, and no ``ImageLocation`` rows are created.
* The export's image ``thumbUrl``/``originalUrl`` values are intentionally
  ignored. They can be instance-local ``/media/...`` paths or expiring signed
  Google Drive URLs, and ``Image.thumb_url``/``original_url`` are capped at
  200 characters. Imported cuts therefore keep both fields blank so the UI
  renders its placeholder instead of a broken image.
* Strings are trimmed and truncated to the model field limits, cover URLs must
  be plain http(s) URLs within the field limit, and malformed rows are skipped
  with a warning rather than aborting the import.
"""

from __future__ import annotations

import datetime as dt
from urllib.parse import urlparse

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from archive.models import Anime, Collection, CollectionImage, Episode, Image, Profile, Tag

SECTIONS = ('anime', 'episodes', 'tags', 'collections', 'images')
MAX_POSITIVE_INT = 2_147_483_647


class ArchiveImportError(ValueError):
    """Raised when the payload is not a structurally valid export document."""


def _clean_str(value, max_length: int | None = None) -> str:
    if not isinstance(value, str):
        return ''
    cleaned = value.strip()
    if max_length is not None:
        cleaned = cleaned[:max_length]
    return cleaned


def _clean_url(value, max_length: int = 200) -> str:
    if not isinstance(value, str):
        return ''
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_length:
        return ''
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return ''
    if parsed.scheme.lower() not in {'http', 'https'} or not parsed.netloc:
        return ''
    return cleaned


def _clean_bool(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        if value in (0, 1):
            return bool(value)
        return default
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {'true', '1', 'yes', 'on'}:
            return True
        if lowered in {'false', '0', 'no', 'off'}:
            return False
    return default


def _positive_int(value, default=None, max_value: int = MAX_POSITIVE_INT):
    if isinstance(value, bool):
        return default
    number = None
    if isinstance(value, int):
        number = value
    elif isinstance(value, str):
        text = value.strip()
        if text.isdigit() and len(text.lstrip('0') or '0') <= len(str(max_value)):
            try:
                number = int(text)
            except (ValueError, OverflowError):
                number = None
    if number is None or number <= 0 or number > max_value:
        return default
    return number


def _clean_str_list(value, max_length: int | None = None) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        if max_length is not None:
            cleaned = cleaned[:max_length]
        if cleaned:
            items.append(cleaned)
    return items


def _parse_uploaded_at(value):
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        parsed = parse_datetime(text)
    except ValueError:
        return None
    if parsed is None:
        return None
    if timezone.is_naive(parsed):
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed


def _raw_key(raw: dict):
    value = raw.get('id')
    if value is None:
        return None
    key = str(value).strip()
    return key or None


def _lookup(mapping: dict, value):
    if value is None:
        return None
    key = str(value).strip()
    if not key:
        return None
    return mapping.get(key)


def _resolve_uploader(value) -> User | None:
    public_id = _clean_str(value, 32)
    if not public_id:
        return None
    profile = Profile.objects.select_related('user').filter(public_id=public_id).first()
    return profile.user if profile is not None else None


def _get_or_create_tag(name: str, result: dict) -> Tag:
    tag, created = Tag.objects.get_or_create(name=name)
    if created:
        result['tags']['created'] += 1
    return tag


def _resolve_tags(raw_names, result: dict) -> list[Tag]:
    tags: list[Tag] = []
    seen: set[str] = set()
    for name in _clean_str_list(raw_names, max_length=100):
        if name in seen:
            continue
        seen.add(name)
        tags.append(_get_or_create_tag(name, result))
    return tags


def _import_anime(section: list, result: dict) -> dict[str, Anime]:
    anime_map: dict[str, Anime] = {}
    warnings = result['warnings']
    valid_media_types = {choice[0] for choice in Anime.MEDIA_TYPE_CHOICES}

    for index, raw in enumerate(section):
        if not isinstance(raw, dict):
            warnings.append(f'anime[{index}]: skipped non-object row.')
            continue
        title = _clean_str(raw.get('title'), 255)
        if not title:
            warnings.append(f'anime[{index}]: skipped row without a title.')
            continue

        alt_title = _clean_str(raw.get('altTitle'), 255)
        description = _clean_str(raw.get('description'))
        cover_url = _clean_url(raw.get('coverUrl'))
        favourite = _clean_bool(raw.get('favourite'), False)
        raw_media_type = raw.get('mediaType')
        if isinstance(raw_media_type, str) and raw_media_type in valid_media_types:
            media_type = raw_media_type
        else:
            media_type = Anime.SERIES

        anime = (
            Anime.objects.filter(title__iexact=title).first()
            or Anime.objects.filter(alt_title__iexact=title).first()
        )

        if anime is None:
            anime = Anime.objects.create(
                title=title,
                media_type=media_type,
                alt_title=alt_title,
                description=description,
                cover_url=cover_url,
                favourite=favourite,
            )
            result['anime']['created'] += 1
        else:
            updates = {}
            if 'altTitle' in raw and anime.alt_title != alt_title:
                updates['alt_title'] = alt_title
            if 'description' in raw and anime.description != description:
                updates['description'] = description
            if 'mediaType' in raw and anime.media_type != media_type:
                updates['media_type'] = media_type
            # Never wipe an existing valid cover with a blank export value.
            if cover_url and anime.cover_url != cover_url:
                updates['cover_url'] = cover_url
            if 'favourite' in raw and anime.favourite != favourite:
                updates['favourite'] = favourite
            if updates:
                for field, value in updates.items():
                    setattr(anime, field, value)
                anime.save()
                result['anime']['updated'] += 1

        key = _raw_key(raw)
        if key is not None:
            anime_map[key] = anime

    return anime_map


def _import_episodes(section: list, anime_map: dict, result: dict) -> dict[str, Episode]:
    episode_map: dict[str, Episode] = {}
    warnings = result['warnings']

    for index, raw in enumerate(section):
        if not isinstance(raw, dict):
            warnings.append(f'episodes[{index}]: skipped non-object row.')
            continue
        anime = _lookup(anime_map, raw.get('animeId'))
        if anime is None:
            warnings.append(f'episodes[{index}]: skipped row with unknown animeId.')
            continue
        number = _positive_int(raw.get('number'))
        if number is None:
            warnings.append(f'episodes[{index}]: skipped row without a positive number.')
            continue
        season = _positive_int(raw.get('season'), default=1)
        title = _clean_str(raw.get('title'), 255)

        episode = Episode.objects.filter(
            anime=anime, season=season, number=number
        ).first()
        if episode is None:
            episode = Episode.objects.create(
                anime=anime, season=season, number=number, title=title
            )
            result['episodes']['created'] += 1
        elif 'title' in raw and episode.title != title:
            episode.title = title
            episode.save(update_fields=['title'])
            result['episodes']['updated'] += 1

        key = _raw_key(raw)
        if key is not None:
            episode_map[key] = episode

    return episode_map


def _import_tags(section: list, result: dict) -> dict[str, Tag]:
    tag_map: dict[str, Tag] = {}
    warnings = result['warnings']

    for index, raw in enumerate(section):
        if not isinstance(raw, dict):
            warnings.append(f'tags[{index}]: skipped non-object row.')
            continue
        name = _clean_str(raw.get('name'), 100)
        if not name:
            warnings.append(f'tags[{index}]: skipped row without a name.')
            continue
        tag = _get_or_create_tag(name, result)
        key = _raw_key(raw)
        if key is not None:
            tag_map[key] = tag

    return tag_map


def _import_images(
    section: list,
    anime_map: dict,
    episode_map: dict,
    result: dict,
) -> dict[str, Image]:
    image_map: dict[str, Image] = {}
    warnings = result['warnings']

    for index, raw in enumerate(section):
        if not isinstance(raw, dict):
            warnings.append(f'images[{index}]: skipped non-object row.')
            continue
        anime = _lookup(anime_map, raw.get('animeId'))
        if anime is None:
            warnings.append(f'images[{index}]: skipped row with unknown animeId.')
            continue

        episode = None
        raw_episode_id = raw.get('episodeId')
        if raw_episode_id not in (None, ''):
            mapped = _lookup(episode_map, raw_episode_id)
            if mapped is not None and mapped.anime_id == anime.pk:
                episode = mapped
            else:
                warnings.append(
                    f'images[{index}]: episodeId is not an imported episode of '
                    'this series; cleared.'
                )

        raw_kind = raw.get('kind')
        kind = raw_kind if raw_kind in dict(Image.KIND_CHOICES) else Image.KIND_SCREENSHOT
        if kind == Image.KIND_ARTWORK:
            # Artworks are filed under the series, never under a reel.
            episode = None

        title = _clean_str(raw.get('title'), 255)
        scene_title = _clean_str(raw.get('sceneTitle'), 255)
        notes = _clean_str(raw.get('notes'))
        description = _clean_str(raw.get('description'))
        timecode = _clean_str(raw.get('timecode'), 16)
        characters = _clean_str_list(raw.get('characters'))
        favourite = _clean_bool(raw.get('favourite'), False)
        width = _positive_int(raw.get('width'))
        height = _positive_int(raw.get('height'))
        uploaded_by = _resolve_uploader(raw.get('uploadedBy'))
        uploaded_at = _parse_uploaded_at(raw.get('uploadedAt'))
        tags = _resolve_tags(raw.get('tags'), result)

        raw_key = _raw_key(raw)
        image = None
        if raw_key is not None and raw_key.isdigit() and len(raw_key) <= 18:
            candidate = Image.objects.filter(pk=int(raw_key), anime=anime).first()
            if candidate is not None:
                image = candidate
        if image is None:
            match = {
                'anime': anime,
                'episode': episode,
                'kind': kind,
                'title': title,
                'scene_title': scene_title,
            }
            if uploaded_at is not None:
                match['created_at'] = uploaded_at
            image = Image.objects.filter(**match).order_by('id').first()

        if image is None:
            image = Image(
                anime=anime,
                episode=episode,
                kind=kind,
                title=title,
                scene_title=scene_title,
                notes=notes,
                description=description,
                timecode=timecode,
                characters=characters,
                favourite=favourite,
                width=width,
                height=height,
                uploaded_by=uploaded_by,
                # Export thumbUrl/originalUrl are deliberately ignored.
                original_url='',
                thumb_url='',
            )
            image.save()
            if uploaded_at is not None:
                # created_at is auto_now_add, so queryset.update() is needed.
                Image.objects.filter(pk=image.pk).update(created_at=uploaded_at)
                image.created_at = uploaded_at
            image.tags.set(tags)
            result['images']['created'] += 1
        else:
            changed = False
            simple_fields = {
                'kind': kind,
                'title': title,
                'scene_title': scene_title,
                'notes': notes,
                'description': description,
                'timecode': timecode,
                'characters': characters,
                'favourite': favourite,
                'width': width,
                'height': height,
            }
            for field, value in simple_fields.items():
                if getattr(image, field) != value:
                    setattr(image, field, value)
                    changed = True

            desired_episode_id = episode.pk if episode is not None else None
            if image.episode_id != desired_episode_id:
                image.episode = episode
                changed = True

            desired_uploader_id = uploaded_by.pk if uploaded_by is not None else None
            if image.uploaded_by_id != desired_uploader_id:
                image.uploaded_by = uploaded_by
                changed = True

            if uploaded_at is not None and image.created_at != uploaded_at:
                Image.objects.filter(pk=image.pk).update(created_at=uploaded_at)
                image.created_at = uploaded_at
                changed = True

            current_tag_names = set(image.tags.values_list('name', flat=True))
            desired_tag_names = {tag.name for tag in tags}
            if current_tag_names != desired_tag_names:
                image.tags.set(tags)
                changed = True

            if changed:
                image.save()
                result['images']['updated'] += 1

        if raw_key is not None:
            image_map[raw_key] = image

    return image_map


def _clean_collection_cover_url(value) -> str:
    """Keep external cover URLs only; uploaded cover URLs are instance-local.

    Serializers emit local `/media/...` URLs or signed `/api/drive/files/...`
    previews for uploaded collection covers. Those reference files/expiring
    links that a metadata-only import does not carry, so they are ignored
    instead of becoming broken cover links.
    """
    cleaned = _clean_url(value)
    if not cleaned:
        return ''
    path = urlparse(cleaned).path
    if path.startswith('/media/') or path.startswith('/api/drive/files/'):
        return ''
    return cleaned


def _import_collections(
    section: list,
    image_map: dict,
    result: dict,
    owner: User | None,
) -> dict[str, Collection]:
    collection_map: dict[str, Collection] = {}
    warnings = result['warnings']

    for index, raw in enumerate(section):
        if not isinstance(raw, dict):
            warnings.append(f'collections[{index}]: skipped non-object row.')
            continue
        name = _clean_str(raw.get('name'), 255)
        if not name:
            warnings.append(f'collections[{index}]: skipped row without a name.')
            continue
        description = _clean_str(raw.get('description'))
        cover_url = _clean_collection_cover_url(raw.get('coverUrl'))
        # A full-bundle manifest may reference an archived cut as the cover;
        # JSON exports never carry it (their coverUrl is cleaned above).
        cover_image = _lookup(image_map, raw.get('coverImageId'))
        raw_visibility = raw.get('visibility')
        visibility = (
            raw_visibility
            if isinstance(raw_visibility, str)
            and raw_visibility in {Collection.PRIVATE, Collection.SHARED}
            else None
        )
        if raw_visibility is not None and visibility is None:
            warnings.append(
                f'collections[{index}]: unknown visibility {raw_visibility!r}; '
                'ignored.'
            )

        # Only collections visible to the importer participate: a private shelf
        # owned by someone else must not be matched (or mutated) by name.
        collection = (
            Collection.objects.visible_to(owner)
            .filter(name__iexact=name)
            .order_by('id')
            .first()
        )
        is_new = collection is None
        changed = False
        if is_new:
            create_visibility = visibility or Collection.SHARED
            if create_visibility == Collection.PRIVATE and owner is None:
                warnings.append(
                    f'collections[{index}]: private visibility requires a signed-in '
                    'owner; imported as shared.'
                )
                create_visibility = Collection.SHARED
            collection = Collection.objects.create(
                owner=owner,
                name=name,
                description=description,
                cover_url=cover_url,
                cover_image=cover_image,
                visibility=create_visibility,
            )
            result['collections']['created'] += 1
        else:
            if 'description' in raw and collection.description != description:
                collection.description = description
                changed = True
            if cover_url and collection.cover_url != cover_url:
                collection.cover_url = cover_url
                changed = True
            if cover_image is not None and collection.cover_image_id != cover_image.pk:
                collection.cover_image = cover_image
                changed = True
            if visibility and collection.visibility != visibility:
                can_own = (
                    owner is not None
                    and collection.owner_id in {None, owner.pk}
                )
                if visibility == Collection.PRIVATE and not can_own:
                    warnings.append(
                        f'collections[{index}]: private visibility requires the '
                        'signed-in owner; kept as is.'
                    )
                else:
                    collection.visibility = visibility
                    if visibility == Collection.PRIVATE and collection.owner_id is None:
                        collection.owner = owner
                    changed = True

        raw_screenshot_ids = raw.get('screenshotIds')
        if raw_screenshot_ids is not None and not isinstance(raw_screenshot_ids, list):
            warnings.append(
                f'collections[{index}]: screenshotIds is not a list; ignored.'
            )
            raw_screenshot_ids = []

        added_members = False
        for screenshot_id in raw_screenshot_ids or []:
            image = _lookup(image_map, screenshot_id)
            if image is None:
                warnings.append(
                    f'collections[{index}]: unknown screenshot id '
                    f'{screenshot_id!r}; skipped.'
                )
                continue
            _, created_entry = CollectionImage.objects.get_or_create(
                collection=collection, image=image
            )
            if created_entry:
                added_members = True

        if not is_new and (changed or added_members):
            if changed:
                collection.save()
            else:
                collection.save(update_fields=['updated_at'])
            result['collections']['updated'] += 1

        key = _raw_key(raw)
        if key is not None:
            collection_map[key] = collection

    return collection_map


def _run_import(payload, *, user: User | None = None):
    """Import ``payload`` and return ``(result, anime_map, episode_map, image_map, collection_map)``.

    The maps key export ids to the rows they resolved to. ``import_archive``
    discards them; the full-bundle importer needs them to attach restored
    image bytes and covers to the rows this import created or matched.
    """
    if not isinstance(payload, dict):
        raise ArchiveImportError('The import payload must be a JSON object.')

    for section in SECTIONS:
        if section in payload and not isinstance(payload[section], list):
            raise ArchiveImportError(f'The "{section}" section must be a list.')
    if not any(section in payload for section in SECTIONS):
        raise ArchiveImportError(
            'This file is not an AnimeArchive export: no recognized sections found.'
        )

    result = {
        'anime': {'created': 0, 'updated': 0},
        'episodes': {'created': 0, 'updated': 0},
        'tags': {'created': 0, 'updated': 0},
        'collections': {'created': 0, 'updated': 0},
        'images': {'created': 0, 'updated': 0},
        'warnings': [],
    }
    owner = user

    with transaction.atomic():
        anime_map = _import_anime(payload.get('anime', []), result)
        episode_map = _import_episodes(
            payload.get('episodes', []), anime_map, result
        )
        _import_tags(payload.get('tags', []), result)
        image_map = _import_images(
            payload.get('images', []), anime_map, episode_map, result
        )
        collection_map = _import_collections(
            payload.get('collections', []), image_map, result, owner
        )

    return result, anime_map, episode_map, image_map, collection_map


def import_archive(payload, *, user: User | None = None) -> dict:
    """Import an export document and return per-section created/updated counts.

    Raises ``ArchiveImportError`` when the document is not a usable export
    (non-object, a recognized section that is not a list, or no recognized
    sections at all). Row-level problems are reported in ``warnings``.
    """
    result, *_maps = _run_import(payload, user=user)
    return result
