"""Write path: take an uploaded file and produce an archive entry plus locations.

The bytes land on the configured storage; the database records the location as an
`ImageLocation` row so swapping in the B2 adapter later changes this module only.
"""

import hashlib
import io

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from PIL import Image as PILImage
from PIL import UnidentifiedImageError
from rest_framework import serializers

from archive.models import Image, Profile, Tag
from storage.models import ImageLocation, StorageAccount

THUMBNAIL_MAX_EDGE = 1200
THUMBNAIL_QUALITY = 82
ALLOWED_MIME_PREFIX = 'image/'


def default_uploader() -> User | None:
    """No auth layer yet, so uploaded_by comes from the archive's owner profile."""
    owner = Profile.objects.filter(role=Profile.OWNER).select_related('user').first()
    if owner is not None:
        return owner.user
    fallback = Profile.objects.select_related('user').first()
    return fallback.user if fallback else None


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


def _checksum(upload) -> str:
    digest = hashlib.sha256()
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)
    return digest.hexdigest()


def _read_dimensions(upload) -> tuple[int, int]:
    try:
        with PILImage.open(upload) as probe:
            width, height = probe.size
    except (UnidentifiedImageError, OSError) as exc:
        raise serializers.ValidationError(
            {'original': 'That file is not an image the archive can read.'}
        ) from exc
    finally:
        upload.seek(0)
    return width, height


def _build_thumbnail(upload) -> ContentFile:
    upload.seek(0)
    with PILImage.open(upload) as source:
        frame = source.convert('RGB')
        frame.thumbnail((THUMBNAIL_MAX_EDGE, THUMBNAIL_MAX_EDGE))
        buffer = io.BytesIO()
        frame.save(buffer, format='JPEG', quality=THUMBNAIL_QUALITY, optimize=True)
    upload.seek(0)
    return ContentFile(buffer.getvalue())


def ingest_image(*, validated_data: dict, uploader: User | None = None) -> Image:
    upload = validated_data.pop('original', None)
    tag_names = validated_data.pop('tags', []) or []
    characters = validated_data.pop('characters', []) or []

    if upload is None:
        raise serializers.ValidationError({'original': 'An image file is required.'})

    content_type = getattr(upload, 'content_type', '') or ''
    if not content_type.startswith(ALLOWED_MIME_PREFIX):
        raise serializers.ValidationError(
            {'original': f'Expected an image, received {content_type or "unknown"}.'}
        )

    checksum = _checksum(upload)
    width, height = _read_dimensions(upload)
    thumbnail = _build_thumbnail(upload)

    image = Image(
        **validated_data,
        characters=characters,
        uploaded_by=uploader,
        width=width,
        height=height,
        mime_type=content_type,
        file_size=upload.size,
        checksum_sha256=checksum,
        upload_status=Image.UPLOAD_READY,
    )
    image.original.save(upload.name or 'original', upload, save=False)
    image.thumbnail.save(f'{image.pk or "new"}.jpg', thumbnail, save=False)
    image.save()

    image.tags.set([Tag.objects.get_or_create(name=name.strip())[0] for name in tag_names if name.strip()])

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
                'size_bytes': image.file_size,
            },
        )

    return image
