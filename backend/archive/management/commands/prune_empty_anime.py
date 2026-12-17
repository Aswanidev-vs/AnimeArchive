"""Delete orphaned Episode and Anime rows left behind by removed cuts."""

from django.core.management.base import BaseCommand
from django.db import transaction

from archive.models import Anime, Episode


class Command(BaseCommand):
    help = 'Delete episodes and series that no longer have any images.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Report what would be deleted without changing anything.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']

        with transaction.atomic():
            episodes = Episode.objects.filter(images__isnull=True).distinct()
            episode_count = episodes.count()
            if not dry_run:
                episodes.delete()

            anime = Anime.objects.filter(images__isnull=True).distinct()
            anime_count = anime.count()
            if not dry_run:
                anime.delete()

        prefix = 'Dry run: would prune' if dry_run else 'Pruned'
        self.stdout.write(self.style.SUCCESS(
            f'{prefix} {episode_count} empty episode(s) and {anime_count} empty series.'
        ))
