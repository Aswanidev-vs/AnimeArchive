"""Seed the archive with the demo content the front end was built against.

Idempotent: keys are the natural ones (user public id, series title, frame title
within a series, tag name, collection name), so running it twice is safe.

The demo fixtures are opt-in: set `ANIMEARCHIVE_SEED_DEMO=false` to create only
the two member accounts and the local storage account, which is what you want
on a real archive.
"""

import os
from datetime import datetime

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from archive import demo_data
from archive.member_access import ensure_member_admin_group
from archive.models import (
    Anime,
    Collection,
    CollectionImage,
    Episode,
    Image,
    Profile,
    Tag,
)
from storage.models import ImageLocation, StorageAccount


def _seed_demo_enabled() -> bool:
    return os.environ.get('ANIMEARCHIVE_SEED_DEMO', 'true').strip().lower() not in {
        '0',
        'false',
        'no',
        'off',
    }


class Command(BaseCommand):
    help = 'Populate the archive (demo content unless ANIMEARCHIVE_SEED_DEMO=false).'

    @transaction.atomic
    def handle(self, *args, **options):
        profiles = self._seed_members()
        account = self._seed_storage_account()

        if not _seed_demo_enabled():
            self.stdout.write(
                self.style.SUCCESS('Accounts ready; demo content skipped.')
            )
            return

        anime_by_key, episodes_by_anime = self._seed_anime()
        images_by_number = self._seed_images(anime_by_key, episodes_by_anime, profiles, account)
        self._seed_collections(images_by_number)

        self.stdout.write(
            self.style.SUCCESS(
                f'Seeded {Anime.objects.count()} series, {Episode.objects.count()} episodes, '
                f'{Image.objects.count()} frames, {Collection.objects.count()} collections.'
            )
        )

    def _seed_members(self) -> dict[str, Profile]:
        profiles: dict[str, Profile] = {}
        for public_id, _name, username, first_name, role in demo_data.USERS:
            user, _ = User.objects.get_or_create(
                username=username,
                defaults={'first_name': first_name, 'is_staff': True},
            )
            if not user.is_staff:
                user.is_staff = True
                user.save(update_fields=['is_staff'])
            if not user.has_usable_password():
                user.set_unusable_password()
            profile, _ = Profile.objects.update_or_create(
                user=user,
                defaults={'public_id': public_id, 'role': role},
            )
            profiles[public_id] = profile
        # The admin is the members' management surface: without model
        # permissions every /admin/ page looks empty to them.
        ensure_member_admin_group()
        return profiles

    def _seed_storage_account(self) -> StorageAccount:
        account, _ = StorageAccount.objects.get_or_create(
            provider=StorageAccount.LOCAL,
            account_label='Local archive disk',
            defaults={
                'connection_status': StorageAccount.CONNECTED,
                'quota_bytes': 50 * 1024 * 1024 * 1024,
                'connected_at': timezone.now(),
            },
        )
        return account

    def _seed_anime(self):
        anime_by_key: dict[str, Anime] = {}
        episodes_by_anime: dict[int, dict[int, Episode]] = {}

        for key, title, alt_title, description, cover_seed, episode_count, favourite, created, updated in demo_data.ANIME:
            anime, _ = Anime.objects.update_or_create(
                title=title,
                defaults={
                    'alt_title': alt_title,
                    'description': description,
                    'cover_url': demo_data.img(cover_seed, 600, 900),
                    'favourite': favourite,
                },
            )
            anime_by_key[key] = anime

            episodes: dict[int, Episode] = {}
            for number in range(1, episode_count + 1):
                episode, _ = Episode.objects.get_or_create(
                    anime=anime,
                    season=1,
                    number=number,
                    defaults={'title': f'Episode {number}'},
                )
                episodes[number] = episode
            episodes_by_anime[anime.pk] = episodes

        return anime_by_key, episodes_by_anime

    def _seed_images(self, anime_by_key, episodes_by_anime, profiles, account) -> dict[int, Image]:
        images_by_number: dict[int, Image] = {}

        for number, anime_key, seed, title, scene_title, characters, tags, notes, favourite in demo_data.SCREENSHOTS:
            anime = anime_by_key[anime_key]
            episodes = episodes_by_anime[anime.pk]
            # The mock generated episode numbers by modulo, which produced
            # dangling references for short series. Clamp to a real reel.
            episode_number = min((number % 3) + 1, max(episodes))
            uploader = profiles['u1'] if number % 2 == 0 else profiles['u2']
            uploaded_at = timezone.make_aware(
                datetime(2025, 9 + (number % 3), (number % 27) + 1, 12, 0)
            )

            image, _ = Image.objects.update_or_create(
                anime=anime,
                title=title,
                defaults={
                    'episode': episodes[episode_number],
                    'scene_title': scene_title,
                    'characters': characters,
                    'notes': notes,
                    'uploaded_by': uploader.user,
                    'thumb_url': demo_data.img(seed, 600, 800),
                    'original_url': demo_data.img(seed, 1800, 2400),
                    'favourite': favourite,
                    'width': 1800,
                    'height': 2400,
                    'mime_type': 'image/jpeg',
                    'file_size': 2_400_000,
                    'upload_status': Image.UPLOAD_READY,
                },
            )
            Image.objects.filter(pk=image.pk).update(created_at=uploaded_at)

            tag_objs = [Tag.objects.get_or_create(name=name)[0] for name in tags]
            image.tags.set(tag_objs)

            ImageLocation.objects.get_or_create(
                image=image,
                storage_account=account,
                object_key=f'originals/seed/{seed}.jpg',
                defaults={
                    'location_type': ImageLocation.ORIGINAL,
                    'verification_status': ImageLocation.VERIFIED,
                    'last_verified_at': timezone.now(),
                    'size_bytes': 2_400_000,
                },
            )
            images_by_number[number] = image

        return images_by_number

    def _seed_collections(self, images_by_number) -> None:
        for name, description, cover_seed, member_numbers in demo_data.COLLECTIONS:
            collection, _ = Collection.objects.update_or_create(
                name=name,
                defaults={
                    'description': description,
                    'cover_url': demo_data.img(cover_seed, 800, 600),
                },
            )
            for number in member_numbers:
                CollectionImage.objects.get_or_create(
                    collection=collection, image=images_by_number[number]
                )
