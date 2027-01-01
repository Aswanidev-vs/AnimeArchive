"""Domain models for the archive.

An `Image` is the logical archive entry and holds no provider identity: the bytes
live in `ImageLocation` rows (see the `storage` app). That split is what lets a
frame exist in B2, in Drive and in a backup account at once while collections,
tags and search keep pointing at one stable id.
"""

import uuid
from pathlib import Path

from django.contrib.auth.models import User
from django.db import models


def _object_key(instance: 'Image', filename: str) -> str:
    suffix = Path(filename).suffix.lower() or '.bin'
    return f'originals/{instance.anime_id}/{uuid.uuid4().hex}{suffix}'


def _thumb_key(instance: 'Image', filename: str) -> str:
    return f'thumbnails/{instance.anime_id}/{uuid.uuid4().hex}.jpg'


def _cover_key(instance: 'Image', filename: str) -> str:
    # Custom audio covers are per-member artwork: keep them under the
    # uploader's folder instead of the shared series/originals tree.
    suffix = Path(filename).suffix.lower() or '.bin'
    owner = getattr(instance, 'uploaded_by_id', None) or 'anon'
    return f'covers/{owner}/{uuid.uuid4().hex}{suffix}'


def _cover_thumb_key(instance: 'Image', filename: str) -> str:
    owner = getattr(instance, 'uploaded_by_id', None) or 'anon'
    return f'covers/{owner}/thumbs/{uuid.uuid4().hex}.jpg'


def _collection_cover_key(instance: 'Collection', filename: str) -> str:
    suffix = Path(filename).suffix.lower() or '.bin'
    return f'collection-covers/{uuid.uuid4().hex}{suffix}'


class Profile(models.Model):
    """Adds the archive-facing identity to Django's auth user.

    `public_id` is what the front end sees as a user id, so the existing
    hardcoded `u1` / `u2` mapping keeps working once data comes from the API.
    """

    OWNER = 'owner'
    COLLABORATOR = 'collaborator'
    ROLE_CHOICES = [(OWNER, 'Owner'), (COLLABORATOR, 'Collaborator')]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    public_id = models.CharField(max_length=32, unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=COLLABORATOR)
    avatar = models.FileField(upload_to='avatars/', blank=True)
    avatar_url = models.URLField(blank=True)

    def __str__(self) -> str:
        return f'{self.public_id} ({self.user.username})'

    @property
    def display_name(self) -> str:
        return self.user.get_full_name() or self.user.username


class Anime(models.Model):
    SERIES = 'series'
    MOVIE = 'movie'
    OVA = 'ova'
    ONA = 'ona'
    MEDIA_TYPE_CHOICES = [
        (SERIES, 'Series'),
        (MOVIE, 'Movie'),
        (OVA, 'OVA'),
        (ONA, 'ONA'),
    ]

    title = models.CharField(max_length=255)
    media_type = models.CharField(max_length=20, choices=MEDIA_TYPE_CHOICES, default=SERIES)
    alt_title = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    cover_url = models.URLField(blank=True)
    cover_image = models.ForeignKey(
        'archive.Image',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='covered_anime',
    )
    favourite = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        verbose_name_plural = 'anime'

    def __str__(self) -> str:
        return self.title


class Episode(models.Model):
    anime = models.ForeignKey(Anime, on_delete=models.CASCADE, related_name='episodes')
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=255, blank=True)
    season = models.PositiveIntegerField(default=1)
    air_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['season', 'number']
        constraints = [
            models.UniqueConstraint(
                fields=['anime', 'season', 'number'],
                name='unique_episode_per_season',
            )
        ]

    def __str__(self) -> str:
        return f'{self.anime.title} S{self.season:02d}E{self.number:02d}'


class Tag(models.Model):
    name = models.CharField(max_length=100, unique=True)
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_tags'
    )

    class Meta:
        ordering = ['name']

    def __str__(self) -> str:
        return self.name


class Image(models.Model):
    """One archived image: an episode screenshot or a series artwork.

    The front end calls these `Screenshot`s for historical reasons.
    """

    UPLOAD_PENDING = 'pending'
    UPLOAD_READY = 'ready'
    UPLOAD_FAILED = 'failed'
    UPLOAD_STATUS_CHOICES = [
        (UPLOAD_PENDING, 'Pending'),
        (UPLOAD_READY, 'Ready'),
        (UPLOAD_FAILED, 'Failed'),
    ]

    KIND_SCREENSHOT = 'screenshot'
    KIND_ARTWORK = 'artwork'
    KIND_CHOICES = [
        (KIND_SCREENSHOT, 'Episode screenshot'),
        (KIND_ARTWORK, 'Artwork'),
    ]

    uploaded_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='uploaded_images'
    )
    anime = models.ForeignKey(Anime, on_delete=models.CASCADE, related_name='images')
    episode = models.ForeignKey(
        Episode, null=True, blank=True, on_delete=models.SET_NULL, related_name='images'
    )
    # Explicit kind: `episode=None` alone cannot distinguish an artwork from a
    # screenshot whose episode was deleted (episode uses SET_NULL).
    kind = models.CharField(
        max_length=16,
        choices=KIND_CHOICES,
        default=KIND_SCREENSHOT,
        db_index=True,
    )

    title = models.CharField(max_length=255, blank=True)
    scene_title = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    description = models.TextField(blank=True)
    # Playback position of the cut inside its episode, e.g. "12:34" or
    # "01:02:03". Free-form on purpose: members type it from the player.
    timecode = models.CharField(max_length=16, blank=True)
    # The UI renders characters as free-text labels on a frame, never as
    # entities, so an ordered list is the honest shape rather than a join.
    characters = models.JSONField(default=list, blank=True)

    tags = models.ManyToManyField(Tag, through='ImageTag', related_name='images', blank=True)

    # Stored bytes. Empty for rows imported as external references.
    original = models.FileField(upload_to=_object_key, blank=True)
    thumbnail = models.FileField(upload_to=_thumb_key, blank=True)
    thumbnail_grid = models.FileField(upload_to=_thumb_key, blank=True)
    # Optional member-supplied cover for audio cuts, shown in place of the
    # series/AniList artwork. Empty falls back to that chain. With a connected
    # Drive the uploaded cover lives in ``ScreenshotLibrary/Audio Covers`` and
    # the local original stays empty (the derived thumbnail remains local).
    custom_cover = models.FileField(upload_to=_cover_key, blank=True)
    custom_cover_thumbnail = models.FileField(upload_to=_cover_thumb_key, blank=True)
    custom_cover_drive_file_id = models.CharField(
        max_length=128, blank=True, default=''
    )
    # External source when no bytes are stored locally (seed/imported rows).
    original_url = models.URLField(blank=True)
    thumb_url = models.URLField(blank=True)

    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    mime_type = models.CharField(max_length=100, blank=True)
    file_size = models.PositiveBigIntegerField(null=True, blank=True)
    # Seconds for video/audio cuts (reported by the client-side transcode);
    # null for still images.
    duration_seconds = models.FloatField(null=True, blank=True)
    checksum_sha256 = models.CharField(max_length=64, blank=True)
    upload_status = models.CharField(
        max_length=20, choices=UPLOAD_STATUS_CHOICES, default=UPLOAD_READY
    )

    favourite = models.BooleanField(default=False)
    viewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Metadata edits bump this; the explorer's "date modified" column and the
    # admin need a modified stamp that created_at cannot provide.
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['anime', '-created_at']),
            models.Index(fields=['-created_at']),
            models.Index(fields=['favourite']),
        ]

    def __str__(self) -> str:
        return self.title or f'Image {self.pk}'


class ImageTag(models.Model):
    image = models.ForeignKey(Image, on_delete=models.CASCADE)
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE, related_name='image_links')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['image', 'tag'], name='unique_image_tag')
        ]


class CollectionQuerySet(models.QuerySet):
    """Visibility-aware collection lookups: private means owner-only."""

    def visible_to(self, user):
        """Shared collections for everyone, plus private ones for their owner."""
        if user is None or not getattr(user, 'is_authenticated', False):
            return self.filter(visibility=Collection.SHARED)
        return self.filter(
            models.Q(visibility=Collection.SHARED) | models.Q(owner=user)
        )


class Collection(models.Model):
    PRIVATE = 'private'
    SHARED = 'shared'
    VISIBILITY_CHOICES = [(PRIVATE, 'Private'), (SHARED, 'Shared')]

    owner = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='collections'
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    cover_url = models.URLField(blank=True)
    cover_image = models.ForeignKey(
        Image, null=True, blank=True, on_delete=models.SET_NULL, related_name='covered_collections'
    )
    cover_file = models.FileField(
        upload_to=_collection_cover_key, blank=True, default=''
    )
    cover_drive_file_id = models.CharField(max_length=128, blank=True, default='')
    visibility = models.CharField(
        max_length=20, choices=VISIBILITY_CHOICES, default=SHARED
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = CollectionQuerySet.as_manager()

    class Meta:
        ordering = ['-updated_at', '-id']

    def __str__(self) -> str:
        return self.name


class CollectionImage(models.Model):
    """A reference, not ownership: deleting a collection must not delete frames."""

    collection = models.ForeignKey(Collection, on_delete=models.CASCADE, related_name='entries')
    image = models.ForeignKey(Image, on_delete=models.CASCADE, related_name='collection_entries')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['added_at', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['collection', 'image'], name='unique_collection_image'
            )
        ]
