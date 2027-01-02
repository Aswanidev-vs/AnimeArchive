"""DRF endpoints implementing `ApiClient` from `app/services/api/client.ts`.

Every route here has a corresponding method in the front end's interface;
the data-management routes (bulk delete, wipe, export) back the Settings
page's tools and are the only additions beyond that contract.
"""

import json
import re
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from archive import avatars, covers
from archive.bundle import (
    ArchiveBundleError,
    _bundle_spool_events,
    build_bundle_spool,
    import_bundle,
)
from archive.importer import ArchiveImportError, import_archive
from archive.ingest import (
    clear_custom_cover,
    ingest_image,
    lock_series_name,
    prune_empty_parents,
    remove_image,
    set_custom_cover,
)
from archive.labels import drive_label
from archive.models import Anime, Collection, CollectionImage, Episode, Image, Profile, Tag
from archive.permissions import STAFF_PERMISSIONS
from archive.serializers import (
    AnimeSerializer,
    AnimeWriteSerializer,
    CollectionSerializer,
    CollectionWriteSerializer,
    EpisodeSerializer,
    EpisodeWriteSerializer,
    ImageSerializer,
    ImageUpdateSerializer,
    ImageUploadSerializer,
    MemberProfileSerializer,
    TagSerializer,
)
from gdrive.exceptions import GoogleAPIError, GoogleReauthRequired
from gdrive.models import GoogleDriveConnection
from storage.models import ImageLocation, StorageAccount

# Typed phrase the wipe endpoint requires before deleting the whole archive.
WIPE_CONFIRMATION_PHRASE = 'DELETE ALL CUTS'


def _truthy(value: str | None) -> bool | None:
    if value is None or value == '':
        return None
    return value.strip().lower() in {'1', 'true', 'yes'}


def _authenticated_user(request):
    """The signed-in member making this request, or None when anonymous.

    Attribution and Drive selection need a real ``User`` or ``None`` — never
    Django's ``AnonymousUser`` (which foreign keys reject). DRF already hands
    us ``None`` while ``UNAUTHENTICATED_USER`` is ``None``; normalising here
    keeps that contract explicit even if the global setting changes.
    """
    user = getattr(request, 'user', None)
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    return user


def image_queryset():
    return Image.objects.select_related(
        'anime', 'episode', 'uploaded_by', 'uploaded_by__profile'
    ).prefetch_related('tags', 'locations__storage_account')


def _clean_image_ids(raw_ids):
    """Unique string ids from a non-empty list, preserving order; None if invalid."""
    if not isinstance(raw_ids, list) or not raw_ids:
        return None
    return list(dict.fromkeys(str(item) for item in raw_ids))


def _split_existing_ids(wanted):
    """Return `(existing_ids, missing_ids)` in the order the caller listed them."""
    existing = {
        str(pk)
        for pk in Image.objects.filter(
            pk__in=[item for item in wanted if item.isdigit()]
        ).values_list('pk', flat=True)
    }
    found = [item for item in wanted if item in existing]
    missing = [item for item in wanted if item not in existing]
    return found, missing


def _delete_images(images):
    """Delete each image via `remove_image`, collecting per-cut failures.

    A Drive failure on one cut must not stop the rest: the failing cut's row
    survives (remove_image leaves it intact) and is reported back.
    """
    deleted, failed = [], []
    for image in images:
        image_id = str(image.pk)
        try:
            remove_image(image)
        except (GoogleAPIError, GoogleReauthRequired) as exc:
            failed.append({
                'id': image_id,
                'code': getattr(exc, 'code', 'GOOGLE_ERROR'),
                'message': getattr(exc, 'message', str(exc)),
            })
            continue
        deleted.append(image_id)
    return deleted, failed


def anime_queryset():
    return Anime.objects.select_related('cover_image').annotate(
        annotated_screenshot_count=Count('images', distinct=True),
        annotated_episode_count=Count('episodes', distinct=True),
    )


def episode_queryset():
    # The Count() annotation makes Django drop Meta.ordering, so the reels used
    # to come back in whatever order the aggregate returned (E06, E01, E07);
    # order explicitly so episodes always read E01 → end.
    return (
        Episode.objects.select_related('anime')
        .annotate(annotated_screenshot_count=Count('images'))
        .order_by('season', 'number')
    )


def collection_queryset():
    return Collection.objects.select_related('cover_image').prefetch_related('entries')


class ImageViewSet(viewsets.ModelViewSet):
    """`listScreenshots`, `getScreenshot`, `updateScreenshot`, `deleteScreenshot`,
    `toggleFavourite`, `upload`."""

    parser_classes = [JSONParser, MultiPartParser, FormParser]
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_permissions(self):
        # Wiping the whole archive is an admin-level action; ordinary curation
        # (upload, edit, favourite, delete a cut) only needs a signed-in member.
        if getattr(self, 'action', None) == 'wipe':
            return [permission() for permission in STAFF_PERMISSIONS]
        return super().get_permissions()

    def get_queryset(self):
        queryset = image_queryset()
        params = self.request.query_params

        anime_id = params.get('animeId')
        if anime_id:
            try:
                int(anime_id)
            except (TypeError, ValueError):
                raise ValidationError({'animeId': ['Must be an integer.']})
            queryset = queryset.filter(anime_id=anime_id)

        episode_id = params.get('episodeId')
        if episode_id:
            try:
                int(episode_id)
            except (TypeError, ValueError):
                raise ValidationError({'episodeId': ['Must be an integer.']})
            queryset = queryset.filter(episode_id=episode_id)

        kind = params.get('kind')
        if kind in {Image.KIND_SCREENSHOT, Image.KIND_ARTWORK}:
            queryset = queryset.filter(kind=kind)

        favourite = _truthy(params.get('favourite'))
        if favourite is not None:
            queryset = queryset.filter(favourite=favourite)

        tag = params.get('tag')
        if tag:
            queryset = queryset.filter(tags__name=tag)

        collection_id = params.get('collectionId')
        if collection_id:
            # Private collections are owner-only: filtering by an invisible
            # collection id must not reveal its members.
            visible_collections = (
                Collection.objects.visible_to(_authenticated_user(self.request))
                .filter(pk=collection_id)
                if collection_id.isdigit()
                else Collection.objects.none()
            )
            queryset = queryset.filter(
                collection_entries__collection__in=visible_collections
            )

        if params.get('q'):
            term = params['q']
            queryset = queryset.filter(
                Q(title__icontains=term)
                | Q(scene_title__icontains=term)
                | Q(tags__name__icontains=term)
            )

        media = params.get('media')
        if media in {'video', 'audio', 'image'}:
            queryset = queryset.filter(mime_type__startswith=f'{media}/')

        queryset = queryset.distinct()

        limit = params.get('limit')
        if limit and limit.isdigit() and 'page' not in params:
            queryset = queryset[: int(limit)]

        return queryset

    def get_serializer_class(self):
        if self.action == 'create':
            return ImageUploadSerializer
        if self.action in {'update', 'partial_update'}:
            return ImageUpdateSerializer
        return ImageSerializer

    def list(self, request, *args, **kwargs):
        # Opt-in pagination: without `page` the response stays a plain array
        # for existing consumers (home, recent, series pages, ...). With it,
        # the gallery gets an envelope and slices after filters/distinct;
        # ordering comes from Image.Meta (-created_at, -id), tie-broken by id.
        if 'page' not in request.query_params:
            return super().list(request, *args, **kwargs)
        params = request.query_params
        try:
            page = max(1, int(params.get('page') or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = int(params.get('pageSize') or params.get('page_size') or 60)
        except (TypeError, ValueError):
            page_size = 60
        page_size = min(100, max(1, page_size))
        queryset = self.get_queryset()
        total = queryset.count()
        offset = (page - 1) * page_size
        items = list(queryset[offset:offset + page_size])
        serializer = self.get_serializer(items, many=True)
        return Response({
            'items': serializer.data,
            'total': total,
            'page': page,
            'pageSize': page_size,
            'hasMore': offset + len(items) < total,
        })

    def create(self, request, *args, **kwargs):
        # Validation may create the series/episode; ingest may then fail (bad
        # bytes, reauth, quota, Drive outage). One transaction means a failed
        # upload leaves no empty series/episode shells behind.
        with transaction.atomic():
            serializer = ImageUploadSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            uploaded = ingest_image(
                validated_data=dict(serializer.validated_data),
                uploader=_authenticated_user(request),
            )
            data = ImageSerializer(
                uploaded, context=self.get_serializer_context()
            ).data
        return Response(data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        image = self.get_object()
        serializer = ImageUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        data = dict(serializer.validated_data)
        tag_names = data.pop('tags', None)
        series_name_raw = data.pop('seriesName', None)
        media_type = data.pop('mediaType', None)
        cover_url = (data.pop('cover_url', None) or '').strip()
        season_in = data.pop('season', None)
        episode_number_in = data.pop('episodeNumber', None)
        episode_title_in = data.pop('episodeTitle', None)

        old_anime_id = image.anime_id
        old_episode_id = image.episode_id
        base_episode = image.episode
        explicit_anime = data.pop('anime', None)
        has_episode_key = 'episode' in data
        explicit_episode = data.pop('episode', None) if has_episode_key else None

        if image.kind == Image.KIND_ARTWORK and (
            (has_episode_key and explicit_episode is not None)
            or season_in is not None
            or episode_number_in is not None
            or (isinstance(episode_title_in, str) and episode_title_in.strip() != '')
        ):
            raise ValidationError(
                {'episodeNumber': 'Artworks belong to the series, not an episode.'}
            )

        with transaction.atomic():
            target_anime = explicit_anime or image.anime
            if series_name_raw is not None:
                series_name = series_name_raw.strip()
                if not series_name:
                    raise ValidationError({'seriesName': 'Enter a series name.'})
                lock_series_name(series_name)
                target_anime = (
                    Anime.objects.filter(title__iexact=series_name).first()
                    or Anime.objects.filter(alt_title__iexact=series_name).first()
                )
                if target_anime is None:
                    target_anime = Anime.objects.create(
                        title=series_name,
                        media_type=media_type or Anime.SERIES,
                        cover_url=cover_url or '',
                    )
                elif media_type and target_anime.media_type != media_type:
                    target_anime.media_type = media_type
                    target_anime.save(update_fields=['media_type'])
                if cover_url and not target_anime.cover_url:
                    target_anime.cover_url = cover_url
                    target_anime.save(update_fields=['cover_url'])
            else:
                if media_type and target_anime.media_type != media_type:
                    target_anime.media_type = media_type
                    target_anime.save(update_fields=['media_type'])
                if cover_url and not target_anime.cover_url:
                    target_anime.cover_url = cover_url
                    target_anime.save(update_fields=['cover_url'])

            if explicit_episode is not None and explicit_episode.anime_id != target_anime.pk:
                raise ValidationError(
                    {'episodeId': 'That episode belongs to a different series.'}
                )

            if not has_episode_key:
                if season_in is not None or episode_number_in is not None or target_anime.pk != old_anime_id:
                    season = (
                        season_in
                        if season_in is not None
                        else (base_episode.season if base_episode else 1)
                    )
                    number = (
                        episode_number_in
                        if episode_number_in is not None
                        else (base_episode.number if base_episode else None)
                    )
                    if number is None:
                        if season_in is None and episode_number_in is None:
                            data['episode'] = None
                        else:
                            raise ValidationError(
                                {'episodeNumber': 'Enter an episode number.'}
                            )
                    else:
                        episode, _created = Episode.objects.get_or_create(
                            anime=target_anime,
                            season=season,
                            number=number,
                        )
                        data['episode'] = episode
            else:
                data['episode'] = explicit_episode

            if episode_title_in is not None:
                # No season/episode/anime change: title the cut's current reel.
                resolved_episode = data['episode'] if 'episode' in data else base_episode
                if resolved_episode is not None:
                    resolved_episode.title = episode_title_in.strip()
                    resolved_episode.save(update_fields=['title'])
                    data['episode'] = resolved_episode

            data['anime'] = target_anime
            for field, value in data.items():
                setattr(image, field, value)
            image.save()

            if tag_names is not None:
                image.tags.set(
                    [Tag.objects.get_or_create(name=name.strip())[0] for name in tag_names if name.strip()]
                )
            prune_empty_parents(old_anime_id, old_episode_id)

        return Response(ImageSerializer(image, context=self.get_serializer_context()).data)

    def update(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    def perform_destroy(self, instance):
        remove_image(instance)

    @action(detail=True, methods=['post', 'delete'], url_path='custom-cover')
    def custom_cover(self, request, pk=None):
        """`POST|DELETE /api/screenshots/{id}/custom-cover/` — set or remove
        an audio cut's custom cover (shown everywhere the cut appears;
        removal falls back to the series/AniList artwork)."""
        image = self.get_object()
        if not (image.mime_type or '').startswith('audio/'):
            return Response(
                {'detail': 'Custom covers are for audio cuts.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if request.method == 'DELETE':
            clear_custom_cover(image)
        else:
            upload = request.FILES.get('file')
            if upload is None:
                return Response(
                    {'file': 'Provide a cover image file.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            set_custom_cover(image, upload, uploader=_authenticated_user(request))
        return Response(ImageSerializer(image, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['post'])
    def toggle_favourite(self, request, pk=None):
        image = self.get_object()
        image.favourite = not image.favourite
        image.save(update_fields=['favourite'])
        return Response(ImageSerializer(image, context=self.get_serializer_context()).data)

    @action(detail=False, methods=['post'], url_path='bulk_delete')
    def bulk_delete(self, request):
        """`POST /api/screenshots/bulk_delete/` — delete a list of cuts."""
        # Deduplicate while keeping order: the same cut listed twice must be
        # processed (and reported) once, not deleted twice.
        wanted = _clean_image_ids(request.data.get('imageIds'))
        if wanted is None:
            return Response(
                {'imageIds': 'Provide a non-empty list of screenshot ids.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        images = {str(image.pk): image
                  for image in image_queryset().filter(pk__in=[i for i in wanted if i.isdigit()])}

        deleted, failed = _delete_images(
            [images[i] for i in wanted if i in images]
        )
        for missing in (i for i in wanted if i not in images):
            failed.append({
                'id': missing,
                'code': 'NOT_FOUND',
                'message': 'That cut no longer exists.',
            })
        return Response({'deleted': deleted, 'failed': failed})

    @action(detail=False, methods=['post'], url_path='bulk_favourite')
    def bulk_favourite(self, request):
        """`POST /api/screenshots/bulk_favourite/` — star or unstar a list of cuts.

        Favourite is a flag, not metadata: unlike a tag edit it does not bump
        `updated_at` (matching the single `toggle_favourite` endpoint).
        """
        wanted = _clean_image_ids(request.data.get('imageIds'))
        if wanted is None:
            return Response(
                {'imageIds': 'Provide a non-empty list of screenshot ids.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        favourite = request.data.get('favourite')
        if not isinstance(favourite, bool):
            return Response(
                {'favourite': 'Provide true or false.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        updated, missing = _split_existing_ids(wanted)
        Image.objects.filter(pk__in=[int(item) for item in updated]).update(
            favourite=favourite
        )
        return Response({'updated': updated, 'missing': missing})

    @action(detail=False, methods=['post'], url_path='bulk_tag')
    def bulk_tag(self, request):
        """`POST /api/screenshots/bulk_tag/` — add or remove tags on a list of cuts.

        `mode` defaults to `"add"`. Tags are shared vocabulary: adding creates
        unknown tag names, removing detaches the link but never deletes the
        Tag row itself. A tag edit is metadata, so `updated_at` moves (matching
        a single PATCH).
        """
        wanted = _clean_image_ids(request.data.get('imageIds'))
        if wanted is None:
            return Response(
                {'imageIds': 'Provide a non-empty list of screenshot ids.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        raw_tags = request.data.get('tags')
        if not isinstance(raw_tags, list):
            return Response(
                {'tags': 'Provide a list of tag names.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        names = list(dict.fromkeys(
            str(name).strip() for name in raw_tags if str(name).strip()
        ))
        if not names:
            return Response(
                {'tags': 'Provide at least one tag name.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        too_long = next((name for name in names if len(name) > 100), None)
        if too_long is not None:
            return Response(
                {'tags': f'Tag names must be at most 100 characters: {too_long}'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        mode = request.data.get('mode', 'add')
        if mode not in {'add', 'remove'}:
            return Response(
                {'mode': 'Use "add" or "remove".'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        updated, missing = _split_existing_ids(wanted)
        images = list(Image.objects.filter(pk__in=[int(item) for item in updated]))
        with transaction.atomic():
            if mode == 'add':
                tags = [Tag.objects.get_or_create(name=name)[0] for name in names]
                for image in images:
                    image.tags.add(*tags)
            else:
                tags = list(Tag.objects.filter(name__in=names))
                for image in images:
                    image.tags.remove(*tags)
            Image.objects.filter(pk__in=[int(item) for item in updated]).update(
                updated_at=timezone.now()
            )
        return Response({
            'updated': updated,
            'missing': missing,
            'tags': names,
            'mode': mode,
        })

    @action(detail=False, methods=['post'], url_path='wipe')
    def wipe(self, request):
        """`POST /api/screenshots/wipe/` — delete every cut in the archive.

        Destructive and irreversible (Drive files included), so it requires
        the confirmation phrase to be typed verbatim.
        """
        supplied = request.data.get('confirm')
        if not isinstance(supplied, str) or supplied.strip() != WIPE_CONFIRMATION_PHRASE:
            return Response(
                {'confirm': f'Type "{WIPE_CONFIRMATION_PHRASE}" to confirm.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        deleted, failed = _delete_images(list(image_queryset()))
        return Response({'deleted': len(deleted), 'failed': failed})


class AnimeViewSet(viewsets.ModelViewSet):
    """`listAnime`, `getAnime`, plus manual series creation and editing."""

    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        queryset = anime_queryset()
        if self.action == 'list' and _truthy(self.request.query_params.get('favourite')):
            queryset = queryset.filter(favourite=True)
        return queryset

    def get_serializer_class(self):
        if self.action in {'create', 'update', 'partial_update'}:
            return AnimeWriteSerializer
        return AnimeSerializer

    def create(self, request, *args, **kwargs):
        serializer = AnimeWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        anime = serializer.save()
        fresh = anime_queryset().get(pk=anime.pk)
        return Response(
            AnimeSerializer(fresh, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        anime = self.get_object()
        serializer = AnimeWriteSerializer(anime, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        fresh = anime_queryset().get(pk=anime.pk)
        return Response(AnimeSerializer(fresh, context=self.get_serializer_context()).data)

    def destroy(self, request, *args, **kwargs):
        # Deleting a series removes its cuts (and their Drive/local bytes) the
        # same way deleting each cut individually does. A cut whose Drive bytes
        # cannot be removed keeps the series alive so the deletion can be
        # retried, and the caller hears which cuts failed.
        anime = self.get_object()
        deleted, failed = _delete_images(list(anime.images.all()))
        if failed:
            return Response(
                {
                    'detail': f'{len(failed)} cut(s) could not be deleted.',
                    'deleted': deleted,
                    'failed': failed,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )
        # remove_image prunes the now-empty series itself; this only clears the
        # row when the series had no cuts to begin with.
        Anime.objects.filter(pk=anime.pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get'])
    def episodes(self, request, pk=None):
        """`listEpisodes(animeId)`."""
        anime = self.get_object()
        episodes = episode_queryset().filter(anime=anime)
        return Response(EpisodeSerializer(episodes, many=True).data)


class EpisodeViewSet(viewsets.ModelViewSet):
    """`listEpisodes` / `getEpisode` plus manual episode management.

    Deleting an episode leaves its cuts in the archive with no reel
    (`Image.episode` is SET_NULL).
    """

    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        queryset = episode_queryset()
        anime_id = self.request.query_params.get('animeId')
        if anime_id:
            queryset = queryset.filter(anime_id=anime_id)
        return queryset

    def get_serializer_class(self):
        if self.action in {'create', 'update', 'partial_update'}:
            return EpisodeWriteSerializer
        return EpisodeSerializer

    def create(self, request, *args, **kwargs):
        serializer = EpisodeWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        episode = serializer.save()
        fresh = episode_queryset().get(pk=episode.pk)
        return Response(
            EpisodeSerializer(fresh).data, status=status.HTTP_201_CREATED
        )

    def update(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        episode = self.get_object()
        serializer = EpisodeWriteSerializer(episode, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        fresh = episode_queryset().get(pk=episode.pk)
        return Response(EpisodeSerializer(fresh).data)


class CollectionViewSet(viewsets.ModelViewSet):
    """`listCollections`, `getCollection`, `createCollection`, `updateCollection`,
    `deleteCollection`, `addToCollection`, `removeFromCollection`."""

    parser_classes = [JSONParser, MultiPartParser, FormParser]
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        return collection_queryset().visible_to(_authenticated_user(self.request))

    def get_serializer_class(self):
        if self.action in {'create', 'update', 'partial_update'}:
            return CollectionWriteSerializer
        return CollectionSerializer

    def create(self, request, *args, **kwargs):
        serializer = CollectionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cover = serializer.validated_data.pop('cover', None)
        remove_cover = serializer.validated_data.pop('removeCover', False)
        uploader = _authenticated_user(request)
        if (
            serializer.validated_data.get('visibility') == Collection.PRIVATE
            and uploader is None
        ):
            raise ValidationError(
                {'visibility': 'Sign in to make a collection private.'}
            )
        with transaction.atomic():
            collection = serializer.save(owner=uploader)
            if cover is not None:
                covers.apply_cover(collection, cover, uploader)
            elif remove_cover:
                covers.clear_cover(collection)
            fresh = collection_queryset().get(pk=collection.pk)
        return Response(
            CollectionSerializer(fresh, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        collection = self.get_object()
        serializer = CollectionWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        cover = data.pop('cover', None)
        remove_cover = data.pop('removeCover', False)
        uploader = _authenticated_user(request)
        if data.get('visibility', collection.visibility) == Collection.PRIVATE:
            if uploader is None:
                raise ValidationError(
                    {'visibility': 'Sign in to make a collection private.'}
                )
            if collection.owner_id is not None and collection.owner_id != uploader.pk:
                raise ValidationError(
                    {'visibility': 'Only the owner can make this collection private.'}
                )
            if collection.owner_id is None:
                # An ownerless shared shelf becomes owned by the member who
                # makes it private, so "private" always has an owner.
                data['owner'] = uploader
        with transaction.atomic():
            for field, value in data.items():
                setattr(collection, field, value)
            collection.save()
            if cover is not None:
                covers.apply_cover(collection, cover, uploader)
            elif remove_cover:
                covers.clear_cover(collection)
            fresh = collection_queryset().get(pk=collection.pk)
        return Response(
            CollectionSerializer(fresh, context=self.get_serializer_context()).data
        )

    def perform_destroy(self, instance):
        cover_file_name = instance.cover_file.name if instance.cover_file else ''
        cover_storage = instance.cover_file.storage if instance.cover_file else None
        cover_drive_file_id = instance.cover_drive_file_id or ''
        instance.delete()
        covers.cleanup_cover_assets(
            local_name=cover_file_name,
            drive_file_id=cover_drive_file_id,
            storage=cover_storage,
        )

    @action(detail=True, methods=['post'])
    def add_image(self, request, pk=None):
        collection = self.get_object()
        image = get_object_or_404(Image, pk=request.data.get('imageId'))
        CollectionImage.objects.get_or_create(collection=collection, image=image)
        collection.save(update_fields=['updated_at'])
        # Re-read so the prefetched entries cache reflects the new member.
        fresh = collection_queryset().get(pk=collection.pk)
        return Response(CollectionSerializer(fresh, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['post'])
    def remove_image(self, request, pk=None):
        collection = self.get_object()
        image = get_object_or_404(Image, pk=request.data.get('imageId'))
        CollectionImage.objects.filter(collection=collection, image=image).delete()
        collection.save(update_fields=['updated_at'])
        fresh = collection_queryset().get(pk=collection.pk)
        return Response(CollectionSerializer(fresh, context=self.get_serializer_context()).data)


class TagViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = TagSerializer
    queryset = Tag.objects.all()


class SearchView(APIView):
    """`search(query)` — screenshots, series and collections, capped at 20."""

    RESULT_LIMIT = 20

    def get(self, request):
        term = (request.query_params.get('q') or request.query_params.get('query') or '').strip()
        if not term:
            return Response([])

        results = []

        images = (
            image_queryset()
            .filter(
                Q(title__icontains=term)
                | Q(scene_title__icontains=term)
                | Q(tags__name__icontains=term)
                | Q(characters__icontains=term)
            )
            .distinct()[: self.RESULT_LIMIT]
        )
        for image in images:
            results.append(
                {
                    'type': 'screenshot',
                    'id': str(image.pk),
                    'title': image.title or 'Untitled',
                    'subtitle': image.scene_title,
                    'thumbUrl': ImageSerializer(image, context={'request': request}).data['thumbUrl'],
                }
            )

        for anime in anime_queryset().filter(
            Q(title__icontains=term) | Q(alt_title__icontains=term)
        )[: self.RESULT_LIMIT]:
            results.append(
                {
                    'type': 'anime',
                    'id': str(anime.pk),
                    'title': anime.title,
                    'subtitle': anime.alt_title,
                    'thumbUrl': anime.cover_url,
                }
            )

        visible_collections = Collection.objects.visible_to(_authenticated_user(request))
        for collection in visible_collections.filter(name__icontains=term)[: self.RESULT_LIMIT]:
            results.append(
                {
                    'type': 'collection',
                    'id': str(collection.pk),
                    'title': collection.name,
                    'subtitle': collection.description,
                }
            )

        return Response(results[: self.RESULT_LIMIT])


def _drive_account(connection, accounts):
    by_ref = f'gdrive-connection:{connection.pk}'
    for account in accounts:
        if account.provider == StorageAccount.GDRIVE and account.credentials_reference == by_ref:
            return account
    for account in accounts:
        if account.provider == StorageAccount.GDRIVE and account.owner_id == connection.user_id:
            return account
    for account in accounts:
        if (
            account.provider == StorageAccount.GDRIVE
            and connection.google_email
            and account.account_label == connection.google_email
        ):
            return account
    return None


def storage_summary():
    """Member Drive quotas and archive usage per account.

    When members have Google Drive connections, the storage card reflects the
    two member Drives (their combined Google quota, with archive bytes stored
    in each). The local archive disk is an internal fallback/cache and is only
    reported when no Drive connection exists yet.

    Shared by `GET /api/storage/` and the admin overview endpoint.
    """
    used_by_account = dict(
        ImageLocation.objects.values('storage_account_id')
        .annotate(total=Sum('size_bytes'))
        .values_list('storage_account_id', 'total')
    )
    connections = list(
        GoogleDriveConnection.objects.filter(is_connected=True)
        .select_related('user', 'user__profile')
        .order_by('id')
    )
    if connections:
        accounts = list(
            StorageAccount.objects.filter(provider=StorageAccount.GDRIVE)
        )
        volumes = []
        total_bytes = 0
        used_bytes = 0
        for connection in connections:
            account = _drive_account(connection, accounts)
            used = int(used_by_account.get(account.pk) or 0) if account else 0
            snapshot = connection.storage_snapshots.order_by('-captured_at').first()
            quota = 0
            if snapshot is not None and snapshot.limit_bytes is not None:
                quota = int(snapshot.limit_bytes)
            elif account is not None and account.quota_bytes is not None:
                quota = int(account.quota_bytes)
            total_bytes += quota
            used_bytes += used
            volumes.append(
                {
                    # Never the Google account email: this endpoint is public.
                    'name': drive_label(connection),
                    'usedBytes': used,
                    'totalBytes': quota,
                }
            )
        return {
            'provider': 'Google Drive',
            'connected': any(c.is_connected for c in connections),
            'totalBytes': total_bytes,
            'usedBytes': used_bytes,
            'volumes': volumes,
        }

    accounts = list(
        StorageAccount.objects.exclude(provider=StorageAccount.GDRIVE)
        .order_by('provider', 'account_label')
    )
    if not accounts:
        return {
            'provider': 'Not connected',
            'connected': False,
            'totalBytes': 0,
            'usedBytes': 0,
            'volumes': [],
        }

    # One row per stored object: originals and thumbnails both occupy space.
    volumes = []
    total_bytes = 0
    used_bytes = 0
    for account in accounts:
        used = int(used_by_account.get(account.pk) or 0)
        quota = int(account.quota_bytes or 0)
        total_bytes += quota
        used_bytes += used
        volumes.append(
            {
                'name': account.account_label,
                'usedBytes': used,
                'totalBytes': quota,
            }
        )

    primary = accounts[0]
    return {
        'provider': primary.get_provider_display(),
        'connected': any(a.connection_status == StorageAccount.CONNECTED for a in accounts),
        'totalBytes': total_bytes,
        'usedBytes': used_bytes,
        'volumes': volumes,
    }


class MemberListView(APIView):
    """`listMembers()` — public archive member profiles for the header avatars."""

    permission_classes = [AllowAny]

    def get(self, request):
        profiles = Profile.objects.select_related('user').order_by('pk')
        return Response(
            MemberProfileSerializer(
                profiles, many=True, context={'request': request}
            ).data
        )


def _member_profile(user):
    """Return the caller's existing profile without inventing a member row."""
    return get_object_or_404(Profile.objects.select_related('user'), user=user)


class CurrentProfileView(APIView):
    """`GET/POST/DELETE /api/auth/profile/` — the signed-in member's profile.

    POST uploads a new avatar image (multipart field ``avatar``); DELETE
    removes the avatar. Responses use the same shape as `/api/members/`.
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request):
        profile = _member_profile(request.user)
        return Response(
            MemberProfileSerializer(profile, context={'request': request}).data
        )

    def post(self, request):
        profile = _member_profile(request.user)
        upload = request.FILES.get('avatar')
        if upload is None:
            return Response(
                {'code': 'AVATAR_REQUIRED', 'message': 'Choose an image to upload.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            avatars.apply_avatar(profile, upload)
        except avatars.AvatarError:
            # Static client-safe copy: never echo exception text or traces.
            return Response(
                {
                    'code': 'INVALID_AVATAR',
                    'message': 'Could not use that image. Choose a JPG, PNG, WebP or GIF up to 5 MB.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        profile = _member_profile(request.user)
        return Response(
            MemberProfileSerializer(profile, context={'request': request}).data
        )

    def delete(self, request):
        profile = _member_profile(request.user)
        avatars.clear_avatar(profile)
        return Response(
            MemberProfileSerializer(profile, context={'request': request}).data
        )


class StorageInfoView(APIView):
    """`getStorageInfo()` — member Drive quotas and archive usage per account."""

    permission_classes = STAFF_PERMISSIONS

    def get(self, request):
        return Response(storage_summary())


class ArchiveExportView(APIView):
    """`GET /api/export/` � the archive's metadata as a downloadable JSON file.

    Streamed item by item rather than assembled in memory, so a large archive
    does not have to fit in a worker. Metadata only: no bytes, no provider
    credentials; ids stay internal so the file is a snapshot, not a restore
    point.
    """

    permission_classes = STAFF_PERMISSIONS

    def get(self, request):
        # 'mode', not DRF's reserved 'format' query parameter (used for
        # content negotiation, where 'zip' would 404 before reaching us).
        export_format = (request.query_params.get('mode') or 'json').strip().lower()
        if export_format not in {'json', 'zip'}:
            return Response(
                {'detail': 'Export mode must be "json" or "zip".'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if export_format == 'zip':
            return self._bundle_response(request)
        stamp = timezone.now()
        response = StreamingHttpResponse(
            self._stream(request, stamp),
            content_type='application/json',
        )
        response['Content-Disposition'] = (
            f'attachment; filename="animearchive-export-{stamp:%Y%m%d-%H%M}.json"'
        )
        return response

    def _bundle_response(self, request):
        """`GET /api/export/?mode=zip` -- full bundle ZIP (manifest + files/).

        `&summary=1` returns counts/sizes only, so Settings can warn with
        real numbers before the member downloads every private image.
        """
        summary = (request.query_params.get('summary') or '').strip().lower()
        if summary in {'1', 'true', 'yes'}:
            total = Image.objects.aggregate(total=Sum('file_size'))['total'] or 0
            return Response(
                {
                    'format': 'zip',
                    'images': Image.objects.count(),
                    'totalBytes': int(total),
                }
            )
        stamp = timezone.now()
        try:
            spool_path = build_bundle_spool(
                request,
                stamp,
                anime_qs=anime_queryset(),
                episode_qs=episode_queryset(),
                tag_qs=Tag.objects.all(),
                collection_qs=collection_queryset().visible_to(
                    _authenticated_user(request)
                ),
                image_qs=image_queryset(),
            )
        except Exception:
            return Response(
                {'detail': 'The full archive could not be built.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        def stream_spool():
            try:
                with open(spool_path, 'rb') as handle:
                    while True:
                        chunk = handle.read(1024 * 1024)
                        if not chunk:
                            break
                        yield chunk
            finally:
                Path(spool_path).unlink(missing_ok=True)

        response = StreamingHttpResponse(
            stream_spool(), content_type='application/zip'
        )
        response['Content-Disposition'] = (
            f'attachment; filename="animearchive-bundle-{stamp:%Y%m%d-%H%M}.zip"'
        )
        return response

    def _stream(self, request, stamp):
        context = {'request': request}
        sections = (
            ('anime', AnimeSerializer, anime_queryset()),
            ('episodes', EpisodeSerializer, episode_queryset()),
            ('tags', TagSerializer, Tag.objects.all()),
            (
                'collections',
                CollectionSerializer,
                collection_queryset().visible_to(_authenticated_user(request)),
            ),
            ('images', ImageSerializer, image_queryset()),
        )
        yield '{\n'
        yield f'  "exportedAt": {json.dumps(stamp.isoformat())},\n'
        for index, (name, serializer_class, queryset) in enumerate(sections):
            yield f'  {json.dumps(name)}: ['
            first = True
            for obj in queryset.iterator(chunk_size=200):
                item = serializer_class(obj, context=context).data
                yield ('\n    ' if first else ',\n    ') + json.dumps(item, default=str)
                first = False
            yield '\n  ]'
            yield ',\n' if index < len(sections) - 1 else '\n'
        yield '}\n'


class BundleProgressView(APIView):
    """`GET /api/export/bundle-progress/` — NDJSON live progress while the
    full-archive spool builds, ending with a `ready` event carrying the
    download token for :class:`BundleDownloadView`. The spool is written
    completely before `ready`, so the client can never download a partial
    ZIP; a disconnect deletes the spool via the builder's cleanup."""

    permission_classes = STAFF_PERMISSIONS

    def get(self, request):
        _sweep_stale_spools()

        def events():
            try:
                for event in _bundle_spool_events(
                    request,
                    timezone.now(),
                    anime_qs=anime_queryset(),
                    episode_qs=episode_queryset(),
                    tag_qs=Tag.objects.all(),
                    collection_qs=collection_queryset().visible_to(
                        _authenticated_user(request)
                    ),
                    image_qs=image_queryset(),
                ):
                    public = {k: v for k, v in event.items() if k != 'spoolPath'}
                    yield json.dumps(public) + '\n'
            except Exception:
                yield json.dumps({
                    'stage': 'error',
                    'message': 'The full archive could not be built.',
                }) + '\n'

        response = StreamingHttpResponse(events(), content_type='application/x-ndjson')
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'
        return response


_TOKEN_RE = re.compile(r'animearchive-bundle-[A-Za-z0-9_]+\.zip')
_SPOOL_MAX_AGE_SECONDS = 10 * 60


def _sweep_stale_spools() -> None:
    """Delete bundle spools nobody downloaded (ready sent, client went away
    before the token download). Only files older than the window go, so a
    spool still being built or awaiting download is never touched."""
    cutoff = time.time() - _SPOOL_MAX_AGE_SECONDS
    for path in Path(tempfile.gettempdir()).glob('animearchive-bundle-*'):
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
        except OSError:
            pass


class BundleDownloadView(APIView):
    """`GET /api/export/bundle-download/<token>/` — stream a spool built by
    :class:`BundleProgressView` once, then delete it."""

    permission_classes = STAFF_PERMISSIONS

    def get(self, request, token):
        if not _TOKEN_RE.fullmatch(token or ''):
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        tmpdir = Path(tempfile.gettempdir()).resolve()
        spool_path = (tmpdir / token).resolve()
        if spool_path.parent != tmpdir:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        # Atomically claim the spool: exactly one download wins the rename;
        # concurrent requests with the same token get FileNotFoundError → 404.
        claimed_path = spool_path.with_name(f'{token}.{uuid4().hex}.claimed')
        try:
            spool_path.replace(claimed_path)
            size = claimed_path.stat().st_size
        except OSError:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        def stream_spool():
            try:
                with open(claimed_path, 'rb') as handle:
                    while True:
                        chunk = handle.read(1024 * 1024)
                        if not chunk:
                            break
                        yield chunk
            finally:
                claimed_path.unlink(missing_ok=True)

        response = StreamingHttpResponse(stream_spool(), content_type='application/zip')
        response['Content-Length'] = str(size)
        response['Content-Disposition'] = f'attachment; filename="{token}"'
        return response


class ArchiveImportView(APIView):
    """`POST /api/import/` — metadata-only, idempotent import of an export.

    Accepts the JSON export as a multipart upload in the ``file`` field or as
    a raw ``application/json`` body, and full-archive bundle ZIPs (detected
    by their ``PK`` signature) as multipart uploads. JSON imports never carry
    image bytes (see ``archive.importer``) and commit or roll back as one
    transaction; bundle imports restore metadata the same way, then store
    each verified file into the importing member's own Drive (or local disk)
    with per-file warnings (see ``archive.bundle``).
    """

    parser_classes = [JSONParser, MultiPartParser, FormParser]
    permission_classes = STAFF_PERMISSIONS

    def post(self, request):
        content_type = (request.content_type or '').split(';')[0].strip().lower()
        is_multipart = content_type == 'multipart/form-data' or 'file' in request.FILES
        max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

        if is_multipart:
            error_key = 'file'
            upload = request.FILES.get('file')
            if upload is None:
                return Response(
                    {'file': 'Attach a JSON export file in the "file" field.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                upload.seek(0)
                header = upload.read(4)
                upload.seek(0)
            except (OSError, ValueError, AttributeError):
                header = b''
            if header.startswith(b'PK'):
                bundle_max_mb = int(
                    getattr(settings, 'ARCHIVE_BUNDLE_MAX_UPLOAD_MB', 512)
                )
                if upload.size > bundle_max_mb * 1024 * 1024:
                    return Response(
                        {'file': f'Maximum upload size is {bundle_max_mb} MB.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                try:
                    result = import_bundle(
                        upload, user=_authenticated_user(request)
                    )
                except ArchiveBundleError:
                    return Response(
                        {'file': 'This file is not a readable AnimeArchive bundle.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                except ArchiveImportError:
                    return Response(
                        {'detail': 'The bundle manifest is not a valid AnimeArchive export.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                except OSError:
                    return Response(
                        {'file': 'The export file could not be read.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                return Response(result, status=status.HTTP_200_OK)
            if upload.size > max_bytes:
                return Response(
                    {'file': f'Maximum upload size is {settings.MAX_UPLOAD_SIZE_MB} MB.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                raw_bytes = upload.read()
            except OSError:
                return Response(
                    {'file': 'The export file could not be read.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            error_key = 'detail'
            raw_bytes = request.body
            if len(raw_bytes) > max_bytes:
                return Response(
                    {'detail': f'Maximum upload size is {settings.MAX_UPLOAD_SIZE_MB} MB.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            text = raw_bytes.decode('utf-8-sig')
        except UnicodeDecodeError:
            return Response(
                {error_key: 'The export must be UTF-8 JSON.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return Response(
                {error_key: 'The import content is not valid JSON.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            result = import_archive(payload, user=_authenticated_user(request))
        except ArchiveImportError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result, status=status.HTTP_200_OK)
