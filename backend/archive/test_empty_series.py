"""Empty series/episode cleanup when cuts are removed or pruned."""

import io
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from rest_framework import status
from rest_framework.test import APIClient

from archive.ingest import remove_image
from archive.models import Anime, Episode, Image
from archive.tests import ArchiveBase, make_png
from storage.models import ImageLocation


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


class FailedUploadCleanupTests(ArchiveBase):
    """A failed upload must not leave the series/episode it created behind.

    Validation creates missing parents before ingest touches the bytes, so the
    create path runs in one transaction: any ingest failure rolls the parents
    back with the cut itself.
    """

    def _connect_drive(self):
        from gdrive.models import GoogleDriveConnection

        return GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-owner',
            google_email='owner@example.com', drive_folder_id='folder-owner',
            is_connected=True,
        )

    def test_unreadable_upload_leaves_no_series_or_episode(self):
        fake = SimpleUploadedFile(
            'frame.png', b'not an image', content_type='image/png')
        res = self.upload_frame(
            original=fake, animeId=None, seriesName='Ghost Show', episodeNumber=1,
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertFalse(Anime.objects.filter(title='Ghost Show').exists())
        self.assertFalse(Episode.objects.filter(anime__title='Ghost Show').exists())
        self.assertEqual(Image.objects.filter(title='Smoke Frame').count(), 0)

    def test_drive_failure_rolls_back_new_series(self):
        from gdrive.exceptions import GoogleAPIError

        self.client.force_authenticate(user=self.owner)
        self._connect_drive()
        with mock.patch(
            'gdrive.services.upload_screenshot',
            side_effect=GoogleAPIError(
                code='GOOGLE_UPLOAD_FAILED', http_status=502,
                message='Google Drive could not complete the upload. Please try again.',
            ),
        ):
            res = self.upload_frame(
                animeId=None, seriesName='Ghost Show', episodeNumber=1,
            )
        self.assertEqual(res.status_code, status.HTTP_502_BAD_GATEWAY, res.content)
        self.assertFalse(Anime.objects.filter(title='Ghost Show').exists())
        self.assertFalse(Episode.objects.filter(anime__title='Ghost Show').exists())
        self.assertEqual(Image.objects.filter(title='Smoke Frame').count(), 0)

    def test_failure_after_drive_upload_deletes_drive_file_and_rolls_back(self):
        from types import SimpleNamespace

        from gdrive.models import Screenshot as DriveScreenshot

        self._connect_drive()

        def fake_upload(connection, user, file_obj, filename, mime_type,
                        description='', tags='', series_name=''):
            DriveScreenshot.objects.create(
                connection=connection, uploaded_by=user,
                google_file_id='drive-ghost-1', filename=filename,
                mime_type=mime_type, status='available',
            )
            return SimpleNamespace(google_file_id='drive-ghost-1')

        client = APIClient(raise_request_exception=False)
        client.force_authenticate(user=self.owner)
        with mock.patch('gdrive.services.upload_screenshot', fake_upload), \
                mock.patch('gdrive.services.delete_drive_file') as delete_file, \
                mock.patch.object(
                    ImageLocation.objects, 'create',
                    side_effect=RuntimeError('database is down'),
                ):
            res = client.post(
                '/api/screenshots/',
                {
                    'original': make_png('frame.png'),
                    'seriesName': 'Ghost Show',
                    'episodeNumber': 1,
                    'title': 'Ghost Frame',
                    'tags': '["smoke"]',
                },
                format='multipart',
            )

        self.assertEqual(res.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR, res.content)
        delete_file.assert_called_once()
        self.assertEqual(delete_file.call_args.args[0].google_file_id, 'drive-ghost-1')
        self.assertEqual(delete_file.call_args.kwargs.get('folder_name'), 'Ghost Show')
        self.assertFalse(Anime.objects.filter(title='Ghost Show').exists())
        self.assertFalse(Episode.objects.filter(anime__title='Ghost Show').exists())
        self.assertFalse(Image.objects.filter(title='Ghost Frame').exists())
        self.assertFalse(
            DriveScreenshot.objects.filter(google_file_id='drive-ghost-1').exists())
