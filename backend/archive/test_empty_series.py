"""Empty series/episode cleanup when cuts are removed or pruned."""

import io

from django.core.management import call_command

from archive.ingest import remove_image
from archive.models import Anime, Episode, Image
from archive.tests import ArchiveBase


def _make_image(anime, episode=None, title='Frame'):
    return Image.objects.create(
        anime=anime,
        episode=episode,
        title=title,
        uploaded_by=None,
    )


class EmptySeriesCleanupTests(ArchiveBase):
    def test_deleting_only_cut_removes_image_episode_and_series(self):
        anime = Anime.objects.create(title='Solo Series')
        episode = Episode.objects.create(anime=anime, number=1, title='Solo Episode')
        image = _make_image(anime, episode, title='Only Cut')

        remove_image(image)

        self.assertFalse(Image.objects.filter(pk=image.pk).exists())
        self.assertFalse(Episode.objects.filter(pk=episode.pk).exists())
        self.assertFalse(Anime.objects.filter(pk=anime.pk).exists())

    def test_deleting_one_of_two_cuts_keeps_series_and_episode(self):
        anime = Anime.objects.create(title='Two Cut Series')
        episode = Episode.objects.create(anime=anime, number=1, title='Two Cut Episode')
        first = _make_image(anime, episode, title='First Cut')
        second = _make_image(anime, episode, title='Second Cut')

        remove_image(first)

        self.assertFalse(Image.objects.filter(pk=first.pk).exists())
        self.assertTrue(Image.objects.filter(pk=second.pk).exists())
        self.assertTrue(Episode.objects.filter(pk=episode.pk).exists())
        self.assertTrue(Anime.objects.filter(pk=anime.pk).exists())

    def test_deleting_last_cut_of_episode_keeps_series_and_other_episode(self):
        anime = Anime.objects.create(title='Multi Episode Series')
        ep1 = Episode.objects.create(anime=anime, number=1, title='Episode 1')
        ep2 = Episode.objects.create(anime=anime, number=2, title='Episode 2')
        first = _make_image(anime, ep1, title='Ep 1 Cut')
        second = _make_image(anime, ep2, title='Ep 2 Cut')

        remove_image(first)

        self.assertFalse(Image.objects.filter(pk=first.pk).exists())
        self.assertFalse(Episode.objects.filter(pk=ep1.pk).exists())
        self.assertTrue(Episode.objects.filter(pk=ep2.pk).exists())
        self.assertTrue(Anime.objects.filter(pk=anime.pk).exists())
        self.assertTrue(Image.objects.filter(pk=second.pk).exists())


class PruneEmptyAnimeCommandTests(ArchiveBase):
    def test_dry_run_prune_and_idempotency(self):
        orphan_series = Anime.objects.create(title='Orphan Series')
        orphan_episode_of_orphan = Episode.objects.create(
            anime=orphan_series, number=1, title='Orphan Episode'
        )
        orphan_series_no_ep = Anime.objects.create(title='Orphan Series No Episodes')
        orphan_episode = Episode.objects.create(
            anime=self.edo, number=5, title='Empty Edo Episode'
        )

        expected_episodes = Episode.objects.filter(images__isnull=True).distinct().count()
        expected_anime = Anime.objects.filter(images__isnull=True).distinct().count()
        self.assertGreaterEqual(expected_episodes, 6)
        self.assertGreaterEqual(expected_anime, 3)

        dry_out = io.StringIO()
        call_command('prune_empty_anime', '--dry-run', stdout=dry_out)
        self.assertIn(
            f'Dry run: would prune {expected_episodes} empty episode(s) '
            f'and {expected_anime} empty series.',
            dry_out.getvalue(),
        )
        # Dry run writes nothing.
        self.assertTrue(Anime.objects.filter(pk=orphan_series.pk).exists())
        self.assertTrue(Anime.objects.filter(pk=orphan_series_no_ep.pk).exists())
        self.assertTrue(Episode.objects.filter(pk=orphan_episode.pk).exists())
        self.assertTrue(Episode.objects.filter(pk=orphan_episode_of_orphan.pk).exists())

        out = io.StringIO()
        call_command('prune_empty_anime', stdout=out)
        self.assertIn(
            f'Pruned {expected_episodes} empty episode(s) '
            f'and {expected_anime} empty series.',
            out.getvalue(),
        )
        self.assertFalse(Anime.objects.filter(pk=orphan_series.pk).exists())
        self.assertFalse(Anime.objects.filter(pk=orphan_series_no_ep.pk).exists())
        self.assertFalse(Episode.objects.filter(pk=orphan_episode.pk).exists())
        self.assertFalse(Episode.objects.filter(pk=orphan_episode_of_orphan.pk).exists())
        # Populated series and their episodes/images survive.
        self.assertTrue(Anime.objects.filter(pk=self.edo.pk).exists())
        self.assertTrue(Episode.objects.filter(pk=self.edo_eps[0].pk).exists())
        self.assertTrue(Image.objects.filter(pk=self.img_rain.pk).exists())
        self.assertFalse(Episode.objects.filter(images__isnull=True).exists())
        self.assertFalse(Anime.objects.filter(images__isnull=True).exists())

        again_out = io.StringIO()
        call_command('prune_empty_anime', stdout=again_out)
        self.assertIn(
            'Pruned 0 empty episode(s) and 0 empty series.',
            again_out.getvalue(),
        )
