"""Serializers that speak the front end's contract verbatim.

`app/services/api/types.ts` is the source of truth: camelCase keys, ids as
strings, and every optional field still present so the TypeScript interfaces
type-check without a translation layer on the client.
"""

import json

from django.contrib.auth.models import User
from django.conf import settings
from django.db import transaction
from rest_framework import serializers

from archive.ingest import lock_series_name
from archive.media_access import build_media_path
from archive.models import Anime, Collection, Episode, Image, Profile, Tag
from gdrive.services import build_drive_preview_path
from storage.models import ImageLocation, StorageAccount

# Every write serializer that carries a cover URL stores it in
# `Anime.cover_url`, so validation must match the column's own limit.
ANIME_COVER_URL_MAX_LENGTH = Anime._meta.get_field('cover_url').max_length


def public_user_id(user: User | None) -> str:
    if user is None:
        return ''
    profile = getattr(user, 'profile', None)
    return profile.public_id if profile else str(user.pk)


def existing_file_url(field, request=None) -> str:
    """Absolute signed URL for a local storage field only when its file exists.

    Metadata lives in shared Neon while MEDIA_ROOT is per-instance, so a
    thumbnail/original written by another member's machine (or a deleted
    volume) can be missing here; callers fall back instead of emitting a URL
    that renders as a broken image. The URL carries an expiring signature
    because `/media/` only serves signed links (see `archive.media_access`).
    """
    if not field or not field.name:
        return ''
    try:
        if not field.storage.exists(field.name):
            return ''
    except (OSError, ValueError):
        return ''
    url = build_media_path(field.name)
    return request.build_absolute_uri(url) if request else url


class JSONOrListField(serializers.Field):
    """Accepts `["a","b"]`, a JSON-encoded array, or repeated form fields."""

    def to_internal_value(self, data):
        if isinstance(data, str):
            raw = data.strip()
            if not raw:
                return []
            if raw.startswith('['):
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError:
                    return [raw]
                if isinstance(parsed, list):
                    return [str(item) for item in parsed]
                return [str(parsed)]
            return [raw]
        if isinstance(data, (list, tuple)):
            return [str(item) for item in data]
        raise serializers.ValidationError('Expected a list or a JSON array string.')

    def to_representation(self, value):
        return list(value or [])


class UserSerializer(serializers.ModelSerializer):
    id = serializers.SerializerMethodField()
    name = serializers.SerializerMethodField()
    avatarUrl = serializers.SerializerMethodField()
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'name', 'avatarUrl', 'role']

    def get_id(self, obj):
        return public_user_id(obj)

    def get_name(self, obj):
        return obj.get_full_name() or obj.username

    def get_avatarUrl(self, obj):
        profile = getattr(obj, 'profile', None)
        if not profile:
            return ''
        return existing_file_url(profile.avatar, self.context.get('request')) or profile.avatar_url

    def get_role(self, obj):
        profile = getattr(obj, 'profile', None)
        return profile.role if profile else 'collaborator'


class MemberProfileSerializer(serializers.ModelSerializer):
    """Public collaborator/profile card: never exposes email or credentials."""

    id = serializers.CharField(source='public_id', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    name = serializers.SerializerMethodField()
    avatarUrl = serializers.SerializerMethodField()
    role = serializers.CharField(read_only=True)

    class Meta:
        model = Profile
        fields = ['id', 'username', 'name', 'avatarUrl', 'role']

    def get_name(self, obj):
        return obj.display_name

    def get_avatarUrl(self, obj):
        return existing_file_url(obj.avatar, self.context.get('request')) or obj.avatar_url


class TagSerializer(serializers.ModelSerializer):
    id = serializers.SerializerMethodField()

    class Meta:
        model = Tag
        fields = ['id', 'name']

    def get_id(self, obj):
        return str(obj.pk)


class AnimeSerializer(serializers.ModelSerializer):
    id = serializers.SerializerMethodField()
    altTitle = serializers.CharField(source='alt_title', allow_blank=True)
    mediaType = serializers.CharField(source='media_type')
    description = serializers.CharField(allow_blank=True)
    coverUrl = serializers.SerializerMethodField()
    screenshotCount = serializers.SerializerMethodField()
    episodeCount = serializers.SerializerMethodField()
    updatedAt = serializers.DateTimeField(source='updated_at')
    createdAt = serializers.DateTimeField(source='created_at')

    class Meta:
        model = Anime
        fields = [
            'id', 'title', 'altTitle', 'mediaType', 'description', 'coverUrl',
            'screenshotCount', 'episodeCount', 'favourite', 'updatedAt', 'createdAt',
        ]

    def get_id(self, obj):
        return str(obj.pk)

    def get_coverUrl(self, obj):
        if obj.cover_image is not None:
            request = self.context.get('request')
            url = existing_file_url(obj.cover_image.thumbnail, request)
            if url:
                return url
            fallback = ImageSerializer(obj.cover_image, context=self.context).data.get('thumbUrl', '')
            if fallback:
                return fallback
        return obj.cover_url or ''

    def get_screenshotCount(self, obj):
        annotated = getattr(obj, 'annotated_screenshot_count', None)
        return annotated if annotated is not None else obj.images.count()

    def get_episodeCount(self, obj):
        annotated = getattr(obj, 'annotated_episode_count', None)
        return annotated if annotated is not None else obj.episodes.count()


class EpisodeSerializer(serializers.ModelSerializer):
    id = serializers.SerializerMethodField()
    animeId = serializers.SerializerMethodField()
    number = serializers.IntegerField()
    title = serializers.CharField(allow_blank=True)
    airDate = serializers.DateField(source='air_date', allow_null=True)
    screenshotCount = serializers.SerializerMethodField()

    class Meta:
        model = Episode
        fields = ['id', 'animeId', 'number', 'title', 'season', 'airDate', 'screenshotCount']

    def get_id(self, obj):
        return str(obj.pk)

    def get_animeId(self, obj):
        return str(obj.anime_id)

    def get_screenshotCount(self, obj):
        annotated = getattr(obj, 'annotated_screenshot_count', None)
        return annotated if annotated is not None else obj.images.count()


class AnimeWriteSerializer(serializers.ModelSerializer):
    """Write side of `/api/anime/` — manual series creation and editing."""

    altTitle = serializers.CharField(
        source='alt_title', required=False, allow_blank=True, max_length=255
    )
    mediaType = serializers.ChoiceField(
        source='media_type', choices=Anime.MEDIA_TYPE_CHOICES, required=False
    )
    description = serializers.CharField(required=False, allow_blank=True)
    coverUrl = serializers.URLField(
        source='cover_url', required=False, allow_blank=True, max_length=ANIME_COVER_URL_MAX_LENGTH
    )
    coverImageId = serializers.PrimaryKeyRelatedField(
        source='cover_image', queryset=Image.objects.all(), required=False, allow_null=True
    )

    class Meta:
        model = Anime
        fields = [
            'title', 'altTitle', 'mediaType', 'description',
            'coverUrl', 'coverImageId', 'favourite',
        ]

    def validate_title(self, value):
        title = value.strip()
        if not title:
            raise serializers.ValidationError('A series needs a title.')
        existing = Anime.objects.filter(title__iexact=title)
        if self.instance is not None:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise serializers.ValidationError('A series with this title already exists.')
        return title


class EpisodeWriteSerializer(serializers.ModelSerializer):
    """Write side of `/api/episodes/` — manual episode management."""

    animeId = serializers.PrimaryKeyRelatedField(source='anime', queryset=Anime.objects.all())
    title = serializers.CharField(required=False, allow_blank=True, max_length=255)
    season = serializers.IntegerField(required=False, min_value=1)
    number = serializers.IntegerField(min_value=1)
    airDate = serializers.DateField(source='air_date', required=False, allow_null=True)

    class Meta:
        model = Episode
        fields = ['animeId', 'season', 'number', 'title', 'airDate']
        # Uniqueness (series, season, number) is validated in `validate()` so
        # the error lands on the `number` field and optional season defaults
        # still work on create.
        validators = []

    def validate(self, attrs):
        anime = attrs.get('anime', getattr(self.instance, 'anime', None))
        if self.instance is not None and 'anime' in attrs:
            if attrs['anime'] != self.instance.anime:
                raise serializers.ValidationError(
                    {'animeId': 'An episode cannot move to another series.'}
                )
        season = attrs.get('season', getattr(self.instance, 'season', 1))
        number = attrs.get('number', getattr(self.instance, 'number', None))
        if anime is not None and number is not None:
            duplicate = Episode.objects.filter(
                anime=anime, season=season, number=number
            )
            if self.instance is not None:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                raise serializers.ValidationError(
                    {'number': f'Season {season} already has an episode {number}.'}
                )
        return attrs


class ImageSerializer(serializers.ModelSerializer):
    """The front end's `Screenshot`."""

    id = serializers.SerializerMethodField()
    animeId = serializers.SerializerMethodField()
    episodeId = serializers.SerializerMethodField()
    season = serializers.SerializerMethodField()
    episodeNumber = serializers.SerializerMethodField()
    episodeTitle = serializers.SerializerMethodField()
    title = serializers.CharField(allow_blank=True)
    sceneTitle = serializers.CharField(source='scene_title', allow_blank=True)
    characters = JSONOrListField()
    tags = serializers.SerializerMethodField()
    notes = serializers.CharField(allow_blank=True)
    description = serializers.CharField(allow_blank=True)
    timecode = serializers.CharField(allow_blank=True)
    storage = serializers.SerializerMethodField()
    thumbUrl = serializers.SerializerMethodField()
    thumbGridUrl = serializers.SerializerMethodField()
    customCoverUrl = serializers.SerializerMethodField()
    originalUrl = serializers.SerializerMethodField()
    uploadedBy = serializers.SerializerMethodField()
    uploadedByName = serializers.SerializerMethodField()
    uploadedAt = serializers.DateTimeField(source='created_at')
    updatedAt = serializers.DateTimeField(source='updated_at', read_only=True)
    viewedAt = serializers.DateTimeField(source='viewed_at', allow_null=True)
    mimeType = serializers.CharField(source='mime_type', read_only=True)
    fileSize = serializers.IntegerField(source='file_size', allow_null=True, read_only=True)
    durationSeconds = serializers.FloatField(source='duration_seconds', allow_null=True, read_only=True)

    class Meta:
        model = Image
        fields = [
            'id', 'kind', 'animeId', 'episodeId', 'season', 'episodeNumber', 'episodeTitle',
            'title', 'sceneTitle', 'characters', 'tags', 'notes', 'description', 'timecode',
            'storage', 'thumbUrl', 'thumbGridUrl', 'customCoverUrl', 'originalUrl', 'favourite', 'uploadedBy',
            'uploadedByName', 'uploadedAt', 'updatedAt', 'viewedAt', 'width',
            'height', 'mimeType', 'fileSize', 'durationSeconds',
        ]

    def get_storage(self, obj):
        """Where the bytes live: 'drive' when a Drive location backs the cut.

        The UI needs this to describe deletion honestly — a local cut has no
        Drive file to remove.
        """
        for location in obj.locations.all():
            if location.storage_account.provider == StorageAccount.GDRIVE:
                return 'drive'
        return 'local'

    def get_id(self, obj):
        return str(obj.pk)

    def get_animeId(self, obj):
        return str(obj.anime_id)

    def get_episodeId(self, obj):
        return str(obj.episode_id) if obj.episode_id else None

    def get_season(self, obj):
        return obj.episode.season if obj.episode_id and obj.episode else None

    def get_episodeNumber(self, obj):
        return obj.episode.number if obj.episode_id and obj.episode else None

    def get_episodeTitle(self, obj):
        return obj.episode.title if obj.episode_id and obj.episode else ''

    def get_tags(self, obj):
        # Prefetched by the viewset; falls back to a query for ad-hoc use.
        return [tag.name for tag in obj.tags.all()]

    def _file_url(self, field):
        return existing_file_url(field, self.context.get('request'))

    def _drive_preview_url(self, obj, location_type):
        """Signed preview URL for Drive-backed frames (see gdrive preview view)."""
        locations = [
            location
            for location in obj.locations.all()
            if location.location_type == location_type
            and location.storage_account.provider == StorageAccount.GDRIVE
        ]
        if not locations:
            return ''
        location = max(locations, key=lambda item: item.created_at)
        path = build_drive_preview_path(location.object_key)
        request = self.context.get('request')
        return request.build_absolute_uri(path) if request else path

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._custom_cover_url_cache = {}

    def _resolve_custom_cover_url(self, obj):
        """Servable URL for an audio cut's custom cover, or '' when absent.

        Local files win on this instance; the derived thumbnail is valid even
        when the canonical local original is missing, and the canonical original
        covers a missing thumbnail. Drive-backed covers fall back to a signed
        preview URL so the uploaded cover follows the cut everywhere and every
        instance, with the normal frame/series chain used only when the cover is
        truly gone.
        """
        local_thumb = (
            self._file_url(obj.custom_cover_thumbnail)
            if obj.custom_cover_thumbnail
            else ''
        )
        local_cover = self._file_url(obj.custom_cover) if obj.custom_cover else ''
        if local_cover:
            return local_thumb or local_cover
        if local_thumb:
            return local_thumb

        drive_file_id = getattr(obj, 'custom_cover_drive_file_id', '') or ''
        if drive_file_id:
            from gdrive.models import Screenshot as DriveScreenshot

            # A Drive-backed cover is only servable while its Screenshot row is
            # available. Preserve the stored pointer when the row is missing or
            # marked missing so a later sync can restore it, but fall through
            # to the regular thumbnail chain meanwhile instead of a broken URL.
            if DriveScreenshot.objects.filter(
                google_file_id=drive_file_id,
                status=DriveScreenshot.AVAILABLE,
            ).exists():
                path = build_drive_preview_path(drive_file_id)
                request = self.context.get('request')
                return request.build_absolute_uri(path) if request else path
        return ''

    def _custom_cover_url(self, obj):
        # Each list row resolves its cover for thumbUrl, thumbGridUrl, and
        # customCoverUrl; cache per object so storage and Drive checks run once.
        key = obj.pk if obj.pk is not None else id(obj)
        if key not in self._custom_cover_url_cache:
            self._custom_cover_url_cache[key] = self._resolve_custom_cover_url(obj)
        return self._custom_cover_url_cache[key]

    def get_thumbUrl(self, obj):
        # Audio cuts may carry a member-supplied custom cover; prefer it over
        # the frame thumbnail so the cover shows everywhere the cut appears.
        custom_cover = self._custom_cover_url(obj)
        if custom_cover:
            return custom_cover
        # Prefer the local derived thumbnail when it exists on this instance;
        # otherwise fall back to the original (local or signed Drive preview).
        return (
            self._file_url(obj.thumbnail)
            or self._file_url(obj.original)
            or self._drive_preview_url(obj, ImageLocation.ORIGINAL)
            or self._drive_preview_url(obj, ImageLocation.THUMBNAIL)
            or obj.thumb_url
            or ''
        )

    def get_thumbGridUrl(self, obj):
        # Audio cuts may carry a member-supplied custom cover; prefer it over
        # the frame thumbnail so cards everywhere show the chosen cover.
        custom_cover = self._custom_cover_url(obj)
        if custom_cover:
            return custom_cover
        # Smaller derived thumbnail for gallery cards; falls back to the
        # full thumbnail so older rows keep working.
        return (
            self._file_url(obj.thumbnail_grid)
            or self._file_url(obj.thumbnail)
            or self._file_url(obj.original)
            or self._drive_preview_url(obj, ImageLocation.ORIGINAL)
            or self._drive_preview_url(obj, ImageLocation.THUMBNAIL)
            or obj.thumb_url
            or ''
        )

    def get_customCoverUrl(self, obj):
        return self._custom_cover_url(obj)

    def get_originalUrl(self, obj):
        return (
            self._file_url(obj.original)
            or self._drive_preview_url(obj, ImageLocation.ORIGINAL)
            or obj.original_url
            or ''
        )

    def get_uploadedBy(self, obj):
        return public_user_id(obj.uploaded_by)

    def get_uploadedByName(self, obj):
        """Readable uploader name for explorer columns; '' when unattributed."""
        user = obj.uploaded_by
        return user.username if user else ''


class CollectionSerializer(serializers.ModelSerializer):
    id = serializers.SerializerMethodField()
    description = serializers.CharField(allow_blank=True)
    coverUrl = serializers.SerializerMethodField()
    screenshotIds = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source='created_at')
    updatedAt = serializers.DateTimeField(source='updated_at')

    class Meta:
        model = Collection
        fields = [
            'id', 'name', 'description', 'coverUrl', 'screenshotIds',
            'visibility', 'createdAt', 'updatedAt',
        ]

    def get_id(self, obj):
        return str(obj.pk)

    def get_coverUrl(self, obj):
        request = self.context.get('request')
        if obj.cover_drive_file_id:
            from gdrive.models import Screenshot as DriveScreenshot

            # A Drive-backed cover is only servable while its Screenshot row is
            # still available. Rows can become unavailable (full Drive sync
            # marking a file missing, disconnect, manual cleanup) while
            # ``cover_drive_file_id`` still points at the old id -- emitting
            # that signed URL would render a broken image. Fall through to
            # the next cover source for now, but keep the stored pointer:
            # a repaired sync can make the row available again.
            if DriveScreenshot.objects.filter(
                google_file_id=obj.cover_drive_file_id, status='available'
            ).exists():
                path = build_drive_preview_path(obj.cover_drive_file_id)
                return request.build_absolute_uri(path) if request else path
        local_url = existing_file_url(obj.cover_file, request)
        if local_url:
            return local_url
        if obj.cover_image is not None:
            url = existing_file_url(obj.cover_image.thumbnail, request)
            if url:
                return url
            fallback = ImageSerializer(obj.cover_image, context=self.context).data.get('thumbUrl', '')
            if fallback:
                return fallback
        return obj.cover_url or ''

    def get_screenshotIds(self, obj):
        return [str(entry.image_id) for entry in obj.entries.all()]


class CollectionWriteSerializer(serializers.ModelSerializer):
    description = serializers.CharField(allow_blank=True, required=False, default='')
    coverUrl = serializers.URLField(source='cover_url', required=False, allow_blank=True)
    cover = serializers.FileField(write_only=True, required=False)
    removeCover = serializers.BooleanField(write_only=True, required=False)

    class Meta:
        model = Collection
        fields = ['name', 'description', 'coverUrl', 'cover', 'removeCover', 'visibility']

    def validate_name(self, value):
        if not value.strip():
            raise serializers.ValidationError('A collection needs a name.')
        return value.strip()


class ImageUpdateSerializer(serializers.Serializer):
    """Write side of `PATCH /api/screenshots/{id}/` — metadata only, no bytes."""

    title = serializers.CharField(required=False, allow_blank=True)
    sceneTitle = serializers.CharField(
        source='scene_title', required=False, allow_blank=True
    )
    notes = serializers.CharField(required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True)
    timecode = serializers.CharField(required=False, allow_blank=True)
    characters = JSONOrListField(required=False)
    tags = JSONOrListField(required=False)
    favourite = serializers.BooleanField(required=False)
    animeId = serializers.PrimaryKeyRelatedField(
        source='anime', queryset=Anime.objects.all(), required=False
    )
    episodeId = serializers.PrimaryKeyRelatedField(
        source='episode', queryset=Episode.objects.all(), required=False, allow_null=True
    )
    seriesName = serializers.CharField(
        required=False, allow_blank=True, write_only=True, max_length=255
    )
    mediaType = serializers.ChoiceField(
        choices=Anime.MEDIA_TYPE_CHOICES, required=False, write_only=True
    )
    coverUrl = serializers.URLField(
        source='cover_url', required=False, allow_blank=True, write_only=True,
        max_length=ANIME_COVER_URL_MAX_LENGTH,
    )
    season = serializers.IntegerField(required=False, min_value=1)
    episodeNumber = serializers.IntegerField(required=False, min_value=1, write_only=True)
    episodeTitle = serializers.CharField(
        required=False, allow_blank=True, write_only=True, max_length=255
    )

    def validate(self, attrs):
        anime = attrs.get('anime')
        episode = attrs.get('episode')
        if anime is not None and episode is not None and episode.anime_id != anime.pk:
            raise serializers.ValidationError(
                {'episodeId': 'That episode belongs to a different series.'}
            )
        return attrs


class ImageUploadSerializer(serializers.Serializer):
    """Write side of `POST /api/screenshots/` — multipart with a file."""

    original = serializers.FileField(required=False)
    cover = serializers.FileField(required=False, write_only=True)
    kind = serializers.ChoiceField(
        choices=Image.KIND_CHOICES, required=False, default=Image.KIND_SCREENSHOT
    )
    animeId = serializers.PrimaryKeyRelatedField(
        source='anime', queryset=Anime.objects.all(), required=False, allow_null=True
    )
    # The upload form lets a member type the series; an unknown name creates
    # one so it turns up in the dropdown for the next upload.
    seriesName = serializers.CharField(required=False, allow_blank=True, write_only=True)
    mediaType = serializers.ChoiceField(
        choices=Anime.MEDIA_TYPE_CHOICES, required=False, write_only=True,
    )
    coverUrl = serializers.URLField(
        source='cover_url', required=False, allow_blank=True, write_only=True,
        max_length=ANIME_COVER_URL_MAX_LENGTH,
    )
    episodeId = serializers.PrimaryKeyRelatedField(
        source='episode', queryset=Episode.objects.all(), required=False, allow_null=True
    )
    season = serializers.IntegerField(required=False, min_value=1, default=1)
    episodeNumber = serializers.IntegerField(required=False, allow_null=True, write_only=True)
    episodeTitle = serializers.CharField(
        required=False, allow_blank=True, write_only=True, max_length=255, default=''
    )
    title = serializers.CharField(required=False, allow_blank=True, default='')
    sceneTitle = serializers.CharField(
        source='scene_title', required=False, allow_blank=True, default=''
    )
    notes = serializers.CharField(required=False, allow_blank=True, default='')
    description = serializers.CharField(required=False, allow_blank=True, default='')
    timecode = serializers.CharField(required=False, allow_blank=True, default='')
    characters = JSONOrListField(required=False, default=list)
    tags = JSONOrListField(required=False, default=list)
    # Media uploads (video/audio) arrive already transcoded by the browser;
    # the poster is a client-extracted still frame used for thumbnails.
    poster = serializers.ImageField(required=False, write_only=True)
    durationSeconds = serializers.FloatField(
        source='duration_seconds', required=False, allow_null=True, write_only=True, min_value=0
    )
    width = serializers.IntegerField(required=False, allow_null=True, write_only=True, min_value=0)
    height = serializers.IntegerField(required=False, allow_null=True, write_only=True, min_value=0)

    def validate_original(self, value):
        max_upload_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if value.size > max_upload_bytes:
            raise serializers.ValidationError(
                f'Maximum upload size is {settings.MAX_UPLOAD_SIZE_MB} MB.'
            )
        return value

    def validate(self, attrs):
        anime = attrs.get('anime')
        media_type = attrs.pop('mediaType', None)
        series_name = (attrs.pop('seriesName', '') or '').strip()
        cover_url = (attrs.pop('cover_url', '') or '').strip()
        season = attrs.pop('season', 1) or 1
        episode = attrs.get('episode')
        episode_number = attrs.pop('episodeNumber', None)
        episode_title = (attrs.pop('episodeTitle', '') or '').strip()
        kind = attrs.get('kind', Image.KIND_SCREENSHOT)

        if kind == Image.KIND_ARTWORK:
            # Artworks belong to the series, not a reel: discard any episode
            # fields so an Episode is never created or titled for them.
            attrs.pop('episode', None)
            attrs['episode'] = None
            episode = None
            episode_number = None
            episode_title = ''

        with transaction.atomic():
            if anime is None:
                if not series_name:
                    raise serializers.ValidationError(
                        {'seriesName': 'Enter a series name.'}
                    )
                lock_series_name(series_name)
                anime = (
                    Anime.objects.filter(title__iexact=series_name).first()
                    or Anime.objects.filter(alt_title__iexact=series_name).first()
                )
                if anime is None:
                    anime = Anime.objects.create(
                        title=series_name,
                        media_type=media_type or Anime.SERIES,
                        cover_url=cover_url,
                    )
                elif cover_url and not anime.cover_url:
                    anime.cover_url = cover_url
                    anime.save(update_fields=['cover_url'])
                attrs['anime'] = anime
            elif cover_url and not anime.cover_url:
                anime.cover_url = cover_url
                anime.save(update_fields=['cover_url'])

            if episode is not None and episode.anime_id != anime.pk:
                raise serializers.ValidationError(
                    {'episodeId': 'That episode belongs to a different series.'}
                )

            if episode is None and episode_number is not None:
                # A typed season/episode pair creates the reel if it is new, so the
                # form never has to be preceded by manual episode setup.
                episode, _ = Episode.objects.get_or_create(
                    anime=anime,
                    season=season,
                    number=episode_number,
                )
                attrs['episode'] = episode

            if episode_title:
                if episode is None:
                    raise serializers.ValidationError(
                        {'episodeTitle': 'Enter an episode number to title the episode.'}
                    )
                if not episode.title:
                    # First resolved title wins; later uploads never clobber it.
                    episode.title = episode_title
                    episode.save(update_fields=['title'])

        return attrs
