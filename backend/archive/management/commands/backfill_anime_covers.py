"""Populate missing Anime cover images from AniList."""

from django.core.management.base import BaseCommand

from archive.anilist import fetch_anime_cover
from archive.models import Anime


class Command(BaseCommand):
    help = 'Fetch missing anime cover images from AniList.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--force', action='store_true',
            help='Refresh cover URLs that already exist.',
        )
        parser.add_argument(
            '--limit', type=int, default=0,
            help='Only process the first N matching series (0 means all).',
        )

    def handle(self, *args, **options):
        queryset = Anime.objects.all() if options['force'] else Anime.objects.filter(cover_url='')
        queryset = queryset.order_by('pk')
        limit = options.get('limit') or 0
        if limit > 0:
            queryset = queryset[:limit]

        updated = skipped = failed = 0
        for anime in queryset.iterator():
            try:
                cover = fetch_anime_cover(anime.title, anime.alt_title)
            except Exception as exc:  # network/provider failure must not stop the batch
                failed += 1
                self.stderr.write(f'{anime.title}: {exc}')
                continue
            if not cover:
                skipped += 1
                self.stdout.write(f'No AniList match for “{anime.title}”.')
                continue
            anime.cover_url = cover
            anime.save(update_fields=['cover_url'])
            updated += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'Updated {updated} cover(s); skipped {skipped}; failed {failed}.'
            )
        )
