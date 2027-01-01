"""API tests ported from the former `_smoke.py` checks.

Each test builds its own fixtures (users/profiles, anime, episodes, tags,
images, collections, storage accounts) so the suite never depends on the dev
database or `seed_archive`. File-writing tests run under a temporary
MEDIA_ROOT so nothing pollutes the repo.
"""

import io
import json
import os
import shutil
import tempfile
import time

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.utils import override_settings
from PIL import Image as PILImage
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from archive.models import Anime, Collection, CollectionImage, Episode, Image, Profile, Tag
from storage.models import BackupJob, ImageLocation, StorageAccount


def make_png(name='frame.png', size=(1600, 1200)):
    buffer = io.BytesIO()
    PILImage.new('RGB', size, (24, 24, 32)).save(buffer, format='PNG')
    buffer.seek(0)
    buffer.name = name
    return buffer


def make_animated_gif(name='loop.gif', frames=3, size=(40, 30)):
    """A small multi-frame GIF so animation handling can be exercised."""
    colours = [(200, 0, 0), (0, 200, 0), (0, 0, 200), (200, 200, 0)]
    pictures = [PILImage.new('RGB', size, colours[i % len(colours)]) for i in range(frames)]
    buffer = io.BytesIO()
    pictures[0].save(
        buffer, format='GIF', save_all=True, append_images=pictures[1:],
        duration=100, loop=0,
    )
    buffer.seek(0)
    buffer.name = name
    return buffer


class ArchiveBase(APITestCase):
    """Shared fixtures. Subclasses add the actual test methods."""

    def setUp(self):
        self.client = APIClient()
        # Anonymous-read tests build an unauthenticated client explicitly.
        self.anon_client = APIClient()

        self.media_dir = tempfile.mkdtemp(prefix='aa-test-media-')
        self.cache_dir = tempfile.mkdtemp(prefix='aa-test-cache-')
        self._media_override = override_settings(
            MEDIA_ROOT=self.media_dir,
            DRIVE_PREVIEW_CACHE_DIR=self.cache_dir,
            ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1'],
        )
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)
        self.addCleanup(shutil.rmtree, self.media_dir, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.cache_dir, ignore_errors=True)

        # Users + profiles (`uploaded_by` serializes to `public_id`).
        self.owner = User.objects.create_user(username='haruki', first_name='Haruki')
        Profile.objects.create(user=self.owner, public_id='u1', role=Profile.OWNER)
        self.collab = User.objects.create_user(username='miyu', first_name='Miyu')
        Profile.objects.create(user=self.collab, public_id='u2', role=Profile.COLLABORATOR)
        # Writes require a signed-in member now, so the default client is the
        # owner; tests that exercise anonymous access switch to `anon_client`.
        self.client.force_authenticate(user=self.owner)

        # Series.
        self.edo = Anime.objects.create(
            title='Shadows of Edo', alt_title='Edo no Kage', favourite=True,
            description='Rain-soaked streets.',
        )
        self.neon = Anime.objects.create(
            title='Neon Kowloon', alt_title='Kowloon no Yoru', favourite=True,
        )
        self.garden = Anime.objects.create(title='The Last Garden', favourite=False)

        # Episodes: edo has 4, neon 2, garden 1 (foreign-episode source).
        self.edo_eps = [
            Episode.objects.create(anime=self.edo, number=n, title=f'Edo Episode {n}')
            for n in (1, 2, 3, 4)
        ]
        self.neon_ep1 = Episode.objects.create(anime=self.neon, number=1, title='Neon Episode 1')
        Episode.objects.create(anime=self.neon, number=2, title='Neon Episode 2')
        self.garden_ep1 = Episode.objects.create(
            anime=self.garden, number=1, title='Garden Episode 1'
        )

        # Tags.
        self.tag_rain = Tag.objects.create(name='rain')
        self.tag_night = Tag.objects.create(name='night')
        self.tag_neon = Tag.objects.create(name='neon')
        self.tag_shrine = Tag.objects.create(name='shrine')

        # Screenshots (remote URLs only; no files on disk for read fixtures).
        def shot(anime, episode, title, scene_title='', characters=(), tags=(),
                 favourite=False, uploaded_by=None, **kw):
            image = Image.objects.create(
                anime=anime, episode=episode, title=title, scene_title=scene_title,
                characters=list(characters), favourite=favourite,
                uploaded_by=uploaded_by or self.owner,
                thumb_url=f'https://example.com/{title.casefold().replace(" ", "-")}-thumb.jpg',
                original_url='https://example.com/original.jpg',
                width=1600, height=1200,
                **kw,
            )
            if tags:
                image.tags.set(tags)
            return image

        self.img_rain = shot(
            self.edo, self.edo_eps[0], 'Rain on Stone', 'Opening', ['Ren'],
            [self.tag_rain, self.tag_night], favourite=True,
        )
        self.img_shrine = shot(
            self.edo, self.edo_eps[1], 'Shrine Lantern', '', ['Ren', 'Yuki'],
            [self.tag_shrine], favourite=False, uploaded_by=self.collab,
        )
        self.img_neon = shot(
            self.neon, self.neon_ep1, 'Neon Alley', 'Chase', ['Kai'],
            [self.tag_neon], favourite=True,
        )
        self.img_rooftop = shot(
            self.neon, self.neon_ep1, 'Rooftop Signal', '', ['Kai', 'Mira'],
            [self.tag_night], favourite=False, uploaded_by=self.collab,
        )

        # Collections.
        self.cinematic = Collection.objects.create(
            name='Favourite Cinematic Cuts', owner=self.owner,
            description='The frames we keep coming back to.',
        )
        CollectionImage.objects.create(collection=self.cinematic, image=self.img_rain)
        CollectionImage.objects.create(collection=self.cinematic, image=self.img_neon)
        self.empty_collection = Collection.objects.create(
            name='Background Art', owner=self.owner, description='Environments.',
        )

        # Storage: one local account with locations sized for the storage test.
        self.account = StorageAccount.objects.create(
            owner=self.owner, provider=StorageAccount.LOCAL,
            account_label='Local archive disk',
            connection_status=StorageAccount.CONNECTED,
            quota_bytes=50 * 1024 * 1024 * 1024,
        )
        ImageLocation.objects.create(
            image=self.img_rain, storage_account=self.account,
            object_key='originals/remote/rain.png',
            location_type=ImageLocation.ORIGINAL, size_bytes=12345,
        )
        ImageLocation.objects.create(
            image=self.img_neon, storage_account=self.account,
            object_key='originals/remote/neon.png',
            location_type=ImageLocation.ORIGINAL, size_bytes=5000,
        )

    # -- helpers -------------------------------------------------------------
    def get_list(self, url):
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        return res.json()

    def upload_frame(self, **extra):
        data = {
            'original': make_png(),
            'animeId': str(self.edo.pk),
            'episodeNumber': 2,
            'title': 'Smoke Frame',
            'sceneTitle': 'Test',
            'characters': '["Ren"]',
            'tags': '["smoke","testing"]',
            'notes': 'uploaded by the test suite',
        }
        data.update(extra)
        # Multipart encoding cannot carry None; drop overrides meant as "omit".
        data = {k: v for k, v in data.items() if v is not None}
        return self.client.post('/api/screenshots/', data, format='multipart')


class ScreenshotListTests(ArchiveBase):
    def test_list_returns_all_screenshots(self):
        frames = self.get_list('/api/screenshots/')
        self.assertEqual(len(frames), 4)

    def test_list_filters_by_media_type(self):
        Image.objects.create(
            anime=self.edo, title='Opening Clip', uploaded_by=self.owner,
            width=640, height=360, mime_type='video/mp4', file_size=1024,
        )
        Image.objects.create(
            anime=self.edo, title='Theme Track', uploaded_by=self.owner,
            mime_type='audio/opus', file_size=1024,
        )
        videos = self.get_list('/api/screenshots/?media=video')
        self.assertEqual([v['title'] for v in videos], ['Opening Clip'])
        audios = self.get_list('/api/screenshots/?media=audio')
        self.assertEqual([a['title'] for a in audios], ['Theme Track'])
        self.assertEqual(len(self.get_list('/api/screenshots/')), 6)
        page = self.client.get('/api/screenshots/?media=video&page=1&page_size=60').json()
        self.assertEqual(page['total'], 1)
        self.assertEqual(page['items'][0]['title'], 'Opening Clip')

    def test_paginated_list_envelope_pages_disjoint_and_complete(self):
        all_ids = [f['id'] for f in self.get_list('/api/screenshots/')]
        res1 = self.client.get('/api/screenshots/?page=1&page_size=2')
        self.assertEqual(res1.status_code, status.HTTP_200_OK, res1.content)
        page1 = res1.json()
        self.assertEqual(set(page1), {'items', 'total', 'page', 'pageSize', 'hasMore'})
        self.assertEqual(page1['total'], 4)
        self.assertEqual(page1['page'], 1)
        self.assertEqual(page1['pageSize'], 2)
        self.assertTrue(page1['hasMore'])
        page2 = self.client.get('/api/screenshots/?page=2&page_size=2').json()
        self.assertFalse(page2['hasMore'])
        ids1 = [f['id'] for f in page1['items']]
        ids2 = [f['id'] for f in page2['items']]
        self.assertTrue(set(ids1).isdisjoint(ids2))
        self.assertEqual(ids1 + ids2, all_ids)

    def test_paginated_list_clamps_params_and_handles_past_end(self):
        clamped = self.client.get('/api/screenshots/?page=1&page_size=500').json()
        self.assertEqual(clamped['pageSize'], 100)
        invalid = self.client.get('/api/screenshots/?page=x&page_size=y').json()
        self.assertEqual((invalid['page'], invalid['pageSize']), (1, 60))
        past_end = self.client.get('/api/screenshots/?page=99').json()
        self.assertEqual(past_end['items'], [])
        self.assertFalse(past_end['hasMore'])
        self.assertEqual(past_end['total'], 4)

    def test_paginated_list_composes_with_filters_and_page_beats_limit(self):
        fav_ids = [f['id'] for f in self.get_list('/api/screenshots/?favourite=true')]
        self.assertEqual(len(fav_ids), 2)
        page1 = self.client.get(
            '/api/screenshots/?favourite=true&page=1&page_size=1'
        ).json()
        self.assertEqual(page1['total'], 2)
        self.assertTrue(page1['hasMore'])
        page2 = self.client.get(
            '/api/screenshots/?favourite=true&page=2&page_size=1'
        ).json()
        self.assertEqual(
            [page1['items'][0]['id'], page2['items'][0]['id']], fav_ids
        )
        # `page` wins over `limit`: both params still returns a full page.
        both = self.client.get('/api/screenshots/?page=1&page_size=2&limit=1').json()
        self.assertEqual(len(both['items']), 2)
        # Without `page`, `limit` truncation is unchanged.
        self.assertEqual(len(self.get_list('/api/screenshots/?limit=2')), 2)

    def test_screenshot_contract_keys_and_types(self):
        frame = self.get_list('/api/screenshots/')[0]
        expected_keys = {
            'id', 'animeId', 'episodeId', 'title', 'sceneTitle', 'characters', 'tags',
            'notes', 'description', 'timecode', 'storage', 'thumbUrl', 'originalUrl',
            'favourite', 'uploadedBy', 'uploadedByName', 'uploadedAt', 'updatedAt',
            'viewedAt', 'width', 'height', 'mimeType', 'fileSize',
        }
        self.assertLessEqual(expected_keys, set(frame))
        self.assertIsInstance(frame['id'], str)
        self.assertIsInstance(frame['animeId'], str)
        self.assertIn(frame['uploadedBy'], {'u1', 'u2'})
        self.assertIn(frame['uploadedByName'], {'haruki', 'miyu'})
        self.assertIsInstance(frame['updatedAt'], str)
        self.assertIsInstance(frame['mimeType'], str)
        self.assertIsInstance(frame['tags'], list)
        self.assertTrue(all(isinstance(t, str) for t in frame['tags']))
        self.assertIsInstance(frame['characters'], list)
        self.assertTrue(frame['thumbUrl'].startswith('http'))

    def test_detail_returns_single_screenshot(self):
        res = self.client.get(f'/api/screenshots/{self.img_rain.pk}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        body = res.json()
        self.assertEqual(body['id'], str(self.img_rain.pk))
        self.assertEqual(body['title'], 'Rain on Stone')
        self.assertEqual(body['uploadedBy'], 'u1')
        self.assertEqual(sorted(body['tags']), ['night', 'rain'])

    def test_filter_by_anime_id(self):
        frames = self.get_list(f'/api/screenshots/?animeId={self.edo.pk}')
        self.assertEqual(len(frames), 2)
        self.assertTrue(all(f['animeId'] == str(self.edo.pk) for f in frames))

    def test_filter_by_episode_id(self):
        frames = self.get_list(f'/api/screenshots/?episodeId={self.edo_eps[0].pk}')
        self.assertEqual([f['id'] for f in frames], [str(self.img_rain.pk)])

    def test_filter_by_favourite(self):
        frames = self.get_list('/api/screenshots/?favourite=true')
        self.assertEqual(len(frames), 2)
        self.assertTrue(all(f['favourite'] for f in frames))

    def test_filter_by_tag(self):
        frames = self.get_list('/api/screenshots/?tag=rain')
        self.assertEqual([f['id'] for f in frames], [str(self.img_rain.pk)])
        night = self.get_list('/api/screenshots/?tag=night')
        self.assertEqual(len(night), 2)

    def test_filter_by_collection_id(self):
        frames = self.get_list(f'/api/screenshots/?collectionId={self.cinematic.pk}')
        self.assertEqual(
            {f['id'] for f in frames},
            {str(self.img_rain.pk), str(self.img_neon.pk)},
        )

    def test_limit_caps_results(self):
        frames = self.get_list('/api/screenshots/?limit=1')
        self.assertEqual(len(frames), 1)


class AnimeAndEpisodeTests(ArchiveBase):
    def test_anime_list_annotations(self):
        rows = self.get_list('/api/anime/')
        self.assertEqual(len(rows), 3)
        edo = next(r for r in rows if r['title'] == 'Shadows of Edo')
        self.assertEqual(edo['screenshotCount'], 2)
        self.assertEqual(edo['episodeCount'], 4)
        self.assertIs(edo['favourite'], True)
        self.assertIsInstance(edo['id'], str)

    def test_anime_detail_counts(self):
        res = self.client.get(f'/api/anime/{self.neon.pk}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.json()['screenshotCount'], 2)
        self.assertEqual(res.json()['episodeCount'], 2)

    def test_anime_episodes_action(self):
        episodes = self.get_list(f'/api/anime/{self.edo.pk}/episodes/')
        self.assertEqual(len(episodes), 4)
        self.assertEqual([e['number'] for e in episodes], [1, 2, 3, 4])
        self.assertTrue(all(isinstance(e['screenshotCount'], int) for e in episodes))
        ep1 = next(e for e in episodes if e['number'] == 1)
        self.assertEqual(ep1['screenshotCount'], 1)

    def test_episodes_listing_filter_by_anime(self):
        episodes = self.get_list(f'/api/episodes/?animeId={self.neon.pk}')
        self.assertEqual(len(episodes), 2)

    def test_tags_listing(self):
        tags = self.get_list('/api/tags/')
        names = {t['name'] for t in tags}
        self.assertEqual(names, {'rain', 'night', 'neon', 'shrine'})


class AnimeEpisodeCrudTests(ArchiveBase):
    """Manual series and episode management through the archive API."""

    def test_create_series_with_fields_and_defaults(self):
        res = self.client.post('/api/anime/', {
            'title': '  Moonlit Harbor  ',
            'altTitle': 'Gekko Minato',
            'mediaType': 'movie',
            'description': 'A harbour at night.',
            'coverUrl': 'https://example.com/cover.jpg',
            'favourite': True,
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        body = res.json()
        self.assertEqual(body['title'], 'Moonlit Harbor')
        self.assertEqual(body['altTitle'], 'Gekko Minato')
        self.assertEqual(body['mediaType'], 'movie')
        self.assertEqual(body['description'], 'A harbour at night.')
        self.assertEqual(body['coverUrl'], 'https://example.com/cover.jpg')
        self.assertIs(body['favourite'], True)
        self.assertEqual(body['screenshotCount'], 0)
        self.assertEqual(body['episodeCount'], 0)
        self.assertEqual(Anime.objects.get(pk=body['id']).title, 'Moonlit Harbor')

    def test_create_series_validates_title(self):
        for title in ('', '   '):
            res = self.client.post('/api/anime/', {'title': title}, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
            self.assertIn('title', res.json())
        res = self.client.post(
            '/api/anime/', {'title': 'shadows of edo'}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('title', res.json())
        self.assertEqual(Anime.objects.count(), 3)

    def test_create_series_rejects_bad_media_type_and_cover_url(self):
        res = self.client.post(
            '/api/anime/', {'title': 'Bad Type', 'mediaType': 'short'}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('mediaType', res.json())
        res = self.client.post(
            '/api/anime/', {'title': 'Bad Cover', 'coverUrl': 'not-a-url'}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('coverUrl', res.json())

    def test_create_series_rejects_a_cover_url_longer_than_the_column(self):
        long_cover = 'https://example.com/' + 'a' * 250
        res = self.client.post(
            '/api/anime/',
            {'title': 'Long Cover Series', 'coverUrl': long_cover},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('coverUrl', res.json())
        self.assertFalse(Anime.objects.filter(title='Long Cover Series').exists())
        self.assertEqual(Anime.objects.count(), 3)

    def test_update_series_fields_and_cover_image(self):
        res = self.client.patch(f'/api/anime/{self.garden.pk}/', {
            'title': 'The Last Garden Renamed',
            'altTitle': 'Saigo no Niwa',
            'mediaType': 'ova',
            'description': 'Updated description.',
            'coverImageId': str(self.img_rain.pk),
            'favourite': True,
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['title'], 'The Last Garden Renamed')
        self.assertEqual(body['altTitle'], 'Saigo no Niwa')
        self.assertEqual(body['mediaType'], 'ova')
        self.assertEqual(body['description'], 'Updated description.')
        self.assertIs(body['favourite'], True)
        # The cover resolves through the chosen cut's thumbnail (external URL
        # fixture), not the series' own cover_url.
        self.assertEqual(body['coverUrl'], self.img_rain.thumb_url)
        self.assertEqual(Anime.objects.get(pk=self.garden.pk).cover_image_id, self.img_rain.pk)

    def test_update_series_rejects_duplicate_title_but_allows_same_title(self):
        res = self.client.patch(
            f'/api/anime/{self.garden.pk}/', {'title': 'Neon Kowloon'}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('title', res.json())
        res = self.client.patch(
            f'/api/anime/{self.garden.pk}/', {'title': 'The Last Garden'}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)

    def test_delete_series_removes_cuts_episodes_and_files(self):
        upload = self.upload_frame()
        self.assertEqual(upload.status_code, status.HTTP_201_CREATED, upload.content)
        image = Image.objects.get(pk=upload.json()['id'])
        thumbnail_path = image.thumbnail.path
        original_path = image.original.path
        self.assertTrue(os.path.exists(thumbnail_path))
        self.assertTrue(os.path.exists(original_path))

        res = self.client.delete(f'/api/anime/{self.edo.pk}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT, res.content)
        self.assertFalse(Anime.objects.filter(pk=self.edo.pk).exists())
        self.assertFalse(Episode.objects.filter(anime_id=self.edo.pk).exists())
        self.assertFalse(Image.objects.filter(pk=image.pk).exists())
        self.assertFalse(os.path.exists(thumbnail_path))
        self.assertFalse(os.path.exists(original_path))
        # The unrelated series' cuts are untouched.
        self.assertEqual(
            set(Image.objects.values_list('pk', flat=True)),
            {self.img_neon.pk, self.img_rooftop.pk},
        )

    def test_delete_empty_series_removes_its_episodes(self):
        res = self.client.delete(f'/api/anime/{self.garden.pk}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT, res.content)
        self.assertFalse(Anime.objects.filter(pk=self.garden.pk).exists())
        self.assertFalse(Episode.objects.filter(pk=self.garden_ep1.pk).exists())

    def test_delete_series_reports_cuts_whose_drive_deletion_fails(self):
        from unittest import mock

        from gdrive.exceptions import GoogleAPIError

        def fake_remove(image):
            if image.pk == self.img_shrine.pk:
                raise GoogleAPIError(code='GOOGLE_ERROR', message='drive down')
            image.delete()

        with mock.patch('archive.views.remove_image', fake_remove):
            res = self.client.delete(f'/api/anime/{self.edo.pk}/')

        self.assertEqual(res.status_code, status.HTTP_502_BAD_GATEWAY, res.content)
        body = res.json()
        self.assertEqual(body['deleted'], [str(self.img_rain.pk)])
        self.assertEqual(body['failed'], [{
            'id': str(self.img_shrine.pk),
            'code': 'GOOGLE_ERROR',
            'message': 'drive down',
        }])
        self.assertEqual(body['detail'], '1 cut(s) could not be deleted.')
        # The successful cut is gone; the failed cut keeps its series alive.
        self.assertFalse(Image.objects.filter(pk=self.img_rain.pk).exists())
        self.assertTrue(Image.objects.filter(pk=self.img_shrine.pk).exists())
        self.assertTrue(Anime.objects.filter(pk=self.edo.pk).exists())

    def test_create_episode(self):
        res = self.client.post('/api/episodes/', {
            'animeId': str(self.garden.pk),
            'season': 2,
            'number': 1,
            'title': 'Second Cour',
            'airDate': '2026-01-15',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        body = res.json()
        self.assertEqual(body['animeId'], str(self.garden.pk))
        self.assertEqual(body['season'], 2)
        self.assertEqual(body['number'], 1)
        self.assertEqual(body['title'], 'Second Cour')
        self.assertEqual(body['airDate'], '2026-01-15')
        self.assertEqual(body['screenshotCount'], 0)

    def test_create_episode_defaults_and_validation(self):
        res = self.client.post(
            '/api/episodes/', {'animeId': str(self.garden.pk), 'number': 5}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['season'], 1)
        self.assertEqual(res.json()['title'], '')
        self.assertIsNone(res.json()['airDate'])

        res = self.client.post(
            '/api/episodes/', {'animeId': str(self.garden.pk), 'number': 1}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('number', res.json())
        res = self.client.post(
            '/api/episodes/', {'animeId': '999999', 'number': 2}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('animeId', res.json())
        res = self.client.post('/api/episodes/', {'number': 2}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('animeId', res.json())
        res = self.client.post(
            '/api/episodes/', {'animeId': str(self.garden.pk), 'number': 0}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('number', res.json())

    def test_update_episode_and_validation(self):
        res = self.client.patch(
            f'/api/episodes/{self.garden_ep1.pk}/',
            {'title': 'Garden Pilot', 'number': 3},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['title'], 'Garden Pilot')
        self.assertEqual(res.json()['number'], 3)

        res = self.client.patch(
            f'/api/episodes/{self.edo_eps[0].pk}/', {'number': 2}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('number', res.json())
        res = self.client.patch(
            f'/api/episodes/{self.garden_ep1.pk}/',
            {'animeId': str(self.edo.pk)},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('animeId', res.json())

    def test_delete_episode_keeps_cuts_unfiled(self):
        res = self.client.delete(f'/api/episodes/{self.edo_eps[0].pk}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT, res.content)
        self.assertFalse(Episode.objects.filter(pk=self.edo_eps[0].pk).exists())
        image = Image.objects.get(pk=self.img_rain.pk)
        self.assertIsNone(image.episode_id)
        self.assertEqual(image.anime_id, self.edo.pk)


class CollectionTests(ArchiveBase):
    def test_collections_list_with_screenshot_ids(self):
        collections = self.get_list('/api/collections/')
        self.assertEqual(len(collections), 2)
        cinematic = next(c for c in collections if c['name'] == 'Favourite Cinematic Cuts')
        self.assertEqual(
            set(cinematic['screenshotIds']),
            {str(self.img_rain.pk), str(self.img_neon.pk)},
        )

    def test_create_collection_starts_empty(self):
        res = self.client.post(
            '/api/collections/', {'name': 'Smoke Vault', 'description': 'temp'}, format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['screenshotIds'], [])

    def test_update_collection(self):
        res = self.client.patch(
            f'/api/collections/{self.empty_collection.pk}/',
            {'name': 'Background Art 2'}, format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['name'], 'Background Art 2')

    def test_delete_collection(self):
        res = self.client.delete(f'/api/collections/{self.empty_collection.pk}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Collection.objects.filter(pk=self.empty_collection.pk).exists())
        # Deleting a collection must not delete its frames.
        self.assertTrue(Image.objects.filter(pk=self.img_rain.pk).exists())

    def test_add_and_remove_image(self):
        vault_id = self.client.post(
            '/api/collections/', {'name': 'Smoke Vault'}, format='json',
        ).json()['id']

        res = self.client.post(
            f'/api/collections/{vault_id}/add_image/',
            {'imageId': str(self.img_shrine.pk)}, format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['screenshotIds'], [str(self.img_shrine.pk)])

        res = self.client.post(
            f'/api/collections/{vault_id}/remove_image/',
            {'imageId': str(self.img_shrine.pk)}, format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['screenshotIds'], [])


class CollectionVisibilityTests(ArchiveBase):
    """Private collections are owner-only; shared ones are visible to both members."""

    def _names(self, query=''):
        res = self.client.get(f'/api/collections/{query}')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        return {item['name'] for item in res.json()}

    def _create_private(self, name='Secret Vault'):
        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            '/api/collections/',
            {'name': name, 'visibility': 'private'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        return res.json()

    def test_collections_payload_includes_visibility_defaulting_shared(self):
        collections = self.get_list('/api/collections/')
        self.assertEqual(
            {c['visibility'] for c in collections}, {'shared'}
        )

    def test_anonymous_private_create_is_rejected(self):
        self.client.force_authenticate(user=None)
        res = self.client.post(
            '/api/collections/',
            {'name': 'Hidden Vault', 'visibility': 'private'},
            format='json',
        )
        self.assertIn(
            res.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
            res.content,
        )
        self.assertFalse(Collection.objects.filter(name='Hidden Vault').exists())

    def test_private_collection_is_visible_only_to_its_owner(self):
        created = self._create_private()
        self.assertEqual(created['visibility'], 'private')
        collection = Collection.objects.get(pk=created['id'])
        self.assertEqual(collection.owner_id, self.owner.pk)

        self.assertIn('Secret Vault', self._names())
        self.assertIn('Favourite Cinematic Cuts', self._names())

        self.client.force_authenticate(user=self.collab)
        self.assertNotIn('Secret Vault', self._names())
        self.assertIn('Favourite Cinematic Cuts', self._names())

        self.client.force_authenticate(user=self.owner)
        self.assertIn('Secret Vault', self._names())

    def test_private_collection_is_hidden_from_other_member_and_anonymous_detail(self):
        created = self._create_private()
        path = f"/api/collections/{created['id']}/"

        for user in (None, self.collab):
            self.client.force_authenticate(user=user)
            self.assertEqual(
                self.client.get(path).status_code, status.HTTP_404_NOT_FOUND
            )
            # Anonymous mutations fail the auth gate; the other member gets
            # the same 404 as a missing shelf.
            expected = (
                (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
                if user is None
                else (status.HTTP_404_NOT_FOUND,)
            )
            self.assertIn(
                self.client.patch(path, {'name': 'Nope'}, format='json').status_code,
                expected,
            )
            self.assertIn(self.client.delete(path).status_code, expected)
            self.assertIn(
                self.client.post(
                    f'{path}add_image/',
                    {'imageId': str(self.img_shrine.pk)},
                    format='json',
                ).status_code,
                expected,
            )
        self.assertTrue(Collection.objects.filter(pk=created['id']).exists())

    def test_owner_can_edit_and_share_a_private_collection(self):
        created = self._create_private()
        path = f"/api/collections/{created['id']}/"
        self.client.force_authenticate(user=self.owner)
        res = self.client.patch(
            path, {'name': 'Renamed Vault', 'visibility': 'shared'}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['name'], 'Renamed Vault')
        self.assertEqual(body['visibility'], 'shared')

        # Now visible to the other member and to anonymous requests.
        self.client.force_authenticate(user=self.collab)
        self.assertIn('Renamed Vault', self._names())
        self.client.force_authenticate(user=None)
        self.assertIn('Renamed Vault', self._names())

        # And the owner can make it private again.
        self.client.force_authenticate(user=self.owner)
        res = self.client.patch(path, {'visibility': 'private'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['visibility'], 'private')

    def test_other_member_cannot_privatise_a_members_shared_collection(self):
        path = f'/api/collections/{self.cinematic.pk}/'
        self.client.force_authenticate(user=self.collab)
        res = self.client.patch(path, {'visibility': 'private'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('visibility', res.json())
        self.cinematic.refresh_from_db()
        self.assertEqual(self.cinematic.visibility, Collection.SHARED)
        self.assertEqual(self.cinematic.owner_id, self.owner.pk)

    def test_member_making_an_ownerless_shared_collection_private_claims_it(self):
        # Legacy ownerless shelves still exist in the data; an anonymous
        # create is no longer possible, so build one directly.
        collection = Collection.objects.create(name='Ownerless Shelf')
        path = f'/api/collections/{collection.pk}/'

        self.client.force_authenticate(user=self.collab)
        res = self.client.patch(path, {'visibility': 'private'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        collection.refresh_from_db()
        self.assertEqual(collection.visibility, Collection.PRIVATE)
        self.assertEqual(collection.owner_id, self.collab.pk)

        self.client.force_authenticate(user=None)
        self.assertNotIn('Ownerless Shelf', self._names())
        self.client.force_authenticate(user=self.owner)
        self.assertNotIn('Ownerless Shelf', self._names())

    def test_anonymous_cannot_privatise_an_ownerless_collection(self):
        collection = Collection.objects.create(name='Ownerless Shelf')
        self.client.force_authenticate(user=None)
        res = self.client.patch(
            f'/api/collections/{collection.pk}/',
            {'visibility': 'private'},
            format='json',
        )
        self.assertIn(
            res.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
            res.content,
        )
        collection.refresh_from_db()
        self.assertEqual(collection.visibility, Collection.SHARED)
        self.assertIsNone(collection.owner_id)

    def test_invalid_visibility_value_is_rejected(self):
        res = self.client.post(
            '/api/collections/',
            {'name': 'Bad Visibility', 'visibility': 'secret'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertFalse(Collection.objects.filter(name='Bad Visibility').exists())

    def test_screenshot_collection_filter_hides_private_membership(self):
        created = self._create_private('Private Reel')
        collection_id = created['id']
        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            f'/api/collections/{collection_id}/add_image/',
            {'imageId': str(self.img_shrine.pk)},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)

        url = f'/api/screenshots/?collectionId={collection_id}'
        self.assertEqual(len(self.client.get(url).json()), 1)

        self.client.force_authenticate(user=self.collab)
        self.assertEqual(self.client.get(url).json(), [])
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(url).json(), [])

        # Shared collection membership stays visible to everyone.
        shared_url = f'/api/screenshots/?collectionId={self.cinematic.pk}'
        self.assertEqual(
            {s['id'] for s in self.client.get(shared_url).json()},
            {str(self.img_rain.pk), str(self.img_neon.pk)},
        )

    def test_search_and_export_exclude_private_collections_for_non_owners(self):
        # Export is a staff-only tool, so both members need staff access for
        # the visibility assertions below to be about ownership, not permission.
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.collab.is_staff = True
        self.collab.save(update_fields=['is_staff'])
        self._create_private('Secret Search Shelf')

        self.client.force_authenticate(user=None)
        hits = self.client.get('/api/search/?q=Secret').json()
        self.assertNotIn('collection', {hit['type'] for hit in hits})
        # Export stays behind the staff gate for anonymous callers.
        res = self.client.get('/api/export/')
        self.assertIn(
            res.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

        self.client.force_authenticate(user=self.collab)
        hits = self.client.get('/api/search/?q=Secret').json()
        self.assertNotIn('collection', {hit['type'] for hit in hits})
        res = self.client.get('/api/export/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        exported = json.loads(b''.join(res.streaming_content).decode('utf-8'))
        self.assertNotIn('Secret Search Shelf', {c['name'] for c in exported['collections']})

        self.client.force_authenticate(user=self.owner)
        hits = self.client.get('/api/search/?q=Secret').json()
        self.assertIn('Secret Search Shelf', {
            hit['title'] for hit in hits if hit['type'] == 'collection'
        })
        res = self.client.get('/api/export/')
        exported = json.loads(b''.join(res.streaming_content).decode('utf-8'))
        self.assertIn('Secret Search Shelf', {c['name'] for c in exported['collections']})

    def test_admin_overview_collection_count_matches_visibility(self):
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.collab.is_staff = True
        self.collab.save(update_fields=['is_staff'])
        self._create_private('Secret Count Shelf')
        self.client.force_authenticate(user=None)
        self.assertIn(
            self.client.get('/api/admin/overview/').status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(self.client.get('/api/admin/overview/').json()['counts']['collections'], 3)
        self.client.force_authenticate(user=self.collab)
        self.assertEqual(self.client.get('/api/admin/overview/').json()['counts']['collections'], 2)

    def test_import_malformed_visibility_falls_back_with_a_warning(self):
        # Import is a staff-only data-management tool.
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        payload = {
            'anime': [], 'episodes': [], 'tags': [], 'images': [],
            'collections': [
                {'name': 'List Visibility', 'visibility': ['private']},
                {'name': 'Object Visibility', 'visibility': {'value': 'private'}},
            ],
        }
        res = self.client.post('/api/import/', payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        for name in ('List Visibility', 'Object Visibility'):
            collection = Collection.objects.get(name=name)
            self.assertEqual(collection.visibility, Collection.SHARED)
            self.assertEqual(collection.owner_id, self.owner.pk)
        self.assertEqual(
            sum('unknown visibility' in warning for warning in body['warnings']), 2
        )

    def test_import_visibility_rules(self):
        # Import is a staff-only data-management tool.
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.collab.is_staff = True
        self.collab.save(update_fields=['is_staff'])
        payload = {
            'anime': [], 'episodes': [], 'tags': [], 'images': [],
            'collections': [
                {'name': 'Imported Private', 'description': 'mine', 'visibility': 'private'},
            ],
        }
        # Anonymous imports are rejected outright.
        self.client.force_authenticate(user=None)
        res = self.client.post('/api/import/', payload, format='json')
        self.assertIn(
            res.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
            res.content,
        )
        self.assertFalse(Collection.objects.filter(name='Imported Private').exists())

        # A signed-in import keeps the collection private and owned.
        self.client.force_authenticate(user=self.owner)
        res = self.client.post('/api/import/', {
            **payload,
            'collections': [
                {'name': 'Owner Private Import', 'description': 'mine', 'visibility': 'private'},
            ],
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        owned = Collection.objects.get(name='Owner Private Import')
        self.assertEqual(owned.visibility, Collection.PRIVATE)
        self.assertEqual(owned.owner_id, self.owner.pk)

        # Another member's import cannot match or mutate a private shelf.
        self.client.force_authenticate(user=self.collab)
        res = self.client.post('/api/import/', {
            **payload,
            'collections': [
                {'name': 'Owner Private Import', 'description': 'tampered', 'visibility': 'shared'},
            ],
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        owned.refresh_from_db()
        self.assertEqual(owned.description, 'mine')
        self.assertEqual(owned.visibility, Collection.PRIVATE)
        self.assertEqual(owned.owner_id, self.owner.pk)


class CollectionCoverTests(ArchiveBase):
    """Collection cover upload, replace, remove and cleanup paths."""

    def _png_upload(self, name='cover.png', size=(2400, 1800)):
        return SimpleUploadedFile(
            name, make_png(name, size).getvalue(), content_type='image/png'
        )

    def _create_with_cover(self, name='Cover Vault', upload=None):
        res = self.client.post(
            '/api/collections/',
            {'name': name, 'cover': upload or self._png_upload()},
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        return res

    def _create_drive_connection(self, google_account_id='g-owner-cover'):
        from gdrive.models import GoogleDriveConnection

        return GoogleDriveConnection.objects.create(
            user=self.owner,
            google_account_id=google_account_id,
            google_email='owner@example.com',
            drive_folder_id='folder-owner-cover',
            is_connected=True,
        )

    def _fake_drive_upload(self, uploaded, file_ids):
        from types import SimpleNamespace

        from gdrive.models import Screenshot as DriveScreenshot

        pending = list(file_ids)

        def fake_upload(connection, user, file_obj, filename, mime_type,
                        description='', tags='', series_name=''):
            file_obj.seek(0)
            payload = file_obj.read()
            file_obj.seek(0)
            google_file_id = pending.pop(0)
            uploaded.append({
                'connection': connection,
                'user': user,
                'filename': filename,
                'mime_type': mime_type,
                'description': description,
                'series_name': series_name,
                'payload': payload,
                'google_file_id': google_file_id,
            })
            DriveScreenshot.objects.create(
                connection=connection,
                uploaded_by=user,
                google_file_id=google_file_id,
                filename=filename,
                mime_type=mime_type,
                status='available',
            )
            return SimpleNamespace(google_file_id=google_file_id)

        return fake_upload

    def test_create_collection_with_local_cover_and_list_returns_it(self):
        res = self._create_with_cover(name='Local Cover Vault')
        body = res.json()
        self.assertTrue(body['coverUrl'].startswith('http'))
        self.assertIn('/media/collection-covers/', body['coverUrl'])

        collection = Collection.objects.get(pk=body['id'])
        self.assertTrue(collection.cover_file)
        self.assertTrue(collection.cover_file.name.startswith('collection-covers/'))
        self.assertTrue(collection.cover_file.name.endswith(('.avif', '.webp')))
        self.assertTrue(
            collection.cover_file.storage.exists(collection.cover_file.name)
        )
        self.assertEqual(collection.cover_drive_file_id, '')
        self.assertIsNone(collection.cover_image)
        self.assertEqual(collection.cover_url, '')

        rows = self.get_list('/api/collections/')
        row = next(item for item in rows if item['id'] == body['id'])
        self.assertEqual(row['coverUrl'], body['coverUrl'])

    def test_custom_cover_replaces_cover_image_and_cover_url(self):
        collection = Collection.objects.create(
            name='Composite Cover', owner=self.owner,
            cover_url='https://example.com/old-cover.jpg',
            cover_image=self.img_rain,
        )
        res = self.client.patch(
            f'/api/collections/{collection.pk}/',
            {'cover': self._png_upload('new-cover.png')},
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        collection.refresh_from_db()
        self.assertIsNone(collection.cover_image)
        self.assertEqual(collection.cover_url, '')
        self.assertTrue(collection.cover_file)
        self.assertIn('/media/collection-covers/', res.json()['coverUrl'])
        # The referenced archive Image itself is never deleted.
        self.assertTrue(Image.objects.filter(pk=self.img_rain.pk).exists())

    def test_replace_local_cover_removes_old_file(self):
        created = self._create_with_cover(name='Replaceable Vault').json()
        collection = Collection.objects.get(pk=created['id'])
        old_name = collection.cover_file.name
        old_path = collection.cover_file.path
        self.assertTrue(os.path.exists(old_path))

        res = self.client.patch(
            f'/api/collections/{collection.pk}/',
            {'cover': self._png_upload('replacement.png', size=(1200, 900))},
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertNotEqual(body['coverUrl'], created['coverUrl'])
        self.assertIn('/media/collection-covers/', body['coverUrl'])

        collection.refresh_from_db()
        self.assertTrue(collection.cover_file)
        self.assertNotEqual(collection.cover_file.name, old_name)
        self.assertTrue(
            collection.cover_file.storage.exists(collection.cover_file.name)
        )
        self.assertFalse(os.path.exists(old_path))

    def test_remove_cover_clears_fields_and_deletes_file(self):
        created = self._create_with_cover(name='Removable Vault').json()
        collection = Collection.objects.get(pk=created['id'])
        old_name = collection.cover_file.name
        old_path = collection.cover_file.path
        self.assertTrue(os.path.exists(old_path))

        res = self.client.patch(
            f'/api/collections/{collection.pk}/',
            {'removeCover': True}, format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['coverUrl'], '')

        collection.refresh_from_db()
        self.assertFalse(collection.cover_file)
        self.assertEqual(collection.cover_drive_file_id, '')
        self.assertIsNone(collection.cover_image)
        self.assertEqual(collection.cover_url, '')
        self.assertFalse(os.path.exists(old_path))
        self.assertFalse(collection.cover_file.storage.exists(old_name))

    def test_cover_wins_over_remove_cover(self):
        created = self._create_with_cover(name='Both Vault').json()
        collection = Collection.objects.get(pk=created['id'])
        res = self.client.patch(
            f'/api/collections/{collection.pk}/',
            {'removeCover': 'true', 'cover': self._png_upload('wins.png')},
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        collection.refresh_from_db()
        self.assertTrue(collection.cover_file)
        self.assertIn('/media/collection-covers/', res.json()['coverUrl'])

    def test_invalid_or_corrupt_cover_rejected_without_changes(self):
        bad_mime = SimpleUploadedFile(
            'notes.txt', b'not an image', content_type='text/plain'
        )
        res = self.client.post(
            '/api/collections/',
            {'name': 'Rejected Vault', 'cover': bad_mime},
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('cover', res.json())
        self.assertFalse(Collection.objects.filter(name='Rejected Vault').exists())

        corrupt = SimpleUploadedFile(
            'broken.png', b'definitely not a png', content_type='image/png'
        )
        res = self.client.post(
            '/api/collections/',
            {'name': 'Rejected Corrupt Vault', 'cover': corrupt},
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('cover', res.json())
        self.assertFalse(
            Collection.objects.filter(name='Rejected Corrupt Vault').exists()
        )

        created = self._create_with_cover(name='Stable Vault').json()
        collection = Collection.objects.get(pk=created['id'])
        old_name = collection.cover_file.name
        old_path = collection.cover_file.path
        bad_update = SimpleUploadedFile(
            'broken.png', b'not an image', content_type='image/png'
        )
        res = self.client.patch(
            f'/api/collections/{collection.pk}/',
            {'name': 'Changed Name', 'cover': bad_update},
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('cover', res.json())
        collection.refresh_from_db()
        self.assertEqual(collection.name, 'Stable Vault')
        self.assertEqual(collection.cover_file.name, old_name)
        self.assertTrue(os.path.exists(old_path))

    def test_oversized_cover_rejected(self):
        big = SimpleUploadedFile(
            'big-cover.png', b'x' * (2 * 1024 * 1024), content_type='image/png'
        )
        with override_settings(MAX_UPLOAD_SIZE_MB=1):
            res = self.client.post(
                '/api/collections/',
                {'name': 'Too Big Vault', 'cover': big},
                format='multipart',
            )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        body = res.json()
        self.assertIn('cover', body)
        self.assertIn('Maximum upload size is 1 MB.', str(body['cover']))
        self.assertFalse(Collection.objects.filter(name='Too Big Vault').exists())

    def test_local_cover_falls_back_to_webp(self):
        from unittest import mock

        from archive import covers

        with mock.patch.object(covers, 'COVER_FORMATS', (covers.COVER_FORMATS[1],)):
            res = self._create_with_cover(name='WebP Vault')
        collection = Collection.objects.get(pk=res.json()['id'])
        self.assertTrue(collection.cover_file.name.endswith('.webp'))
        self.assertTrue(
            collection.cover_file.storage.exists(collection.cover_file.name)
        )

    def test_drive_backed_cover_stores_id_and_signed_preview(self):
        from unittest import mock

        from gdrive import services as drive_services

        self.client.force_authenticate(user=self.owner)
        connection = self._create_drive_connection()
        uploaded = []
        fake_upload = self._fake_drive_upload(uploaded, ['cover-drive-1'])

        with mock.patch('gdrive.services.upload_screenshot', fake_upload):
            res = self._create_with_cover(name='Drive Cover Vault')

        self.assertEqual(len(uploaded), 1)
        call = uploaded[0]
        self.assertEqual(call['connection'].pk, connection.pk)
        self.assertEqual(call['user'].pk, self.owner.pk)
        self.assertTrue(call['filename'].endswith(('.avif', '.webp')))
        self.assertIn(call['mime_type'], {'image/avif', 'image/webp'})
        self.assertEqual(call['description'], 'Collection cover: Drive Cover Vault')
        self.assertEqual(call['series_name'], 'Collection Covers')

        body = res.json()
        self.assertIn(
            '/api/drive/files/cover-drive-1/preview/?exp=', body['coverUrl']
        )
        self.assertIn('&sig=', body['coverUrl'])

        collection = Collection.objects.get(pk=body['id'])
        self.assertEqual(collection.cover_drive_file_id, 'cover-drive-1')
        self.assertFalse(collection.cover_file)
        self.assertIsNone(collection.cover_image)
        self.assertEqual(collection.cover_url, '')

        cached = drive_services.get_cached_drive_path('cover-drive-1')
        self.assertIsNotNone(cached)
        self.assertEqual(cached.read_bytes(), call['payload'])

        with mock.patch(
            'gdrive.services.download_screenshot',
            return_value=iter([b'remote-bytes']),
        ) as download:
            preview = self.client.get(body['coverUrl'])
            self.assertEqual(preview.status_code, status.HTTP_200_OK)
            self.assertEqual(
                b''.join(preview.streaming_content), call['payload']
            )
        self.assertEqual(download.call_count, 0)

    def test_orphaned_drive_cover_does_not_render_broken_url(self):
        from gdrive.models import Screenshot as DriveScreenshot

        self.client.force_authenticate(user=self.owner)
        self._create_drive_connection()
        collection = Collection.objects.create(
            name='Orphan Cover Vault', cover_drive_file_id='cover-orphan-1'
        )
        # No available Screenshot row backs this id -> must not emit a
        # signed URL. The stored pointer is preserved so a repaired sync
        # can make the cover servable again.
        res = self.client.get(f'/api/collections/{collection.pk}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['coverUrl'], '')
        collection.refresh_from_db()
        self.assertEqual(collection.cover_drive_file_id, 'cover-orphan-1')

        # An available row makes the signed URL render again.
        from gdrive.models import GoogleDriveConnection

        DriveScreenshot.objects.create(
            connection=GoogleDriveConnection.objects.get(user=self.owner),
            uploaded_by=self.owner,
            google_file_id='cover-orphan-1',
            filename='cover.avif',
            mime_type='image/avif',
            status='available',
        )
        collection.cover_drive_file_id = 'cover-orphan-1'
        collection.save(update_fields=['cover_drive_file_id'])
        res = self.client.get(f'/api/collections/{collection.pk}/')
        self.assertIn(
            '/api/drive/files/cover-orphan-1/preview/?exp=', res.json()['coverUrl']
        )

    def test_drive_reauth_required_rolls_back_update(self):
        self.client.force_authenticate(user=self.owner)
        connection = self._create_drive_connection()
        connection.reauth_required = True
        connection.save(update_fields=['reauth_required'])

        res = self.client.patch(
            f'/api/collections/{self.empty_collection.pk}/',
            {
                'name': 'Should Not Persist',
                'cover': self._png_upload('reauth.png'),
            },
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED, res.content)
        self.assertEqual(res.json()['code'], 'GOOGLE_REAUTH_REQUIRED')
        self.empty_collection.refresh_from_db()
        self.assertEqual(self.empty_collection.name, 'Background Art')
        self.assertFalse(self.empty_collection.cover_file)
        self.assertEqual(self.empty_collection.cover_drive_file_id, '')

    def test_drive_quota_exceeded_rolls_back_collection_and_drive_row(self):
        from unittest import mock

        from gdrive.exceptions import StorageQuotaExceeded
        from gdrive.models import Screenshot as DriveScreenshot

        self.client.force_authenticate(user=self.owner)
        self._create_drive_connection()

        def failing_upload(connection, user, file_obj, filename, mime_type,
                           description='', tags='', series_name=''):
            DriveScreenshot.objects.create(
                connection=connection,
                uploaded_by=user,
                google_file_id='cover-quota-1',
                filename=filename,
                mime_type=mime_type,
                status='available',
            )
            raise StorageQuotaExceeded()

        with mock.patch('gdrive.services.upload_screenshot', failing_upload):
            res = self.client.post(
                '/api/collections/',
                {'name': 'Quota Vault', 'cover': self._png_upload('quota.png')},
                format='multipart',
            )
        self.assertEqual(res.status_code, 507, res.content)
        self.assertEqual(res.json()['code'], 'STORAGE_QUOTA_EXCEEDED')
        self.assertFalse(Collection.objects.filter(name='Quota Vault').exists())
        self.assertFalse(
            DriveScreenshot.objects.filter(google_file_id='cover-quota-1').exists()
        )

    def test_delete_collection_removes_local_cover_file(self):
        created = self._create_with_cover(name='Deletable Vault').json()
        collection = Collection.objects.get(pk=created['id'])
        cover_path = collection.cover_file.path
        self.assertTrue(os.path.exists(cover_path))

        res = self.client.delete(f'/api/collections/{collection.pk}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Collection.objects.filter(pk=collection.pk).exists())
        self.assertFalse(os.path.exists(cover_path))
        self.assertTrue(Image.objects.filter(pk=self.img_rain.pk).exists())

    def test_delete_collection_cleans_up_drive_cover(self):
        from unittest import mock

        self.client.force_authenticate(user=self.owner)
        self._create_drive_connection()
        uploaded = []
        with mock.patch(
            'gdrive.services.upload_screenshot',
            self._fake_drive_upload(uploaded, ['cover-drive-del']),
        ):
            created = self._create_with_cover(name='Drive Delete Vault').json()

        with mock.patch('gdrive.services.delete_screenshot') as delete_shot:
            res = self.client.delete(f"/api/collections/{created['id']}/")

        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        delete_shot.assert_called_once()
        shot = delete_shot.call_args[0][0]
        self.assertEqual(shot.google_file_id, 'cover-drive-del')
        self.assertEqual(
            delete_shot.call_args.kwargs.get('folder_name'), 'Collection Covers'
        )
        self.assertFalse(Collection.objects.filter(pk=created['id']).exists())

    def test_delete_collection_survives_drive_cleanup_failure(self):
        from unittest import mock

        self.client.force_authenticate(user=self.owner)
        self._create_drive_connection()
        uploaded = []
        with mock.patch(
            'gdrive.services.upload_screenshot',
            self._fake_drive_upload(uploaded, ['cover-drive-fail-del']),
        ):
            created = self._create_with_cover(name='Drive Fail Delete Vault').json()

        with mock.patch(
            'gdrive.services.delete_screenshot',
            side_effect=RuntimeError('drive down'),
        ):
            res = self.client.delete(f"/api/collections/{created['id']}/")

        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Collection.objects.filter(pk=created['id']).exists())

    def test_replace_drive_cover_cleans_up_old_drive_asset(self):
        from unittest import mock

        self.client.force_authenticate(user=self.owner)
        self._create_drive_connection()
        uploaded = []
        fake_upload = self._fake_drive_upload(
            uploaded, ['cover-drive-old', 'cover-drive-new']
        )
        with mock.patch('gdrive.services.upload_screenshot', fake_upload):
            created = self._create_with_cover(name='Drive Replace Vault').json()
            with mock.patch('gdrive.services.delete_screenshot') as delete_shot:
                res = self.client.patch(
                    f"/api/collections/{created['id']}/",
                    {'cover': self._png_upload('drive-replacement.png')},
                    format='multipart',
                )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertIn(
            '/api/drive/files/cover-drive-new/preview/?exp=',
            res.json()['coverUrl'],
        )
        collection = Collection.objects.get(pk=created['id'])
        self.assertEqual(collection.cover_drive_file_id, 'cover-drive-new')
        self.assertFalse(collection.cover_file)
        delete_shot.assert_called_once()
        shot = delete_shot.call_args[0][0]
        self.assertEqual(shot.google_file_id, 'cover-drive-old')
        self.assertEqual(
            delete_shot.call_args.kwargs.get('folder_name'), 'Collection Covers'
        )


class SearchTests(ArchiveBase):
    def test_search_finds_screenshot_by_title_and_tag(self):
        results = self.get_list('/api/search/?q=neon')
        self.assertTrue(any(r['type'] == 'screenshot' for r in results))
        hits = self.get_list('/api/search/?q=rain')
        self.assertTrue(any(r['type'] == 'screenshot' and r['title'] == 'Rain on Stone' for r in hits))

    def test_search_finds_anime(self):
        results = self.get_list('/api/search/?q=edo')
        self.assertTrue(any(r['type'] == 'anime' for r in results))

    def test_search_empty_query_returns_nothing(self):
        self.assertEqual(self.get_list('/api/search/?q='), [])


class ScreenshotWriteTests(ArchiveBase):
    def test_patch_updates_metadata(self):
        res = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {'title': 'Renamed Frame', 'favourite': True}, format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['title'], 'Renamed Frame')
        self.assertIs(res.json()['favourite'], True)
        self.img_shrine.refresh_from_db()
        self.assertEqual(self.img_shrine.title, 'Renamed Frame')

    def test_patch_sets_and_clears_episode_title(self):
        res = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {'episodeTitle': 'Under the Lantern'}, format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['episodeTitle'], 'Under the Lantern')
        self.img_shrine.episode.refresh_from_db()
        self.assertEqual(self.img_shrine.episode.title, 'Under the Lantern')

        # Omitting episodeTitle leaves the reel title untouched.
        res = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {'title': 'Renamed Again'}, format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['episodeTitle'], 'Under the Lantern')

        cleared = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {'episodeTitle': ''}, format='json',
        )
        self.assertEqual(cleared.status_code, status.HTTP_200_OK, cleared.content)
        self.assertEqual(cleared.json()['episodeTitle'], '')

    def test_patch_episode_title_applies_to_new_reel(self):
        res = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {
                'seriesName': 'Brand New Series',
                'season': 2,
                'episodeNumber': 3,
                'episodeTitle': 'A New Reel',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['episodeTitle'], 'A New Reel')
        new_anime = Anime.objects.get(title='Brand New Series')
        episode = Episode.objects.get(anime=new_anime, season=2, number=3)
        self.assertEqual(episode.title, 'A New Reel')

    def test_patch_bumps_updated_at_but_not_uploaded_at(self):
        before = self.client.get(f'/api/screenshots/{self.img_shrine.pk}/').json()
        time.sleep(0.02)
        res = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {'title': 'Modified stamp'}, format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertGreater(body['updatedAt'], before['updatedAt'])
        self.assertEqual(body['uploadedAt'], before['uploadedAt'])

    def test_patch_updates_full_metadata_and_clears_lists(self):
        res = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {
                'title': 'Renamed Frame',
                'sceneTitle': 'Under the lantern',
                'notes': 'A quiet moment.',
                'timecode': '12:34',
                'characters': ['Ren', 'Yuki'],
                'tags': ['shrine', 'night'],
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['title'], 'Renamed Frame')
        self.assertEqual(body['sceneTitle'], 'Under the lantern')
        self.assertEqual(body['notes'], 'A quiet moment.')
        self.assertEqual(body['timecode'], '12:34')
        self.assertEqual(body['characters'], ['Ren', 'Yuki'])
        self.assertEqual(sorted(body['tags']), ['night', 'shrine'])

        cleared = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {
                'title': '', 'sceneTitle': '', 'notes': '', 'timecode': '',
                'characters': [], 'tags': [],
            },
            format='json',
        )
        self.assertEqual(cleared.status_code, status.HTTP_200_OK, cleared.content)
        body = cleared.json()
        self.assertEqual(body['title'], '')
        self.assertEqual(body['sceneTitle'], '')
        self.assertEqual(body['notes'], '')
        self.assertEqual(body['timecode'], '')
        self.assertEqual(body['characters'], [])
        self.assertEqual(body['tags'], [])

    def test_toggle_favourite_flips_both_ways(self):
        res = self.client.post(f'/api/screenshots/{self.img_shrine.pk}/toggle_favourite/')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertIs(res.json()['favourite'], True)
        res = self.client.post(f'/api/screenshots/{self.img_shrine.pk}/toggle_favourite/')
        self.assertIs(res.json()['favourite'], False)

    def test_patch_moves_cut_to_new_series_type_and_reel(self):
        old_episode_id = self.img_shrine.episode_id
        res = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {
                'seriesName': 'Brand New Series',
                'mediaType': 'movie',
                'season': 2,
                'episodeNumber': 3,
                'coverUrl': 'https://example.com/brand-cover.jpg',
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        new_anime = Anime.objects.get(title='Brand New Series')
        self.assertEqual(new_anime.media_type, Anime.MOVIE)
        self.assertEqual(new_anime.cover_url, 'https://example.com/brand-cover.jpg')
        new_episode = Episode.objects.get(anime=new_anime, season=2, number=3)
        self.assertEqual(body['animeId'], str(new_anime.pk))
        self.assertEqual(body['episodeId'], str(new_episode.pk))
        self.assertEqual(body['season'], 2)
        self.assertEqual(body['episodeNumber'], 3)
        self.img_shrine.refresh_from_db()
        self.assertEqual(self.img_shrine.anime_id, new_anime.pk)
        self.assertEqual(self.img_shrine.episode_id, new_episode.pk)
        # The old series still has other cuts; its now-empty episode is pruned.
        self.assertTrue(Anime.objects.filter(pk=self.edo.pk).exists())
        self.assertFalse(Episode.objects.filter(pk=old_episode_id).exists())

    def test_patch_rejects_a_cover_url_longer_than_the_column(self):
        long_cover = 'https://example.com/' + 'a' * 250
        res = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {'seriesName': 'Overlong Cover Series', 'coverUrl': long_cover},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('coverUrl', res.json())
        self.assertFalse(Anime.objects.filter(title='Overlong Cover Series').exists())
        self.img_shrine.refresh_from_db()
        self.assertEqual(self.img_shrine.anime_id, self.edo.pk)

    def test_patch_moving_only_cut_prunes_old_series(self):
        old_series = Anime.objects.create(title='Old Solo Series')
        old_episode = Episode.objects.create(anime=old_series, season=1, number=1)
        cut = Image.objects.create(
            anime=old_series, episode=old_episode, title='Solo Cut',
            uploaded_by=self.owner,
        )
        res = self.client.patch(
            f'/api/screenshots/{cut.pk}/',
            {
                'seriesName': 'New Solo Series',
                'mediaType': 'ova',
                'season': 1,
                'episodeNumber': 4,
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertFalse(Anime.objects.filter(pk=old_series.pk).exists())
        self.assertFalse(Episode.objects.filter(pk=old_episode.pk).exists())
        new_series = Anime.objects.get(title='New Solo Series')
        self.assertEqual(new_series.media_type, Anime.OVA)
        cut.refresh_from_db()
        self.assertEqual(cut.anime_id, new_series.pk)
        self.assertEqual(cut.episode.number, 4)

    def test_patch_updates_existing_series_type_by_alt_title(self):
        self.edo.alt_title = 'Edo no Kage'
        self.edo.save(update_fields=['alt_title'])
        res = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {
                'seriesName': 'Edo no Kage',
                'mediaType': 'ona',
                'season': self.edo_eps[1].season,
                'episodeNumber': self.edo_eps[1].number,
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.edo.refresh_from_db()
        self.assertEqual(self.edo.media_type, Anime.ONA)
        self.assertEqual(res.json()['animeId'], str(self.edo.pk))

    def test_patch_rejects_blank_series_name(self):
        res = self.client.patch(
            f'/api/screenshots/{self.img_shrine.pk}/',
            {'seriesName': '   '},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)


class CustomCoverTests(ArchiveBase):
    def setUp(self):
        super().setUp()
        self.audio = Image.objects.create(
            anime=self.edo, episode=self.edo_eps[0], title='Ending Theme',
            mime_type='audio/mpeg', duration_seconds=90,
            original_url='https://example.com/theme.mp3',
        )
        self.frame = Image.objects.create(
            anime=self.edo, episode=self.edo_eps[0], title='A Frame',
            mime_type='image/jpeg',
            original_url='https://example.com/frame.jpg',
        )

    def _cover_upload(self):
        buffer = io.BytesIO()
        PILImage.new('RGB', (800, 1000), (120, 40, 90)).save(buffer, format='PNG')
        return SimpleUploadedFile('cover.png', buffer.getvalue(), 'image/png')

    def test_set_and_clear_custom_cover(self):
        res = self.client.post(
            f'/api/screenshots/{self.audio.pk}/custom-cover/',
            {'file': self._cover_upload()}, format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertTrue(res.json()['customCoverUrl'])
        self.audio.refresh_from_db()
        self.assertTrue(self.audio.custom_cover)
        self.assertTrue(self.audio.custom_cover_thumbnail)

        res = self.client.delete(f'/api/screenshots/{self.audio.pk}/custom-cover/')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['customCoverUrl'], '')
        self.audio.refresh_from_db()
        self.assertFalse(self.audio.custom_cover)
        self.assertFalse(self.audio.custom_cover_thumbnail)

    def test_custom_cover_rejected_for_non_audio_and_non_image(self):
        res = self.client.post(
            f'/api/screenshots/{self.frame.pk}/custom-cover/',
            {'file': self._cover_upload()}, format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)

        bad = SimpleUploadedFile('cover.png', b'not an image', 'image/png')
        res = self.client.post(
            f'/api/screenshots/{self.audio.pk}/custom-cover/',
            {'file': bad}, format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)

    def test_custom_cover_requires_sign_in(self):
        res = self.anon_client.post(
            f'/api/screenshots/{self.audio.pk}/custom-cover/',
            {'file': self._cover_upload()}, format='multipart',
        )
        self.assertIn(res.status_code, (401, 403))

    def test_local_thumbnail_serves_when_canonical_cover_is_missing(self):
        res = self.client.post(
            f'/api/screenshots/{self.audio.pk}/custom-cover/',
            {'file': self._cover_upload()}, format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.audio.refresh_from_db()
        self.audio.custom_cover.storage.delete(self.audio.custom_cover.name)

        detail = self.client.get(f'/api/screenshots/{self.audio.pk}/')
        self.assertEqual(detail.status_code, status.HTTP_200_OK, detail.content)
        payload = detail.json()
        self.assertIn('/media/', payload['customCoverUrl'])
        self.assertEqual(payload['thumbUrl'], payload['customCoverUrl'])
        self.assertEqual(payload['thumbGridUrl'], payload['customCoverUrl'])

    def test_custom_cover_url_is_cached_per_object_on_serializer(self):
        from unittest import mock

        from archive.serializers import ImageSerializer

        serializer = ImageSerializer(context={})
        with mock.patch.object(
            ImageSerializer,
            '_resolve_custom_cover_url',
            return_value='https://example.com/cover.jpg',
        ) as resolve:
            self.assertEqual(
                serializer.get_thumbUrl(self.audio),
                'https://example.com/cover.jpg',
            )
            self.assertEqual(
                serializer.get_thumbGridUrl(self.audio),
                'https://example.com/cover.jpg',
            )
            self.assertEqual(
                serializer.get_customCoverUrl(self.audio),
                'https://example.com/cover.jpg',
            )
        resolve.assert_called_once_with(self.audio)

    def _create_drive_connection(self, account_id='g-audio-cover'):
        from gdrive.models import GoogleDriveConnection

        return GoogleDriveConnection.objects.create(
            user=self.owner,
            google_account_id=account_id,
            google_email='owner@example.com',
            drive_folder_id='folder-audio-cover',
            is_connected=True,
        )

    def _fake_drive_upload(self, uploaded, file_ids):
        from types import SimpleNamespace

        from gdrive.models import Screenshot as DriveScreenshot

        pending = list(file_ids)

        def fake_upload(connection, user, file_obj, filename, mime_type,
                        description='', tags='', series_name=''):
            file_obj.seek(0)
            payload = file_obj.read()
            file_obj.seek(0)
            google_file_id = pending.pop(0)
            uploaded.append({
                'connection': connection,
                'user': user,
                'filename': filename,
                'mime_type': mime_type,
                'description': description,
                'series_name': series_name,
                'payload': payload,
                'google_file_id': google_file_id,
            })
            DriveScreenshot.objects.create(
                connection=connection,
                uploaded_by=user,
                google_file_id=google_file_id,
                filename=filename,
                mime_type=mime_type,
                status=DriveScreenshot.AVAILABLE,
            )
            return SimpleNamespace(google_file_id=google_file_id)

        return fake_upload

    def test_drive_backed_custom_cover_lands_in_audio_covers_folder(self):
        from unittest import mock

        from gdrive import services as drive_services

        self.audio.uploaded_by = self.owner
        self.audio.save(update_fields=['uploaded_by'])
        connection = self._create_drive_connection()
        uploaded = []
        with mock.patch(
            'gdrive.services.upload_screenshot',
            self._fake_drive_upload(uploaded, ['audio-cover-drive-1']),
        ):
            res = self.client.post(
                f'/api/screenshots/{self.audio.pk}/custom-cover/',
                {'file': self._cover_upload()}, format='multipart',
            )

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(len(uploaded), 1)
        call = uploaded[0]
        self.assertEqual(call['connection'].pk, connection.pk)
        self.assertEqual(call['user'].pk, self.owner.pk)
        self.assertEqual(call['series_name'], 'Audio Covers')
        self.assertIn(call['mime_type'], {'image/avif', 'image/webp'})
        self.assertEqual(call['description'], 'Audio cover: Ending Theme')

        self.audio.refresh_from_db()
        self.assertEqual(
            self.audio.custom_cover_drive_file_id, 'audio-cover-drive-1'
        )
        self.assertFalse(self.audio.custom_cover)
        self.assertTrue(self.audio.custom_cover_thumbnail)
        cached = drive_services.get_cached_drive_path('audio-cover-drive-1')
        self.assertIsNotNone(cached)
        self.assertEqual(cached.read_bytes(), call['payload'])
        self.assertIn('/media/', res.json()['customCoverUrl'])

        # Another instance without this local thumbnail still gets the chosen
        # cover everywhere via the signed Drive preview.
        self.audio.custom_cover_thumbnail.storage.delete(
            self.audio.custom_cover_thumbnail.name
        )
        detail = self.client.get(f'/api/screenshots/{self.audio.pk}/')
        self.assertEqual(detail.status_code, status.HTTP_200_OK, detail.content)
        for key in ('customCoverUrl', 'thumbUrl', 'thumbGridUrl'):
            self.assertIn(
                '/api/drive/files/audio-cover-drive-1/preview/?exp=',
                detail.json()[key],
            )
        with mock.patch(
            'gdrive.services.download_screenshot',
            return_value=iter([b'remote-bytes']),
        ) as download:
            preview = self.client.get(detail.json()['customCoverUrl'])
            self.assertEqual(preview.status_code, status.HTTP_200_OK)
            self.assertEqual(
                b''.join(preview.streaming_content), call['payload']
            )
        self.assertEqual(download.call_count, 0)

    def test_replacing_and_clearing_drive_cover_cleans_up_drive_assets(self):
        from unittest import mock

        self.audio.uploaded_by = self.owner
        self.audio.save(update_fields=['uploaded_by'])
        self._create_drive_connection()
        uploaded = []
        fake_upload = self._fake_drive_upload(
            uploaded, ['audio-cover-old', 'audio-cover-new']
        )
        with mock.patch('gdrive.services.upload_screenshot', fake_upload):
            first = self.client.post(
                f'/api/screenshots/{self.audio.pk}/custom-cover/',
                {'file': self._cover_upload()}, format='multipart',
            )
            self.assertEqual(first.status_code, status.HTTP_200_OK, first.content)
            self.audio.refresh_from_db()
            old_thumb_path = self.audio.custom_cover_thumbnail.path

            with mock.patch('gdrive.services.delete_screenshot') as delete_shot:
                second = self.client.post(
                    f'/api/screenshots/{self.audio.pk}/custom-cover/',
                    {'file': self._cover_upload()}, format='multipart',
                )
            self.assertEqual(second.status_code, status.HTTP_200_OK, second.content)
            delete_shot.assert_called_once()
            self.assertEqual(
                delete_shot.call_args[0][0].google_file_id, 'audio-cover-old'
            )
            self.assertEqual(
                delete_shot.call_args.kwargs.get('folder_name'), 'Audio Covers'
            )

        self.audio.refresh_from_db()
        self.assertEqual(
            self.audio.custom_cover_drive_file_id, 'audio-cover-new'
        )
        self.assertFalse(os.path.exists(old_thumb_path))
        self.assertTrue(os.path.exists(self.audio.custom_cover_thumbnail.path))
        thumb_path = self.audio.custom_cover_thumbnail.path
        with mock.patch('gdrive.services.delete_screenshot') as delete_shot:
            cleared = self.client.delete(
                f'/api/screenshots/{self.audio.pk}/custom-cover/'
            )
        self.assertEqual(cleared.status_code, status.HTTP_200_OK, cleared.content)
        self.assertEqual(cleared.json()['customCoverUrl'], '')
        delete_shot.assert_called_once()
        self.assertEqual(
            delete_shot.call_args[0][0].google_file_id, 'audio-cover-new'
        )
        self.assertEqual(
            delete_shot.call_args.kwargs.get('folder_name'), 'Audio Covers'
        )
        self.audio.refresh_from_db()
        self.assertEqual(self.audio.custom_cover_drive_file_id, '')
        self.assertFalse(self.audio.custom_cover_thumbnail)
        self.assertFalse(os.path.exists(thumb_path))

    def test_dangling_drive_cover_falls_back_but_keeps_pointer(self):
        from gdrive.models import Screenshot as DriveScreenshot

        self.audio.custom_cover_drive_file_id = 'audio-cover-orphan'
        self.audio.save(update_fields=['custom_cover_drive_file_id'])
        res = self.client.get(f'/api/screenshots/{self.audio.pk}/')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['customCoverUrl'], '')
        self.audio.refresh_from_db()
        self.assertEqual(
            self.audio.custom_cover_drive_file_id, 'audio-cover-orphan'
        )

        connection = self._create_drive_connection()
        DriveScreenshot.objects.create(
            connection=connection,
            uploaded_by=self.owner,
            google_file_id='audio-cover-orphan',
            filename='cover.avif',
            mime_type='image/avif',
            status=DriveScreenshot.AVAILABLE,
        )
        res = self.client.get(f'/api/screenshots/{self.audio.pk}/')
        for key in ('customCoverUrl', 'thumbUrl', 'thumbGridUrl'):
            self.assertIn(
                '/api/drive/files/audio-cover-orphan/preview/?exp=',
                res.json()[key],
            )

    def test_audio_upload_with_cover_lands_in_drive_audio_covers_folder(self):
        from unittest import mock

        self._create_drive_connection()
        uploaded = []
        with mock.patch(
            'gdrive.services.upload_screenshot',
            self._fake_drive_upload(
                uploaded, ['audio-upload-original', 'audio-upload-cover']
            ),
        ):
            res = self.client.post(
                '/api/screenshots/',
                {
                    'original': SimpleUploadedFile(
                        'theme.ogg', b'fake-ogg-bytes', content_type='audio/ogg'
                    ),
                    'animeId': str(self.edo.pk),
                    'title': 'Uploaded Theme',
                    'durationSeconds': '30',
                    'cover': self._cover_upload(),
                },
                format='multipart',
            )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(len(uploaded), 2)
        by_series = {entry['series_name']: entry for entry in uploaded}
        self.assertIn('Audio Covers', by_series)
        self.assertIn(self.edo.title, by_series)
        image = Image.objects.get(pk=res.json()['id'])
        self.assertEqual(
            image.custom_cover_drive_file_id, 'audio-upload-cover'
        )
        self.assertFalse(image.custom_cover)
        self.assertTrue(image.custom_cover_thumbnail)
        self.assertTrue(res.json()['customCoverUrl'])

    def test_backfill_audio_covers_moves_local_cover_to_drive(self):
        from io import StringIO
        from unittest import mock

        from django.core.management import call_command

        self.audio.uploaded_by = self.owner
        self.audio.save(update_fields=['uploaded_by'])
        res = self.client.post(
            f'/api/screenshots/{self.audio.pk}/custom-cover/',
            {'file': self._cover_upload()}, format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.audio.refresh_from_db()
        self.assertTrue(self.audio.custom_cover)
        local_name = self.audio.custom_cover.name
        local_storage = self.audio.custom_cover.storage
        self._create_drive_connection()

        uploaded = []
        with mock.patch(
            'gdrive.services.upload_screenshot',
            self._fake_drive_upload(uploaded, ['audio-cover-backfill']),
        ):
            out = StringIO()
            call_command('backfill_audio_covers', stdout=out)

        self.assertEqual(len(uploaded), 1)
        self.assertEqual(uploaded[0]['series_name'], 'Audio Covers')
        self.assertIn('Moved 1 cover', out.getvalue())
        self.audio.refresh_from_db()
        self.assertEqual(
            self.audio.custom_cover_drive_file_id, 'audio-cover-backfill'
        )
        self.assertFalse(self.audio.custom_cover)
        self.assertTrue(self.audio.custom_cover_thumbnail)
        self.assertFalse(local_storage.exists(local_name))


class SeriesLockTests(ArchiveBase):
    def test_lock_series_name_uses_postgres_advisory_lock(self):
        from unittest import mock

        from archive import ingest

        cursor = mock.MagicMock()
        cursor.__enter__.return_value = cursor
        with mock.patch.object(ingest, 'connection') as conn:
            conn.vendor = 'postgresql'
            conn.cursor.return_value = cursor
            ingest.lock_series_name('  Shadows OF Edo ')
        cursor.execute.assert_called_once_with(
            'SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))',
            ['shadows of edo'],
        )

    def test_lock_series_name_is_noop_without_a_name_or_on_sqlite(self):
        from unittest import mock

        from archive import ingest

        with mock.patch.object(ingest, 'connection') as conn:
            conn.vendor = 'postgresql'
            ingest.lock_series_name('   ')
            conn.cursor.assert_not_called()
            conn.vendor = 'sqlite'
            ingest.lock_series_name('Shadows of Edo')
            conn.cursor.assert_not_called()


class ScreenshotUploadTests(ArchiveBase):
    def test_upload_happy_path(self):
        before = Image.objects.count()
        res = self.upload_frame()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        created = res.json()
        self.assertEqual(Image.objects.count(), before + 1)
        self.assertEqual((created['width'], created['height']), (1600, 1200))
        self.assertEqual(created['characters'], ['Ren'])
        self.assertEqual(sorted(created['tags']), ['smoke', 'testing'])
        # episodeNumber=2 resolved to the real season-1 episode 2 reel.
        self.assertEqual(created['episodeId'], str(self.edo_eps[1].pk))
        self.assertTrue(created['thumbUrl'].startswith('http'))
        # No Drive connection in this fixture: bytes live on the archive disk.
        self.assertEqual(created['storage'], 'local')

        record = Image.objects.get(pk=created['id'])
        self.assertTrue(record.original and record.original.storage.exists(record.original.name))
        self.assertTrue(record.thumbnail and record.thumbnail.storage.exists(record.thumbnail.name))
        self.assertEqual(len(record.checksum_sha256), 64)
        self.assertEqual(ImageLocation.objects.filter(image=record).count(), 2)

    def test_upload_with_episode_id(self):
        res = self.upload_frame(episodeNumber=None, episodeId=str(self.edo_eps[2].pk))
        # episodeNumber=None is dropped by multipart encoding; episodeId wins.
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['episodeId'], str(self.edo_eps[2].pk))

    def test_upload_creates_series_and_reel_from_typed_names(self):
        res = self.upload_frame(
            animeId=None, seriesName='Brand New Show', season=2, episodeNumber=5,
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        created = res.json()

        series = Anime.objects.get(title='Brand New Show')
        self.assertEqual(created['animeId'], str(series.pk))

        episode = Episode.objects.get(pk=created['episodeId'])
        self.assertEqual((episode.anime_id, episode.season, episode.number), (series.pk, 2, 5))

    def test_upload_reuses_existing_series_by_name(self):
        res = self.upload_frame(
            animeId=None, seriesName='shadows of edo', season=1, episodeNumber=1,
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['animeId'], str(self.edo.pk))
        # Case-insensitive match: no duplicate series was created.
        self.assertEqual(Anime.objects.filter(title__iexact='shadows of edo').count(), 1)
        self.assertEqual(res.json()['episodeId'], str(self.edo_eps[0].pk))

    def test_upload_creates_missing_season_reel(self):
        res = self.upload_frame(season=2, episodeNumber=2)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        episode = Episode.objects.get(pk=res.json()['episodeId'])
        self.assertEqual((episode.anime_id, episode.season, episode.number), (self.edo.pk, 2, 2))

    def test_upload_with_episode_title_names_new_reel(self):
        res = self.upload_frame(
            season=2, episodeNumber=7, episodeTitle='  The Long Night  '
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['episodeTitle'], 'The Long Night')
        episode = Episode.objects.get(pk=res.json()['episodeId'])
        self.assertEqual((episode.season, episode.number, episode.title), (2, 7, 'The Long Night'))

    def test_upload_episode_title_requires_episode_number(self):
        before = Image.objects.count()
        res = self.upload_frame(episodeNumber=None, episodeTitle='Orphan Title')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('episodeTitle', res.json())
        self.assertEqual(Image.objects.count(), before)
        self.assertFalse(Episode.objects.filter(title='Orphan Title').exists())

    def test_upload_sets_episode_title_when_blank(self):
        self.edo_eps[1].title = ''
        self.edo_eps[1].save(update_fields=['title'])
        res = self.upload_frame(episodeTitle='Decline in the Rain')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['episodeTitle'], 'Decline in the Rain')
        self.edo_eps[1].refresh_from_db()
        self.assertEqual(self.edo_eps[1].title, 'Decline in the Rain')

    def test_upload_episode_title_never_clobbers_existing(self):
        self.edo_eps[1].title = 'Established Title'
        self.edo_eps[1].save(update_fields=['title'])
        res = self.upload_frame(episodeTitle='Should Not Win')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['episodeTitle'], 'Established Title')
        self.edo_eps[1].refresh_from_db()
        self.assertEqual(self.edo_eps[1].title, 'Established Title')

    def test_upload_without_episode_title_leaves_episode_blank(self):
        res = self.upload_frame(season=3, episodeNumber=9)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['episodeTitle'], '')
        episode = Episode.objects.get(pk=res.json()['episodeId'])
        self.assertEqual(episode.title, '')

    def test_upload_stores_timecode(self):
        res = self.upload_frame(timecode='01:02:03')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['timecode'], '01:02:03')
        self.assertEqual(Image.objects.get(pk=res.json()['id']).timecode, '01:02:03')

    def test_upload_without_timecode_leaves_it_blank(self):
        res = self.upload_frame()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['timecode'], '')

    def test_upload_requires_a_series_name(self):
        res = self.upload_frame(animeId=None, seriesName=None)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('seriesName', res.json())
        self.assertEqual(Image.objects.filter(title='Smoke Frame').count(), 0)

    def test_upload_converts_the_original_to_avif(self):
        res = self.upload_frame()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        record = Image.objects.get(pk=res.json()['id'])
        self.assertEqual(record.mime_type, 'image/avif')
        self.assertTrue(record.original.name.endswith('.avif'), record.original.name)
        # The stored bytes are what the checksum describes, so it is the
        # converted payload — not the uploaded PNG — that is verified.
        stored = record.original.read()
        self.assertEqual(len(record.checksum_sha256), 64)
        self.assertEqual(record.file_size, len(stored))
        self.assertEqual(record.width, 1600)
        self.assertEqual(record.height, 1200)

    def test_upload_falls_back_to_webp_when_avif_unavailable(self):
        from unittest import mock

        from archive import ingest

        only_webp = (ingest.STORAGE_FORMATS[1],)
        with mock.patch.object(ingest, 'STORAGE_FORMATS', only_webp):
            res = self.upload_frame()

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        record = Image.objects.get(pk=res.json()['id'])
        self.assertEqual(record.mime_type, 'image/webp')
        self.assertTrue(record.original.name.endswith('.webp'), record.original.name)

    def test_upload_keeps_every_frame_of_an_animated_image(self):
        animated = SimpleUploadedFile(
            'loop.gif', make_animated_gif().getvalue(), content_type='image/gif')
        res = self.upload_frame(original=animated)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)

        record = Image.objects.get(pk=res.json()['id'])
        with PILImage.open(record.original.path) as stored:
            self.assertEqual(getattr(stored, 'n_frames', 1), 3)

    def test_uploaded_series_shows_up_in_anime_list(self):
        res = self.upload_frame(
            animeId=None, seriesName='Brand New Show', season=2, episodeNumber=5,
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)

        titles = [row['title'] for row in self.get_list('/api/anime/')]
        self.assertIn('Brand New Show', titles)

    def test_delete_removes_files_from_disk(self):
        res = self.upload_frame()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        created_id = res.json()['id']
        record = Image.objects.get(pk=created_id)
        original_path, thumbnail_path = record.original.path, record.thumbnail.path
        self.assertTrue(record.original.storage.exists(record.original.name))

        res = self.client.delete(f'/api/screenshots/{created_id}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Image.objects.filter(pk=created_id).exists())
        self.assertFalse(os.path.exists(original_path))
        self.assertFalse(os.path.exists(thumbnail_path))

    def test_missing_local_files_do_not_emit_broken_urls(self):
        res = self.upload_frame()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        record = Image.objects.get(pk=res.json()['id'])
        record.thumbnail.storage.delete(record.thumbnail.name)
        record.original.storage.delete(record.original.name)

        body = self.client.get(f'/api/screenshots/{record.pk}/').json()
        self.assertEqual(body['thumbUrl'], '')
        self.assertEqual(body['originalUrl'], '')

    def test_missing_thumbnail_falls_back_to_existing_original(self):
        res = self.upload_frame()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        record = Image.objects.get(pk=res.json()['id'])
        record.thumbnail.storage.delete(record.thumbnail.name)

        body = self.client.get(f'/api/screenshots/{record.pk}/').json()
        self.assertIn('/media/originals/', body['thumbUrl'])
        self.assertIn('/media/originals/', body['originalUrl'])

    def test_upload_without_file_rejected(self):
        res = self.client.post(
            '/api/screenshots/', {'animeId': str(self.edo.pk)}, format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertEqual(Image.objects.filter(title='Smoke Frame').count(), 0)

    def test_non_image_file_rejected(self):
        bad = SimpleUploadedFile('notes.txt', b'not an image', content_type='text/plain')
        res = self.client.post(
            '/api/screenshots/',
            {'original': bad, 'animeId': str(self.edo.pk)},
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)

    def test_fake_image_bytes_rejected(self):
        fake = SimpleUploadedFile('frame.png', b'not an image', content_type='image/png')
        res = self.client.post(
            '/api/screenshots/',
            {'original': fake, 'animeId': str(self.edo.pk)},
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)

    def test_upload_too_large_rejected_before_ingest(self):
        big = SimpleUploadedFile(
            'big.png', b'x' * (2 * 1024 * 1024), content_type='image/png')
        with override_settings(MAX_UPLOAD_SIZE_MB=1):
            res = self.client.post(
                '/api/screenshots/',
                {'original': big, 'animeId': str(self.edo.pk)},
                format='multipart',
            )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('original', res.json())

    def test_cross_series_episode_rejected(self):
        res = self.client.post(
            '/api/screenshots/',
            {
                'original': make_png('x.png'),
                'animeId': str(self.edo.pk),
                'episodeId': str(self.garden_ep1.pk),
            },
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)

    def test_upload_defaults_to_screenshot_kind(self):
        res = self.upload_frame()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(res.json()['kind'], 'screenshot')
        self.assertEqual(
            Image.objects.get(pk=res.json()['id']).kind, Image.KIND_SCREENSHOT
        )

    def test_artwork_upload_creates_no_episode(self):
        episodes_before = Episode.objects.count()
        res = self.upload_frame(kind='artwork', episodeNumber=None)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        created = res.json()
        self.assertEqual(created['kind'], 'artwork')
        self.assertIsNone(created['episodeId'])
        self.assertIsNone(created['episodeNumber'])
        self.assertEqual(created['episodeTitle'], '')
        self.assertEqual(Episode.objects.count(), episodes_before)
        self.assertEqual(
            Image.objects.get(pk=created['id']).kind, Image.KIND_ARTWORK
        )

    def test_artwork_upload_ignores_episode_fields(self):
        episodes_before = Episode.objects.count()
        first_episode_title = self.edo_eps[0].title
        res = self.upload_frame(
            kind='artwork',
            episodeNumber=99,
            season=7,
            episodeTitle='Not an episode title',
            episodeId=str(self.edo_eps[0].pk),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        created = res.json()
        self.assertEqual(created['kind'], 'artwork')
        self.assertIsNone(created['episodeId'])
        self.assertIsNone(created['episodeNumber'])
        self.assertEqual(created['episodeTitle'], '')
        self.assertEqual(Episode.objects.count(), episodes_before)
        self.edo_eps[0].refresh_from_db()
        self.assertEqual(self.edo_eps[0].title, first_episode_title)
        self.assertFalse(
            Episode.objects.filter(anime=self.edo, season=7, number=99).exists()
        )

    def test_artwork_upload_creates_new_series_without_episode(self):
        res = self.upload_frame(
            kind='artwork', animeId=None, seriesName='Art Book Show', episodeNumber=None,
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        created = res.json()
        series = Anime.objects.get(title='Art Book Show')
        self.assertEqual(created['animeId'], str(series.pk))
        self.assertEqual(created['kind'], 'artwork')
        self.assertIsNone(created['episodeId'])
        self.assertEqual(series.episodes.count(), 0)

    def test_unfiled_screenshot_keeps_screenshot_kind(self):
        res = self.upload_frame()
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        image = Image.objects.get(pk=res.json()['id'])
        image.episode.delete()
        image.refresh_from_db()
        self.assertIsNone(image.episode_id)
        self.assertEqual(image.kind, Image.KIND_SCREENSHOT)
        body = self.client.get(f'/api/screenshots/{image.pk}/').json()
        self.assertEqual(body['kind'], 'screenshot')

    def test_invalid_kind_rejected(self):
        res = self.upload_frame(kind='video')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('kind', res.json())

    def test_kind_filter_lists_artworks_separately(self):
        res = self.upload_frame(kind='artwork', episodeNumber=None)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        artwork_id = res.json()['id']

        artworks = self.get_list('/api/screenshots/?kind=artwork')
        self.assertEqual([row['id'] for row in artworks], [artwork_id])
        screenshots = self.get_list('/api/screenshots/?kind=screenshot')
        self.assertNotIn(artwork_id, [row['id'] for row in screenshots])
        self.assertEqual(len(screenshots), 4)
        # Episode filtering never includes artworks.
        episode_ids = [
            row['id']
            for row in self.get_list(f'/api/screenshots/?episodeId={self.edo_eps[1].pk}')
        ]
        self.assertNotIn(artwork_id, episode_ids)
        self.assertIn(str(self.img_shrine.pk), episode_ids)

    def test_artwork_patch_rejects_episode_fields(self):
        res = self.upload_frame(kind='artwork', episodeNumber=None)
        artwork_id = res.json()['id']
        bad = self.client.patch(
            f'/api/screenshots/{artwork_id}/',
            {'season': 1, 'episodeNumber': 3},
            format='json',
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST, bad.content)
        ok = self.client.patch(
            f'/api/screenshots/{artwork_id}/', {'title': 'Key Visual'}, format='json',
        )
        self.assertEqual(ok.status_code, status.HTTP_200_OK, ok.content)
        self.assertEqual(ok.json()['kind'], 'artwork')
        self.assertEqual(ok.json()['title'], 'Key Visual')


class MediaUploadTests(ArchiveBase):
    """Browser-transcoded video/audio uploads (issue #147)."""

    def _post_media(self, **extra):
        data = {
            'animeId': str(self.edo.pk),
            'episodeNumber': 2,
            'title': 'Opening Clip',
        }
        data.update(extra)
        return self.client.post('/api/screenshots/', data, format='multipart')

    def test_video_upload_stores_rendition_poster_and_duration(self):
        res = self._post_media(
            original=SimpleUploadedFile(
                'clip.webm', b'fake-webm-bytes', content_type='video/webm'
            ),
            poster=make_png('poster.jpg'),
            durationSeconds='12.5',
            width='640',
            height='360',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        payload = res.json()
        self.assertEqual(payload['mimeType'], 'video/webm')
        self.assertEqual(payload['durationSeconds'], 12.5)
        self.assertEqual((payload['width'], payload['height']), (640, 360))
        image = Image.objects.get(pk=payload['id'])
        self.assertEqual(image.file_size, len(b'fake-webm-bytes'))
        self.assertTrue(image.thumbnail.storage.exists(image.thumbnail.name))
        self.assertTrue(image.thumbnail_grid.storage.exists(image.thumbnail_grid.name))
        titles = [f['title'] for f in self.get_list('/api/screenshots/?media=video')]
        self.assertEqual(titles, ['Opening Clip'])

    def test_audio_upload_without_poster_gets_placeholder_thumbnail(self):
        res = self._post_media(
            title='Theme Track',
            original=SimpleUploadedFile(
                'theme.ogg', b'fake-ogg-bytes', content_type='audio/ogg'
            ),
            durationSeconds='30',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        payload = res.json()
        self.assertEqual(payload['mimeType'], 'audio/ogg')
        self.assertEqual(payload['durationSeconds'], 30.0)
        image = Image.objects.get(pk=payload['id'])
        self.assertTrue(image.thumbnail)
        self.assertTrue(image.thumbnail.storage.exists(image.thumbnail.name))

    def test_audio_upload_uses_series_cover_when_no_poster(self):
        from unittest import mock

        from archive.ingest import _placeholder_thumbnail
        from gdrive.tests.fakes import make_png_bytes

        self.edo.cover_url = 'https://cdn.example/cover.png'
        self.edo.save(update_fields=['cover_url'])
        cover_response = mock.MagicMock()
        cover_response.__enter__.return_value.read.return_value = make_png_bytes()
        cover_response.__enter__.return_value.headers.get.return_value = 'image/png'
        opener = mock.MagicMock()
        opener.open.return_value = cover_response
        public_dns = [(2, 1, 6, '', ('93.184.216.34', 443))]
        with (
            mock.patch('urllib.request.build_opener', return_value=opener) as build,
            mock.patch('socket.getaddrinfo', return_value=public_dns),
        ):
            res = self._post_media(
                title='Cover Track',
                original=SimpleUploadedFile(
                    'track.ogg', b'fake-ogg-bytes', content_type='audio/ogg'
                ),
                durationSeconds='30',
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        build.assert_called_once()
        opener.open.assert_called_once()
        image = Image.objects.get(pk=res.json()['id'])
        with image.thumbnail.storage.open(image.thumbnail.name, 'rb') as handle:
            stored = handle.read()
        self.assertNotEqual(stored, _placeholder_thumbnail().read())

    def test_series_cover_rejects_private_hosts(self):
        import socket
        from unittest import mock

        from archive.ingest import _series_cover_bytes, _validate_cover_url

        self.edo.cover_url = 'http://127.0.0.1/secret.png'
        self.edo.save(update_fields=['cover_url'])
        self.assertIsNone(_series_cover_bytes(self.edo))
        with self.assertRaises(ValueError):
            _validate_cover_url('http://169.254.169.254/latest/meta-data/')
        with self.assertRaises(ValueError):
            _validate_cover_url('https://example.com:8443/x.png')
        with mock.patch(
            'socket.getaddrinfo',
            return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('10.0.0.5', 443))],
        ):
            with self.assertRaises(ValueError):
                _validate_cover_url('https://internal.example/x.png')

    def test_media_upload_rejects_overlong_and_unsupported(self):
        overlong = self._post_media(
            original=SimpleUploadedFile(
                'clip.webm', b'fake-webm-bytes', content_type='video/webm'
            ),
            durationSeconds='999',
        )
        self.assertEqual(overlong.status_code, status.HTTP_400_BAD_REQUEST, overlong.content)
        unsupported = self._post_media(
            original=SimpleUploadedFile(
                'clip.mov', b'fake-mov-bytes', content_type='video/quicktime'
            ),
            durationSeconds='5',
        )
        self.assertEqual(
            unsupported.status_code, status.HTTP_400_BAD_REQUEST, unsupported.content
        )
        missing_duration = self._post_media(
            original=SimpleUploadedFile(
                'clip.webm', b'fake-webm-bytes', content_type='video/webm'
            )
        )
        self.assertEqual(
            missing_duration.status_code, status.HTTP_400_BAD_REQUEST, missing_duration.content
        )
        negative_width = self._post_media(
            original=SimpleUploadedFile(
                'clip.webm', b'fake-webm-bytes', content_type='video/webm'
            ),
            durationSeconds='5',
            width='-5',
        )
        self.assertEqual(
            negative_width.status_code, status.HTTP_400_BAD_REQUEST, negative_width.content
        )


class DriveBackedUploadTests(ArchiveBase):
    """Uploads by a Drive-connected member land in their own Drive."""

    def setUp(self):
        super().setUp()
        from gdrive.models import GoogleDriveConnection

        self.connection = GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-owner',
            google_email='owner@example.com', drive_folder_id='folder-owner',
            is_connected=True,
        )
        # Drive uploads only use the signed-in member's own connection.
        self.client.force_authenticate(user=self.owner)

    def test_upload_goes_to_uploader_drive_and_previews_with_signature(self):
        from types import SimpleNamespace
        from unittest import mock

        from gdrive import services as drive_services
        from gdrive.models import Screenshot as DriveScreenshot

        uploaded = []

        def fake_upload(connection, user, file_obj, filename, mime_type,
                        description='', tags='', series_name=''):
            file_obj.seek(0)
            payload_bytes = file_obj.read()
            file_obj.seek(0)
            uploaded.append((connection, filename, mime_type, series_name, payload_bytes))
            DriveScreenshot.objects.create(
                connection=connection, uploaded_by=user,
                google_file_id='drive-file-1', filename=filename,
                mime_type=mime_type, status='available',
            )
            return SimpleNamespace(google_file_id='drive-file-1')

        with mock.patch('gdrive.services.upload_screenshot', fake_upload):
            res = self.client.post(
                '/api/screenshots/',
                {'original': make_png('frame.png'), 'animeId': str(self.edo.pk)},
                format='multipart',
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(len(uploaded), 1)
        self.assertEqual(uploaded[0][0].pk, self.connection.pk)
        # The converted copy is what lands in Drive, filed under its series.
        self.assertIn(uploaded[0][2], {'image/avif', 'image/webp'})
        self.assertTrue(uploaded[0][1].endswith(('.avif', '.webp')))
        self.assertEqual(uploaded[0][3], self.edo.title)
        expected_bytes = uploaded[0][4]

        # Upload seeds the preview cache with the converted payload so the
        # first preview request never has to hit Google Drive.
        cached = drive_services.get_cached_drive_path('drive-file-1')
        self.assertIsNotNone(cached)
        self.assertEqual(cached.read_bytes(), expected_bytes)

        payload = res.json()
        self.assertIn('/api/drive/files/drive-file-1/preview/?exp=', payload['originalUrl'])
        self.assertIn('&sig=', payload['originalUrl'])
        # Gallery cards use the local derived thumbnail, not the full Drive original.
        self.assertIn('/media/thumbnails/', payload['thumbUrl'])
        self.assertNotIn('/preview/', payload['thumbUrl'])
        self.assertEqual(payload['storage'], 'drive')

        image = Image.objects.get(pk=payload['id'])
        providers = set(image.locations.values_list('storage_account__provider', flat=True))
        self.assertEqual(providers, {StorageAccount.GDRIVE, StorageAccount.LOCAL})
        self.assertTrue(image.thumbnail and image.thumbnail.storage.exists(image.thumbnail.name))

        # Signed preview streams anonymously (gallery <img> sends no cookies),
        # and both requests are served from the seeded disk cache.
        with mock.patch(
            'gdrive.services.download_screenshot', return_value=iter([b'imgbytes'])
        ) as download:
            preview = self.client.get(payload['originalUrl'])
            self.assertEqual(preview.status_code, status.HTTP_200_OK)
            self.assertEqual(b''.join(preview.streaming_content), expected_bytes)
            self.assertIn('public', preview.headers.get('Cache-Control', ''))
            again = self.client.get(payload['originalUrl'])
            self.assertEqual(again.status_code, status.HTTP_200_OK)
            self.assertEqual(b''.join(again.streaming_content), expected_bytes)
        self.assertEqual(download.call_count, 0)

    def test_upload_succeeds_when_preview_cache_seed_fails(self):
        from types import SimpleNamespace
        from unittest import mock

        from gdrive import services as drive_services
        from gdrive.models import Screenshot as DriveScreenshot

        def fake_upload(connection, user, file_obj, filename, mime_type,
                        description='', tags='', series_name=''):
            DriveScreenshot.objects.create(
                connection=connection, uploaded_by=user,
                google_file_id='drive-file-cache-fail', filename=filename,
                mime_type=mime_type, status='available',
            )
            return SimpleNamespace(google_file_id='drive-file-cache-fail')

        with mock.patch('gdrive.services.upload_screenshot', fake_upload), \
                mock.patch(
                    'gdrive.services.store_cached_drive_bytes',
                    side_effect=RuntimeError('cache down'),
                ):
            res = self.client.post(
                '/api/screenshots/',
                {'original': make_png('frame.png'), 'animeId': str(self.edo.pk)},
                format='multipart',
            )

        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        payload = res.json()
        image = Image.objects.get(pk=payload['id'])
        providers = set(image.locations.values_list('storage_account__provider', flat=True))
        self.assertEqual(providers, {StorageAccount.GDRIVE, StorageAccount.LOCAL})
        self.assertEqual(image.locations.count(), 2)
        self.assertIsNone(
            drive_services.get_cached_drive_path('drive-file-cache-fail')
        )

    def test_upload_skips_preview_cache_when_cache_is_disabled(self):
        from gdrive import services as drive_services

        cases = (
            ('drive-file-limit-size', {'DRIVE_PREVIEW_CACHE_MAX_FILE_BYTES': 1}),
            ('drive-file-limit-ttl', {'DRIVE_PREVIEW_CACHE_TTL_SECONDS': 0}),
            ('drive-file-limit-total', {'DRIVE_PREVIEW_CACHE_MAX_BYTES': 0}),
        )
        for file_id, overrides in cases:
            with self.subTest(overrides=overrides):
                with override_settings(**overrides):
                    payload = self._drive_backed_upload(file_id=file_id)
                self.assertTrue(Image.objects.filter(pk=payload['id']).exists())
                self.assertIsNone(drive_services.get_cached_drive_path(file_id))
                self.assertFalse(
                    drive_services._preview_cache_path(file_id).exists()
                )

    def test_upload_without_connection_stays_local(self):
        self.connection.delete()
        res = self.client.post(
            '/api/screenshots/',
            {'original': make_png('frame.png'), 'animeId': str(self.edo.pk)},
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        image = Image.objects.get(pk=res.json()['id'])
        providers = set(image.locations.values_list('storage_account__provider', flat=True))
        self.assertEqual(providers, {StorageAccount.LOCAL})

    def _drive_backed_upload(self, file_id='drive-del-1'):
        from types import SimpleNamespace
        from unittest import mock

        from gdrive.models import Screenshot as DriveScreenshot

        def fake_upload(connection, user, file_obj, filename, mime_type,
                        description='', tags='', series_name=''):
            DriveScreenshot.objects.create(
                connection=connection, uploaded_by=user,
                google_file_id=file_id, filename=filename,
                mime_type=mime_type, status='available',
            )
            return SimpleNamespace(google_file_id=file_id)

        with mock.patch('gdrive.services.upload_screenshot', fake_upload):
            res = self.client.post(
                '/api/screenshots/',
                {'original': make_png('frame.png'), 'animeId': str(self.edo.pk)},
                format='multipart',
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        return res.json()

    @staticmethod
    def _fake_drive_service(deleted, error=None):
        from types import SimpleNamespace

        class _Request:
            def execute(self):
                if error is not None:
                    raise error
                return {}

        class _Files:
            def delete(self, fileId=None, **kwargs):
                deleted.append(fileId)
                return _Request()

        return SimpleNamespace(files=lambda: _Files())

    def test_missing_local_thumbnail_falls_back_to_drive_preview(self):
        payload = self._drive_backed_upload()
        image = Image.objects.get(pk=payload['id'])
        image.thumbnail.storage.delete(image.thumbnail.name)

        body = self.client.get(f'/api/screenshots/{image.pk}/').json()
        self.assertNotIn('/media/', body['thumbUrl'])
        self.assertIn('/api/drive/files/drive-del-1/preview/?exp=', body['thumbUrl'])
        self.assertIn('/api/drive/files/drive-del-1/preview/?exp=', body['originalUrl'])
        self.assertEqual(body['storage'], 'drive')

    def test_delete_removes_drive_file_and_drive_row(self):
        from unittest import mock

        from gdrive.models import Screenshot as DriveScreenshot

        payload = self._drive_backed_upload()
        image_id = payload['id']
        self.assertTrue(
            DriveScreenshot.objects.filter(google_file_id='drive-del-1').exists())

        deleted = []
        fake_service = self._fake_drive_service(deleted)
        with mock.patch('gdrive.services.get_drive_service', lambda conn: fake_service):
            res = self.client.delete(f'/api/screenshots/{image_id}/')

        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT, res.content)
        self.assertEqual(deleted, ['drive-del-1'])
        self.assertFalse(
            DriveScreenshot.objects.filter(google_file_id='drive-del-1').exists())
        self.assertFalse(Image.objects.filter(pk=image_id).exists())
        self.assertFalse(ImageLocation.objects.filter(image_id=image_id).exists())

    def test_delete_passes_series_folder_for_empty_folder_cleanup(self):
        from unittest import mock

        payload = self._drive_backed_upload()
        with mock.patch('gdrive.services.delete_drive_file') as delete_file:
            res = self.client.delete(f"/api/screenshots/{payload['id']}/")

        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT, res.content)
        delete_file.assert_called_once()
        shot = delete_file.call_args.args[0]
        self.assertEqual(shot.google_file_id, 'drive-del-1')
        self.assertEqual(
            delete_file.call_args.kwargs.get('folder_name'), self.edo.title
        )
        self.assertFalse(Image.objects.filter(pk=payload['id']).exists())

    def test_delete_tolerates_a_file_already_gone_from_drive(self):
        from unittest import mock

        from gdrive.models import Screenshot as DriveScreenshot
        from gdrive.tests.fakes import make_http_error

        payload = self._drive_backed_upload()
        image_id = payload['id']

        deleted = []
        fake_service = self._fake_drive_service(
            deleted, error=make_http_error(404, 'notFound', 'File not found'))
        with mock.patch('gdrive.services.get_drive_service', lambda conn: fake_service):
            res = self.client.delete(f'/api/screenshots/{image_id}/')

        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT, res.content)
        self.assertFalse(
            DriveScreenshot.objects.filter(google_file_id='drive-del-1').exists())
        self.assertFalse(Image.objects.filter(pk=image_id).exists())

    def test_delete_drive_failure_leaves_the_archive_row_intact(self):
        from unittest import mock

        from gdrive.models import Screenshot as DriveScreenshot
        from gdrive.tests.fakes import make_http_error

        payload = self._drive_backed_upload()
        image_id = payload['id']

        deleted = []
        fake_service = self._fake_drive_service(
            deleted, error=make_http_error(500, 'backendError', 'Drive is down'))
        with mock.patch('gdrive.services.get_drive_service', lambda conn: fake_service):
            res = self.client.delete(f'/api/screenshots/{image_id}/')

        # A failed Drive deletion must not half-delete the archive entry.
        self.assertEqual(res.status_code, status.HTTP_502_BAD_GATEWAY, res.content)
        self.assertTrue(Image.objects.filter(pk=image_id).exists())
        self.assertTrue(
            DriveScreenshot.objects.filter(google_file_id='drive-del-1').exists())
        self.assertEqual(
            ImageLocation.objects.filter(image_id=image_id).count(), 2)
        self.assertTrue(
            ImageLocation.objects.filter(
                image_id=image_id, storage_account__provider=StorageAccount.GDRIVE
            ).exists()
        )

    def test_backfill_drive_thumbnails_populates_missing_thumbnail(self):
        from unittest import mock

        from django.core.management import call_command
        from gdrive.models import Screenshot as DriveScreenshot
        from gdrive.tests.fakes import make_png_bytes

        image = Image.objects.create(
            anime=self.edo, title='Legacy Drive cut', uploaded_by=self.owner,
            width=64, height=48, mime_type='image/png', file_size=64,
        )
        drive_account = StorageAccount.objects.create(
            owner=self.owner, provider=StorageAccount.GDRIVE,
            account_label='owner@example.com',
            connection_status=StorageAccount.CONNECTED,
        )
        ImageLocation.objects.create(
            image=image, storage_account=drive_account,
            object_key='drive-backfill-1', location_type=ImageLocation.ORIGINAL,
            size_bytes=64,
        )
        DriveScreenshot.objects.create(
            connection=self.connection, uploaded_by=self.owner,
            google_file_id='drive-backfill-1', filename='frame.png',
            mime_type='image/png', file_size=64, status='available',
        )

        with mock.patch(
            'gdrive.services.download_screenshot',
            return_value=iter([make_png_bytes()]),
        ):
            call_command('backfill_drive_thumbnails', stdout=io.StringIO())

        image.refresh_from_db()
        self.assertTrue(image.thumbnail)
        self.assertTrue(image.thumbnail.storage.exists(image.thumbnail.name))
        self.assertTrue(
            ImageLocation.objects.filter(
                image=image,
                storage_account__provider=StorageAccount.LOCAL,
                location_type=ImageLocation.THUMBNAIL,
            ).exists()
        )

    def test_backfill_drive_thumbnails_seeds_preview_cache(self):
        from unittest import mock

        from django.core.management import call_command
        from gdrive import services as drive_services
        from gdrive.tests.fakes import make_png_bytes

        image = self._legacy_drive_image(file_id='drive-backfill-cache')
        payload_bytes = make_png_bytes()

        with mock.patch(
            'gdrive.services.download_screenshot',
            return_value=iter([payload_bytes]),
        ):
            call_command('backfill_drive_thumbnails', stdout=io.StringIO())

        image.refresh_from_db()
        self.assertTrue(image.thumbnail)
        cached = drive_services.get_cached_drive_path('drive-backfill-cache')
        self.assertIsNotNone(cached)
        self.assertEqual(cached.read_bytes(), payload_bytes)

    def _legacy_drive_image(self, file_id='drive-backfill-1'):
        from gdrive.models import Screenshot as DriveScreenshot

        image = Image.objects.create(
            anime=self.edo, title='Legacy Drive cut', uploaded_by=self.owner,
            width=64, height=48, mime_type='image/png', file_size=64,
        )
        drive_account, _ = StorageAccount.objects.get_or_create(
            owner=self.owner, provider=StorageAccount.GDRIVE,
            account_label='owner@example.com',
            defaults={'connection_status': StorageAccount.CONNECTED},
        )
        ImageLocation.objects.create(
            image=image, storage_account=drive_account,
            object_key=file_id, location_type=ImageLocation.ORIGINAL,
            size_bytes=64,
        )
        DriveScreenshot.objects.create(
            connection=self.connection, uploaded_by=self.owner,
            google_file_id=file_id, filename='frame.png',
            mime_type='image/png', file_size=64, status='available',
        )
        return image

    def test_backfill_drive_thumbnails_retries_after_location_failure(self):
        from unittest import mock

        from django.core.management import call_command
        from gdrive.tests.fakes import make_png_bytes

        image = self._legacy_drive_image()
        download = mock.Mock(side_effect=lambda *args, **kwargs: iter([make_png_bytes()]))

        with mock.patch('gdrive.services.download_screenshot', download):
            with mock.patch(
                'archive.management.commands.backfill_drive_thumbnails.'
                'ImageLocation.objects.get_or_create',
                side_effect=RuntimeError('database unavailable'),
            ):
                first_out = io.StringIO()
                first_err = io.StringIO()
                call_command(
                    'backfill_drive_thumbnails',
                    stdout=first_out,
                    stderr=first_err,
                )
            image.refresh_from_db()
            # The failed transaction leaves neither the DB field nor an orphan
            # local thumbnail location behind.
            self.assertFalse(image.thumbnail)
            self.assertFalse(
                ImageLocation.objects.filter(
                    image=image,
                    storage_account__provider=StorageAccount.LOCAL,
                    location_type=ImageLocation.THUMBNAIL,
                ).exists()
            )
            self.assertIn('database unavailable', first_err.getvalue())
            self.assertIn(
                'Backfilled 0 thumbnail(s); skipped 0; failed 1.', first_out.getvalue()
            )

            second_out = io.StringIO()
            call_command(
                'backfill_drive_thumbnails',
                stdout=second_out,
                stderr=io.StringIO(),
            )

        image.refresh_from_db()
        self.assertTrue(image.thumbnail)
        self.assertTrue(image.thumbnail.storage.exists(image.thumbnail.name))
        location = ImageLocation.objects.get(
            image=image,
            storage_account__provider=StorageAccount.LOCAL,
            location_type=ImageLocation.THUMBNAIL,
        )
        self.assertEqual(location.object_key, image.thumbnail.name)
        self.assertEqual(location.size_bytes, image.thumbnail.size)
        self.assertIn('Backfilled 1 thumbnail(s); skipped 0; failed 0.', second_out.getvalue())

    def test_backfill_drive_thumbnails_is_idempotent_for_healthy_image(self):
        from unittest import mock

        from django.core.management import call_command
        from gdrive.tests.fakes import make_png_bytes

        image = self._legacy_drive_image(file_id='drive-backfill-2')
        download = mock.Mock(side_effect=lambda *args, **kwargs: iter([make_png_bytes()]))

        with mock.patch('gdrive.services.download_screenshot', download):
            first_out = io.StringIO()
            call_command('backfill_drive_thumbnails', stdout=first_out, stderr=io.StringIO())
            self.assertIn('Backfilled 1', first_out.getvalue())
            self.assertEqual(download.call_count, 1)

            second_out = io.StringIO()
            call_command('backfill_drive_thumbnails', stdout=second_out, stderr=io.StringIO())

        self.assertEqual(download.call_count, 1)
        self.assertIn('Backfilled 0 thumbnail(s); skipped 0; failed 0.', second_out.getvalue())
        image.refresh_from_db()
        self.assertTrue(image.thumbnail.storage.exists(image.thumbnail.name))

    def test_backfill_drive_thumbnails_regenerates_missing_thumbnail_file(self):
        from unittest import mock

        from django.core.management import call_command
        from gdrive.tests.fakes import make_png_bytes

        image = self._legacy_drive_image(file_id='drive-backfill-3')
        download = mock.Mock(side_effect=lambda *args, **kwargs: iter([make_png_bytes()]))

        with mock.patch('gdrive.services.download_screenshot', download):
            call_command('backfill_drive_thumbnails', stdout=io.StringIO(), stderr=io.StringIO())
            image.refresh_from_db()
            old_name = image.thumbnail.name
            image.thumbnail.storage.delete(old_name)

            out = io.StringIO()
            call_command('backfill_drive_thumbnails', stdout=out, stderr=io.StringIO())

        self.assertEqual(download.call_count, 2)
        self.assertIn('Backfilled 1', out.getvalue())
        image.refresh_from_db()
        self.assertNotEqual(image.thumbnail.name, old_name)
        self.assertTrue(image.thumbnail.storage.exists(image.thumbnail.name))
        self.assertTrue(
            ImageLocation.objects.filter(
                image=image,
                storage_account__provider=StorageAccount.LOCAL,
                location_type=ImageLocation.THUMBNAIL,
                object_key=image.thumbnail.name,
            ).exists()
        )
        self.assertEqual(
            ImageLocation.objects.filter(
                image=image,
                storage_account__provider=StorageAccount.LOCAL,
                location_type=ImageLocation.THUMBNAIL,
            ).count(),
            1,
        )

    def test_bulk_delete_reports_a_failed_drive_cut_and_keeps_it(self):
        from unittest import mock

        from gdrive.tests.fakes import make_http_error

        payload = self._drive_backed_upload()
        image_id = payload['id']

        deleted = []
        fake_service = self._fake_drive_service(
            deleted, error=make_http_error(500, 'backendError', 'Drive is down'))
        with mock.patch('gdrive.services.get_drive_service', lambda conn: fake_service):
            res = self.client.post(
                '/api/screenshots/bulk_delete/', {'imageIds': [image_id]}, format='json')

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['deleted'], [])
        self.assertEqual(len(body['failed']), 1)
        self.assertEqual(body['failed'][0]['id'], image_id)
        self.assertEqual(body['failed'][0]['code'], 'GOOGLE_API_ERROR')
        self.assertTrue(Image.objects.filter(pk=image_id).exists())


class MediaTypeUploadTests(ArchiveBase):
    def test_new_series_uses_picked_media_type(self):
        res = self.client.post(
            '/api/screenshots/',
            {
                'original': make_png('film.png'),
                'seriesName': 'A Film',
                'mediaType': 'movie',
                'episodeNumber': 1,
            },
            format='multipart',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        anime = Anime.objects.get(title='A Film')
        self.assertEqual(anime.media_type, Anime.MOVIE)

        listing = self.client.get('/api/anime/')
        by_title = {row['title']: row for row in listing.json()}
        self.assertEqual(by_title['A Film']['mediaType'], 'movie')
        self.assertEqual(by_title['Shadows of Edo']['mediaType'], 'series')


class AnimeCoverTests(ArchiveBase):
    def _upload(self, **extra):
        data = {
            'original': make_png('frame.png'),
            'episodeNumber': 1,
            **extra,
        }
        return self.client.post('/api/screenshots/', data, format='multipart')

    def test_upload_creates_series_with_anilist_cover(self):
        cover = 'https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx202955-9ESiLpN9AynZ.jpg'
        res = self._upload(
            seriesName='Love Through A Prism', mediaType='ona', coverUrl=cover,
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        anime = Anime.objects.get(title='Love Through A Prism')
        self.assertEqual(anime.cover_url, cover)

        rows = self.get_list('/api/anime/')
        row = next(item for item in rows if item['title'] == 'Love Through A Prism')
        self.assertEqual(row['coverUrl'], cover)

    def test_upload_fills_blank_cover_but_does_not_overwrite_one(self):
        self.edo.cover_url = ''
        self.edo.save(update_fields=['cover_url'])
        first = 'https://s4.anilist.co/file/first-cover.jpg'
        second = 'https://s4.anilist.co/file/second-cover.jpg'

        res = self._upload(seriesName=self.edo.title, coverUrl=first)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.edo.refresh_from_db()
        self.assertEqual(self.edo.cover_url, first)

        res = self._upload(seriesName=self.edo.title, coverUrl=second)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.edo.refresh_from_db()
        self.assertEqual(self.edo.cover_url, first)

    def test_upload_matches_existing_series_by_alt_title(self):
        self.edo.alt_title = 'Edo no Kage'
        self.edo.cover_url = ''
        self.edo.save(update_fields=['alt_title', 'cover_url'])
        cover = 'https://s4.anilist.co/file/edo-cover.jpg'

        res = self._upload(seriesName='Edo no Kage', coverUrl=cover)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        self.assertEqual(Anime.objects.filter(alt_title__iexact='Edo no Kage').count(), 1)
        self.edo.refresh_from_db()
        self.assertEqual(self.edo.cover_url, cover)

    def test_pick_best_media_prefers_exact_title_over_first_result(self):
        from archive.anilist import pick_best_media

        media = [
            {'id': 1, 'title': {'romaji': 'Hori-san to Miyamura-kun', 'english': None},
             'coverImage': {'large': 'https://cover/ova.jpg'}},
            {'id': 2, 'title': {'romaji': 'Horimiya', 'english': 'Horimiya'},
             'coverImage': {'large': 'https://cover/tv.jpg'}},
        ]
        best = pick_best_media('Horimiya', media)
        self.assertEqual(best['id'], 2)

    def test_pick_best_media_handles_abbreviated_title(self):
        from archive.anilist import pick_best_media

        media = [
            {'id': 169755, 'title': {
                'romaji': 'BLEACH: Sennen Kessen-hen - Soukoku-tan',
                'english': 'BLEACH: Thousand-Year Blood War - The Conflict',
            }, 'coverImage': {'large': 'https://cover/conflict.jpg'}},
            {'id': 116674, 'title': {
                'romaji': 'BLEACH: Sennen Kessen-hen',
                'english': 'BLEACH: Thousand-Year Blood War',
            }, 'coverImage': {'large': 'https://cover/tybw.jpg'}},
        ]
        best = pick_best_media('BLEACH TYBW', media)
        self.assertEqual(best['id'], 116674)

    def test_backfill_anime_covers_updates_missing_and_reports_failures(self):
        from unittest import mock

        from archive.anilist import AniListError
        from archive.models import Anime
        from django.core.management import call_command

        Anime.objects.update(cover_url='')
        cover = 'https://s4.anilist.co/file/edo-cover.jpg'

        def fake_fetch(title, alt_title=''):
            if title == self.edo.title:
                return cover
            if title == self.neon.title:
                raise AniListError('AniList could not be reached.')
            return ''

        with mock.patch(
            'archive.management.commands.backfill_anime_covers.fetch_anime_cover',
            side_effect=fake_fetch,
        ):
            out = io.StringIO()
            err = io.StringIO()
            call_command('backfill_anime_covers', stdout=out, stderr=err)

        self.edo.refresh_from_db()
        self.neon.refresh_from_db()
        self.garden.refresh_from_db()
        self.assertEqual(self.edo.cover_url, cover)
        self.assertEqual(self.neon.cover_url, '')
        self.assertEqual(self.garden.cover_url, '')
        self.assertIn('Updated 1 cover(s); skipped 1; failed 1.', out.getvalue())
        self.assertIn('AniList could not be reached.', err.getvalue())


class DataManagementTests(ArchiveBase):
    """Settings ? Data management: export, bulk delete, wipe-all."""

    def setUp(self):
        super().setUp()
        # Wiping the whole archive is a staff-only action.
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.owner)

    def test_export_streams_the_whole_archive_as_json(self):
        res = self.client.get('/api/export/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res['Content-Type'], 'application/json')
        self.assertIn('attachment; filename="animearchive-export-', res['Content-Disposition'])
        self.assertTrue(res.streaming)

        data = json.loads(b''.join(res.streaming_content).decode('utf-8'))
        self.assertIn('exportedAt', data)
        self.assertEqual(len(data['anime']), Anime.objects.count())
        self.assertEqual(len(data['episodes']), Episode.objects.count())
        self.assertEqual(len(data['tags']), Tag.objects.count())
        self.assertEqual(len(data['collections']), Collection.objects.count())
        self.assertEqual(len(data['images']), Image.objects.count())
        self.assertIn('Rain on Stone', {row['title'] for row in data['images']})

    def test_bulk_delete_removes_only_the_listed_cuts(self):
        ids = [str(self.img_rain.pk), str(self.img_shrine.pk)]
        res = self.client.post(
            '/api/screenshots/bulk_delete/', {'imageIds': ids}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(sorted(body['deleted']), sorted(ids))
        self.assertEqual(body['failed'], [])
        self.assertFalse(Image.objects.filter(pk__in=ids).exists())
        self.assertEqual(Image.objects.count(), 2)

    def test_bulk_delete_reports_unknown_ids(self):
        res = self.client.post(
            '/api/screenshots/bulk_delete/',
            {'imageIds': [str(self.img_rain.pk), '999999']},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        body = res.json()
        self.assertEqual(body['deleted'], [str(self.img_rain.pk)])
        self.assertEqual(body['failed'], [
            {'id': '999999', 'code': 'NOT_FOUND', 'message': 'That cut no longer exists.'},
        ])

    def test_bulk_delete_requires_a_non_empty_list(self):
        for payload in ({}, {'imageIds': []}, {'imageIds': 'not-a-list'}):
            res = self.client.post('/api/screenshots/bulk_delete/', payload, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertEqual(Image.objects.count(), 4)

    def test_bulk_delete_processes_duplicate_ids_once(self):
        duplicate = str(self.img_rain.pk)
        res = self.client.post(
            '/api/screenshots/bulk_delete/',
            {'imageIds': [duplicate, duplicate]},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json(), {'deleted': [duplicate], 'failed': []})
        self.assertFalse(Image.objects.filter(pk=duplicate).exists())
        self.assertEqual(Image.objects.count(), 3)

    def test_wipe_rejects_a_non_string_confirmation(self):
        res = self.client.post('/api/screenshots/wipe/', {'confirm': 123}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertEqual(Image.objects.count(), 4)

    def test_wipe_requires_the_confirmation_phrase(self):
        res = self.client.post('/api/screenshots/wipe/', {'confirm': 'yes'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertEqual(Image.objects.count(), 4)

    def test_wipe_deletes_every_cut(self):
        res = self.client.post(
            '/api/screenshots/wipe/', {'confirm': 'DELETE ALL CUTS'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json(), {'deleted': 4, 'failed': []})
        self.assertFalse(Image.objects.exists())


class BulkWorkflowTests(ArchiveBase):
    """Gallery selection bar: bulk favourite and bulk tag."""

    def test_bulk_favourite_stars_listed_cuts_and_leaves_the_flag_alone_elsewhere(self):
        ids = [str(self.img_shrine.pk), str(self.img_rooftop.pk)]
        listed_before = {
            image.pk: image.updated_at for image in Image.objects.filter(pk__in=ids)
        }
        others_before = dict(
            Image.objects.exclude(pk__in=ids).values_list('pk', 'favourite')
        )
        res = self.client.post(
            '/api/screenshots/bulk_favourite/',
            {'imageIds': ids, 'favourite': True},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json(), {'updated': ids, 'missing': []})
        for image in Image.objects.filter(pk__in=ids):
            self.assertTrue(image.favourite)
        # Favourite is a flag, not metadata: updated_at must not move on the
        # listed cuts.
        for pk, stamp in listed_before.items():
            self.assertEqual(Image.objects.get(pk=pk).updated_at, stamp)
        # Unlisted cuts keep their flags.
        self.assertEqual(
            dict(Image.objects.exclude(pk__in=ids).values_list('pk', 'favourite')),
            others_before,
        )

    def test_bulk_favourite_can_clear_the_flag(self):
        res = self.client.post(
            '/api/screenshots/bulk_favourite/',
            {'imageIds': [str(self.img_rain.pk)], 'favourite': False},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json(), {'updated': [str(self.img_rain.pk)], 'missing': []})
        self.assertFalse(Image.objects.get(pk=self.img_rain.pk).favourite)
        self.assertTrue(Image.objects.get(pk=self.img_neon.pk).favourite)

    def test_bulk_favourite_reports_unknown_ids_and_processes_duplicates_once(self):
        rain = str(self.img_rain.pk)
        res = self.client.post(
            '/api/screenshots/bulk_favourite/',
            {'imageIds': [rain, rain, '999999', 'nope'], 'favourite': True},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json(), {'updated': [rain], 'missing': ['999999', 'nope']})

    def test_bulk_favourite_validates_payload(self):
        rain = str(self.img_rain.pk)
        for payload in (
            {},
            {'imageIds': []},
            {'imageIds': 'not-a-list', 'favourite': True},
            {'imageIds': [rain]},
            {'imageIds': [rain], 'favourite': 'yes'},
        ):
            res = self.client.post(
                '/api/screenshots/bulk_favourite/', payload, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, payload)
        # Fixture flag untouched by the rejected requests.
        self.assertFalse(Image.objects.get(pk=self.img_shrine.pk).favourite)

    def test_bulk_tag_adds_tags_and_creates_unknown_names(self):
        ids = [str(self.img_shrine.pk), str(self.img_rooftop.pk)]
        before = Image.objects.get(pk=self.img_shrine.pk).updated_at
        res = self.client.post(
            '/api/screenshots/bulk_tag/',
            {'imageIds': ids, 'tags': ['night', '  sakura ', 'sakura']},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json(), {
            'updated': ids,
            'missing': [],
            'tags': ['night', 'sakura'],
            'mode': 'add',
        })
        rooftop = Image.objects.get(pk=self.img_rooftop.pk)
        self.assertEqual(
            set(rooftop.tags.values_list('name', flat=True)), {'night', 'sakura'})
        self.assertEqual(
            set(Image.objects.get(pk=self.img_shrine.pk).tags.values_list('name', flat=True)),
            {'shrine', 'night', 'sakura'},
        )
        self.assertTrue(Tag.objects.filter(name='sakura').exists())
        # Untouched cuts keep their tags.
        self.assertEqual(
            set(Image.objects.get(pk=self.img_rain.pk).tags.values_list('name', flat=True)),
            {'rain', 'night'},
        )
        # A tag edit is metadata: updated_at moves on the edited cut only.
        shrine = Image.objects.get(pk=self.img_shrine.pk)
        self.assertGreater(shrine.updated_at, before)
        self.assertEqual(
            Image.objects.get(pk=self.img_rain.pk).updated_at,
            self.img_rain.updated_at,
        )

    def test_bulk_tag_removes_tag_links_without_deleting_the_tags(self):
        res = self.client.post(
            '/api/screenshots/bulk_tag/',
            {'imageIds': [str(self.img_rain.pk)], 'tags': ['night', 'shrine'], 'mode': 'remove'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['mode'], 'remove')
        self.assertEqual(
            list(Image.objects.get(pk=self.img_rain.pk).tags.values_list('name', flat=True)),
            ['rain'],
        )
        self.assertTrue(Tag.objects.filter(name='night').exists())
        self.assertTrue(Tag.objects.filter(name='shrine').exists())

    def test_bulk_tag_reports_unknown_ids(self):
        res = self.client.post(
            '/api/screenshots/bulk_tag/',
            {'imageIds': [str(self.img_rain.pk), '999999'], 'tags': ['fresh']},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['updated'], [str(self.img_rain.pk)])
        self.assertEqual(body['missing'], ['999999'])

    def test_bulk_tag_validates_payload(self):
        rain = str(self.img_rain.pk)
        for payload in (
            {'tags': ['fresh']},
            {'imageIds': [], 'tags': ['fresh']},
            {'imageIds': [rain]},
            {'imageIds': [rain], 'tags': 'fresh'},
            {'imageIds': [rain], 'tags': []},
            {'imageIds': [rain], 'tags': ['   ']},
            {'imageIds': [rain], 'tags': ['x' * 101]},
            {'imageIds': [rain], 'tags': ['fresh'], 'mode': 'toggle'},
        ):
            res = self.client.post('/api/screenshots/bulk_tag/', payload, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, payload)
        self.assertFalse(Tag.objects.filter(name='fresh').exists())
        self.assertEqual(
            set(Image.objects.get(pk=self.img_rain.pk).tags.values_list('name', flat=True)),
            {'rain', 'night'},
        )


class AdminOverviewTests(ArchiveBase):
    """GET /api/admin/overview/ — staff-only summary for the in-app /admin page."""

    def setUp(self):
        super().setUp()
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.owner)

    def overview(self):
        res = self.client.get('/api/admin/overview/')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        return res.json(), res.content.decode()

    def make_connection(self, user, email, **kwargs):
        from gdrive.models import GoogleDriveConnection
        return GoogleDriveConnection.objects.create(
            user=user, google_account_id=email, google_email=email, **kwargs)

    def test_overview_reports_counts_storage_members_and_recent_uploads(self):
        data, _body = self.overview()
        self.assertEqual(data['counts'], {
            'cuts': 4,
            'series': 3,
            'episodes': 7,
            'collections': 2,
            'favourites': 2,
            'members': 2,
        })
        self.assertEqual(
            data['storage'], self.client.get('/api/storage/').json())
        self.assertEqual(
            [(m['id'], m['username'], m['role']) for m in data['members']],
            [('u1', 'haruki', 'owner'), ('u2', 'miyu', 'collaborator')],
        )
        for member in data['members']:
            self.assertEqual(member['drive']['status'], 'not_connected')
            self.assertFalse(member['drive']['connected'])
            self.assertFalse(member['drive']['reauthRequired'])
            self.assertIsNone(member['drive']['lastSyncedAt'])
        self.assertEqual(len(data['recentUploads']), 4)
        self.assertIn('Rain on Stone', {cut['title'] for cut in data['recentUploads']})
        self.assertIsNone(data['driveSync'])
        self.assertIsNone(data['backups'])

    def test_overview_reports_member_drive_state_without_tokens(self):
        self.make_connection(
            self.owner, 'haruki@example.com',
            access_token='SECRET-ACCESS', refresh_token='SECRET-REFRESH',
            is_connected=True,
        )
        self.make_connection(self.collab, 'miyu@example.com', reauth_required=True)
        data, body = self.overview()
        by_user = {m['username']: m for m in data['members']}
        self.assertEqual(by_user['haruki']['drive']['status'], 'connected')
        self.assertTrue(by_user['haruki']['drive']['connected'])
        self.assertNotIn('googleEmail', by_user['haruki']['drive'])
        self.assertEqual(by_user['miyu']['drive']['status'], 'reauth_required')
        self.assertTrue(by_user['miyu']['drive']['reauthRequired'])
        self.assertFalse(by_user['miyu']['drive']['connected'])
        # No Google email addresses anywhere in the overview payload.
        self.assertNotIn('haruki@example.com', body)
        self.assertNotIn('miyu@example.com', body)
        for secret in ('SECRET-ACCESS', 'SECRET-REFRESH', 'access_token', 'refresh_token'):
            self.assertNotIn(secret, body)

    def test_overview_clears_stale_reauth_flag_when_credentials_verify(self):
        from unittest import mock

        connection = self.make_connection(
            self.collab, 'miyu@example.com',
            is_connected=True, reauth_required=True,
        )

        def verify(conn):
            # Mirror the real service on the unexpired path: it returns
            # credentials and saves NOTHING — clearing is _drive_state's job.
            return mock.Mock(token='fresh')

        with mock.patch('gdrive.services.get_credentials', side_effect=verify):
            data, _body = self.overview()
        by_user = {m['username']: m for m in data['members']}
        self.assertEqual(by_user['miyu']['drive']['status'], 'connected')
        self.assertFalse(by_user['miyu']['drive']['reauthRequired'])
        connection.refresh_from_db()
        self.assertFalse(connection.reauth_required)

    def test_overview_keeps_reauth_flag_when_verification_fails(self):
        from unittest import mock

        from gdrive.exceptions import GoogleReauthRequired

        self.make_connection(
            self.collab, 'miyu@example.com',
            is_connected=True, reauth_required=True,
        )
        with mock.patch(
            'gdrive.services.get_credentials',
            side_effect=GoogleReauthRequired(),
        ):
            data, _body = self.overview()
        by_user = {m['username']: m for m in data['members']}
        self.assertEqual(by_user['miyu']['drive']['status'], 'reauth_required')
        self.assertTrue(by_user['miyu']['drive']['reauthRequired'])

    def test_overview_includes_sync_and_backup_status_only_when_rows_exist(self):
        from gdrive.models import DriveSyncRecord
        connection = self.make_connection(
            self.owner, 'haruki@example.com', is_connected=True)
        DriveSyncRecord.objects.create(
            connection=connection,
            sync_type=DriveSyncRecord.INCREMENTAL,
            status=DriveSyncRecord.COMPLETED,
            files_processed=12,
            error_count=1,
            last_page_token='SECRET-PAGE-TOKEN',
        )
        location = ImageLocation.objects.filter(image=self.img_rain).first()
        backup = BackupJob.objects.create(
            image=self.img_rain,
            source_location=location,
            destination_account=self.account,
            status=BackupJob.FAILED,
            attempts=2,
            last_error='x' * 400,
        )
        data, body = self.overview()
        self.assertEqual(set(data['driveSync']), {
            'connection', 'syncType', 'status', 'startedAt', 'completedAt',
            'filesProcessed', 'errorCount', 'errorDetails',
        })
        self.assertEqual(data['driveSync']['connection'], 'Haruki')
        self.assertNotIn('haruki@example.com', body)
        self.assertEqual(data['driveSync']['syncType'], 'incremental')
        self.assertEqual(data['driveSync']['status'], 'completed')
        self.assertEqual(data['driveSync']['filesProcessed'], 12)
        self.assertEqual(data['driveSync']['errorCount'], 1)
        self.assertIsInstance(data['driveSync']['startedAt'], str)
        self.assertEqual(data['driveSyncs'], [data['driveSync']])
        self.assertNotIn('SECRET-PAGE-TOKEN', body)
        self.assertEqual(data['backups']['total'], 1)
        self.assertEqual(data['backups']['failed'], 1)
        self.assertEqual(data['backups']['queued'], 0)
        self.assertEqual(data['backups']['running'], 0)
        self.assertEqual(data['backups']['verified'], 0)
        latest = data['backups']['latest']
        self.assertEqual(latest['id'], backup.pk)
        self.assertEqual(latest['imageId'], str(self.img_rain.pk))
        self.assertEqual(latest['imageTitle'], 'Rain on Stone')
        self.assertEqual(latest['status'], 'failed')
        self.assertEqual(latest['attempts'], 2)
        self.assertEqual(len(latest['lastError']), 240)
        self.assertEqual(latest['destination'], 'Local archive disk')
        self.assertTrue(latest['createdAt'])
        self.assertEqual(data['backups']['jobs'], [latest])


class AdminConsoleTests(ArchiveBase):
    """In-app admin console actions: members, backup re-queue, Drive sync."""

    def setUp(self):
        super().setUp()
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.collab.is_staff = True
        self.collab.save(update_fields=['is_staff'])

    def _staff(self, user=None):
        self.client.force_authenticate(user=user or self.owner)

    def _failed_backup(self, **extra):
        location = ImageLocation.objects.filter(image=self.img_rain).first()
        return BackupJob.objects.create(
            image=self.img_rain,
            source_location=location,
            destination_account=self.account,
            status=BackupJob.FAILED,
            attempts=1,
            last_error='drive down',
            **extra,
        )

    def test_member_endpoints_require_staff_authentication(self):
        for client_user, expected in (
            (None, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)),
            ('nonstaff', (status.HTTP_403_FORBIDDEN,)),
        ):
            if client_user == 'nonstaff':
                self.collab.is_staff = False
                self.collab.save(update_fields=['is_staff'])
                self.client.force_authenticate(user=self.collab)
            else:
                self.client.force_authenticate(user=None)
            res = self.client.get('/api/admin/members/')
            self.assertIn(res.status_code, expected)
            res = self.client.patch(
                '/api/admin/members/u2/', {'role': 'owner'}, format='json'
            )
            self.assertIn(res.status_code, expected)

        self._staff()
        res = self.client.get('/api/admin/members/')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        members = res.json()['members']
        self.assertEqual([m['id'] for m in members], ['u1', 'u2'])

    def test_member_patch_updates_role_name_and_staff(self):
        self._staff()
        res = self.client.patch(
            '/api/admin/members/u2/',
            {'role': 'owner', 'name': '  Miyu K.  ', 'isStaff': False},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['role'], 'owner')
        self.assertEqual(body['name'], 'Miyu K.')
        self.assertFalse(body['isStaff'])
        self.collab.refresh_from_db()
        self.assertEqual(self.collab.first_name, 'Miyu K.')
        self.assertFalse(self.collab.is_staff)
        self.assertEqual(Profile.objects.get(user=self.collab).role, Profile.OWNER)

        # Restore staff and demote back to collaborator (another owner remains).
        res = self.client.patch(
            '/api/admin/members/u2/', {'role': 'collaborator', 'isStaff': True}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['role'], 'collaborator')

    def test_member_patch_guards(self):
        self._staff()
        # Cannot demote the only owner.
        res = self.client.patch('/api/admin/members/u1/', {'role': 'collaborator'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('role', res.json())
        # Cannot remove your own staff access.
        res = self.client.patch('/api/admin/members/u1/', {'isStaff': False}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('isStaff', res.json())
        # Validation and unknown member.
        res = self.client.patch('/api/admin/members/u2/', {'role': 'admin'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('role', res.json())
        res = self.client.patch('/api/admin/members/u2/', {'isStaff': 'yes'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('isStaff', res.json())
        res = self.client.patch('/api/admin/members/u2/', {'name': '   '}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('name', res.json())
        res = self.client.patch('/api/admin/members/nope/', {'role': 'owner'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_staff)
        self.assertEqual(Profile.objects.get(user=self.owner).role, Profile.OWNER)

    def test_backup_requeue_requires_staff_and_requeues_failed(self):
        failed = self._failed_backup()
        location = ImageLocation.objects.filter(image=self.img_neon).first()
        verified = BackupJob.objects.create(
            image=self.img_neon,
            source_location=location,
            destination_account=self.account,
            status=BackupJob.VERIFIED,
        )

        self.client.force_authenticate(user=None)
        self.assertIn(
            self.client.post('/api/admin/backups/requeue/', {}, format='json').status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )
        self.collab.is_staff = False
        self.collab.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.collab)
        self.assertEqual(
            self.client.post('/api/admin/backups/requeue/', {}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        failed.refresh_from_db()
        self.assertEqual(failed.status, BackupJob.FAILED)

        self._staff()
        res = self.client.post('/api/admin/backups/requeue/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json(), {'requeued': 1})
        failed.refresh_from_db()
        self.assertEqual(failed.status, BackupJob.QUEUED)
        self.assertEqual(failed.last_error, '')
        self.assertIsNone(failed.completed_at)
        verified.refresh_from_db()
        self.assertEqual(verified.status, BackupJob.VERIFIED)

        # Targeted re-queue and payload validation.
        first = self._failed_backup()
        second = self._failed_backup()
        res = self.client.post(
            '/api/admin/backups/requeue/', {'ids': [second.pk]}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json(), {'requeued': 1})
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, BackupJob.FAILED)
        self.assertEqual(second.status, BackupJob.QUEUED)
        for payload in ({'ids': []}, {'ids': 'not-a-list'}):
            res = self.client.post('/api/admin/backups/requeue/', payload, format='json')
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, payload)

    def test_drive_sync_trigger_requires_staff_and_connection(self):
        from unittest import mock

        self.client.force_authenticate(user=None)
        self.assertIn(
            self.client.post('/api/admin/drive/sync/', {}, format='json').status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

        self._staff()
        res = self.client.post('/api/admin/drive/sync/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertEqual(res.json()['code'], 'GOOGLE_NOT_CONNECTED')

        res = self.client.post(
            '/api/admin/drive/sync/', {'syncType': 'sideways'}, format='json'
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('syncType', res.json())

        from gdrive.models import DriveSyncRecord, GoogleDriveConnection

        connection = GoogleDriveConnection.objects.create(
            user=self.owner,
            google_account_id='g-sync-console',
            google_email='owner@example.com',
            is_connected=True,
        )
        record = DriveSyncRecord.objects.create(
            connection=connection,
            sync_type='incremental',
            status='completed',
            files_processed=4,
            files_updated=3,
            error_count=0,
        )
        with mock.patch(
            'archive.admin_console.gdrive_services.sync_connection',
            return_value=record,
        ) as sync_mock:
            res = self.client.post(
                '/api/admin/drive/sync/', {'syncType': 'incremental'}, format='json'
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.content)
        sync_mock.assert_called_once_with(connection, sync_type='incremental')
        body = res.json()
        self.assertEqual(body['connection'], 'Haruki')
        self.assertEqual(body['syncType'], 'incremental')
        self.assertEqual(body['status'], 'completed')
        self.assertEqual(body['filesProcessed'], 4)
        self.assertEqual(set(body), {
            'connection', 'syncType', 'status', 'startedAt', 'completedAt',
            'filesProcessed', 'errorCount', 'errorDetails',
        })

        connection.reauth_required = True
        connection.save(update_fields=['reauth_required'])
        res = self.client.post('/api/admin/drive/sync/', {}, format='json')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED, res.content)
        self.assertEqual(res.json()['code'], 'GOOGLE_REAUTH_REQUIRED')

    def test_backfill_thumbnails_streams_progress(self):
        from unittest import mock

        from gdrive.models import GoogleDriveConnection, Screenshot as DriveScreenshot
        from gdrive.tests.fakes import make_png_bytes

        image = Image.objects.create(
            anime=self.edo, title='Legacy Drive cut', uploaded_by=self.owner,
            width=64, height=48, mime_type='image/png', file_size=64,
        )
        drive_account = StorageAccount.objects.create(
            owner=self.owner, provider=StorageAccount.GDRIVE,
            account_label='owner@example.com',
            connection_status=StorageAccount.CONNECTED,
        )
        ImageLocation.objects.create(
            image=image, storage_account=drive_account,
            object_key='drive-backfill-stream', location_type=ImageLocation.ORIGINAL,
            size_bytes=64,
        )
        connection = GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-backfill',
            google_email='owner@example.com', is_connected=True,
        )
        DriveScreenshot.objects.create(
            connection=connection, uploaded_by=self.owner,
            google_file_id='drive-backfill-stream', filename='frame.png',
            mime_type='image/png', file_size=64, status='available',
        )

        self._staff()
        with mock.patch(
            'gdrive.services.download_screenshot',
            return_value=iter([make_png_bytes()]),
        ):
            res = self.client.post('/api/admin/thumbnails/backfill/')
            body = b''.join(res.streaming_content)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.get('Cache-Control'), 'no-cache')
        self.assertEqual(res.get('X-Accel-Buffering'), 'no')
        lines = [
            json.loads(line)
            for line in body.decode().splitlines()
            if line.strip()
        ]
        self.assertEqual(lines[0]['total'], 0)
        self.assertIn('Scanning', lines[0]['message'])
        self.assertEqual(lines[1]['total'], 1)
        self.assertEqual(lines[-1]['status'], 'done')
        self.assertEqual(lines[-1]['updated'], 1)
        self.assertEqual(lines[-1]['failed'], 0)

    def test_backfill_thumbnails_skips_avif_originals(self):
        from unittest import mock

        from gdrive.models import GoogleDriveConnection, Screenshot as DriveScreenshot
        from gdrive.tests.fakes import make_png_bytes

        drive_account = StorageAccount.objects.create(
            owner=self.owner, provider=StorageAccount.GDRIVE,
            account_label='owner@example.com',
            connection_status=StorageAccount.CONNECTED,
        )
        connection = GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-backfill-avif',
            google_email='owner@example.com', is_connected=True,
        )
        for n, file_id in enumerate(('drive-backfill-png', 'drive-backfill-avif')):
            image = Image.objects.create(
                anime=self.edo, title=f'Legacy Drive cut {n}', uploaded_by=self.owner,
                width=64, height=48, mime_type='image/png', file_size=64,
            )
            ImageLocation.objects.create(
                image=image, storage_account=drive_account,
                object_key=file_id, location_type=ImageLocation.ORIGINAL,
                size_bytes=64,
            )
            DriveScreenshot.objects.create(
                connection=connection, uploaded_by=self.owner,
                google_file_id=file_id, filename='frame.bin',
                mime_type='image/png', file_size=64, status='available',
            )

        avif_bytes = b'\x00\x00\x00\x18ftypavif' + b'\x00' * 32
        self._staff()
        with mock.patch(
            'gdrive.services.download_screenshot',
            side_effect=[iter([make_png_bytes()]), iter([avif_bytes])],
        ):
            res = self.client.post('/api/admin/thumbnails/backfill/')
            body = b''.join(res.streaming_content)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        lines = [
            json.loads(line)
            for line in body.decode().splitlines()
            if line.strip()
        ]
        self.assertEqual(lines[-1]['status'], 'done')
        self.assertEqual(lines[-1]['updated'], 1)
        self.assertEqual(lines[-1]['skipped'], 1)
        self.assertEqual(lines[-1]['failed'], 0)
        self.assertTrue(any('AVIF' in line['message'] for line in lines))


class ArchiveImportTests(ArchiveBase):
    """Settings > Data management: metadata-only archive import."""

    def setUp(self):
        super().setUp()
        # Export and import are staff-only data-management tools.
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.owner)

    def _export(self):
        res = self.client.get('/api/export/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return json.loads(b''.join(res.streaming_content).decode('utf-8'))

    def _import_file(self, payload):
        raw = json.dumps(payload).encode('utf-8')
        upload = SimpleUploadedFile('export.json', raw, content_type='application/json')
        return self.client.post('/api/import/', {'file': upload}, format='multipart')

    def _import_raw(self, payload):
        return self.client.post(
            '/api/import/', data=json.dumps(payload), content_type='application/json',
        )

    def _delete_archive_contents(self):
        Collection.objects.all().delete()
        Image.objects.all().delete()
        Episode.objects.all().delete()
        Anime.objects.all().delete()
        Tag.objects.all().delete()

    def test_import_preserves_artwork_kind_without_episode(self):
        Image.objects.create(
            anime=self.edo, episode=None, kind=Image.KIND_ARTWORK,
            title='Key Visual', thumb_url='', original_url='',
        )
        exported = self._export()
        row = next(row for row in exported['images'] if row['title'] == 'Key Visual')
        self.assertEqual(row['kind'], 'artwork')
        self.assertIsNone(row['episodeId'])

        self._delete_archive_contents()
        res = self._import_file(exported)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        restored = Image.objects.get(title='Key Visual')
        self.assertEqual(restored.kind, Image.KIND_ARTWORK)
        self.assertIsNone(restored.episode_id)

    def test_import_restores_exported_archive_without_image_bytes(self):
        self.img_rain.notes = 'keep this note'
        self.img_rain.timecode = '01:02'
        self.img_rain.description = 'Rain description'
        self.img_rain.save()
        self.edo.cover_url = 'https://example.com/edo-cover.jpg'
        self.edo.save()
        original_created_at = self.img_rain.created_at
        exported = self._export()

        self._delete_archive_contents()
        self.assertEqual(Image.objects.count(), 0)
        self.assertEqual(ImageLocation.objects.count(), 0)

        res = self._import_file(exported)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()

        self.assertEqual(body['anime'], {'created': 3, 'updated': 0})
        self.assertEqual(body['episodes'], {'created': 7, 'updated': 0})
        self.assertEqual(body['tags'], {'created': 4, 'updated': 0})
        self.assertEqual(body['collections'], {'created': 2, 'updated': 0})
        self.assertEqual(body['images'], {'created': 4, 'updated': 0})
        self.assertEqual(body['warnings'], [])

        self.assertEqual(Anime.objects.count(), 3)
        self.assertEqual(Episode.objects.count(), 7)
        self.assertEqual(Tag.objects.count(), 4)
        self.assertEqual(Collection.objects.count(), 2)
        self.assertEqual(Image.objects.count(), 4)

        edo = Anime.objects.get(title='Shadows of Edo')
        self.assertEqual(edo.description, 'Rain-soaked streets.')
        self.assertEqual(edo.alt_title, 'Edo no Kage')
        self.assertEqual(edo.cover_url, 'https://example.com/edo-cover.jpg')
        self.assertIs(edo.favourite, True)
        self.assertEqual(edo.episodes.count(), 4)

        rain = Image.objects.get(title='Rain on Stone')
        self.assertEqual(rain.anime_id, edo.pk)
        self.assertEqual(rain.episode.number, 1)
        self.assertEqual(rain.scene_title, 'Opening')
        self.assertEqual(rain.characters, ['Ren'])
        self.assertEqual(rain.notes, 'keep this note')
        self.assertEqual(rain.description, 'Rain description')
        self.assertEqual(rain.timecode, '01:02')
        self.assertIs(rain.favourite, True)
        self.assertEqual((rain.width, rain.height), (1600, 1200))
        self.assertEqual(rain.uploaded_by, self.owner)
        self.assertEqual(set(rain.tags.values_list('name', flat=True)), {'rain', 'night'})
        self.assertEqual(rain.created_at, original_created_at)
        # Source URLs are intentionally not imported; placeholder state only.
        self.assertEqual(rain.original_url, '')
        self.assertEqual(rain.thumb_url, '')
        self.assertFalse(rain.original)
        self.assertFalse(rain.thumbnail)

        shrine = Image.objects.get(title='Shrine Lantern')
        self.assertEqual(shrine.uploaded_by, self.collab)

        # Importing metadata never creates storage locations.
        self.assertEqual(ImageLocation.objects.count(), 0)
        self.assertTrue(all(
            image.original_url == '' and image.thumb_url == ''
            for image in Image.objects.all()
        ))

        cinematic = Collection.objects.get(name='Favourite Cinematic Cuts')
        rain_new = Image.objects.get(title='Rain on Stone')
        neon_new = Image.objects.get(title='Neon Alley')
        self.assertEqual(
            set(cinematic.entries.values_list('image_id', flat=True)),
            {rain_new.pk, neon_new.pk},
        )
        collections = self.get_list('/api/collections/')
        row = next(c for c in collections if c['name'] == 'Favourite Cinematic Cuts')
        self.assertEqual(
            set(row['screenshotIds']), {str(rain_new.pk), str(neon_new.pk)}
        )

    def test_import_ignores_instance_local_collection_cover_urls(self):
        payload = {
            'collections': [
                {
                    'id': 'c1',
                    'name': 'Local Cover Shelf',
                    'coverUrl': 'http://testserver/media/collection-covers/abc.avif',
                },
                {
                    'id': 'c2',
                    'name': 'Drive Cover Shelf',
                    'coverUrl': (
                        'http://localhost:8000/api/drive/files/drive-1/preview/'
                        '?exp=1&sig=abc'
                    ),
                },
                {
                    'id': 'c3',
                    'name': 'External Cover Shelf',
                    'coverUrl': 'https://example.com/external-cover.jpg',
                },
            ],
        }
        res = self._import_raw(payload)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(Collection.objects.get(name='Local Cover Shelf').cover_url, '')
        self.assertEqual(Collection.objects.get(name='Drive Cover Shelf').cover_url, '')
        self.assertEqual(
            Collection.objects.get(name='External Cover Shelf').cover_url,
            'https://example.com/external-cover.jpg',
        )

    def test_reimporting_the_same_export_is_idempotent(self):
        exported = self._export()
        self._delete_archive_contents()

        first = self._import_file(exported)
        self.assertEqual(first.status_code, status.HTTP_200_OK, first.content)
        totals = {
            'anime': Anime.objects.count(),
            'episodes': Episode.objects.count(),
            'tags': Tag.objects.count(),
            'collections': Collection.objects.count(),
            'images': Image.objects.count(),
            'members': CollectionImage.objects.count(),
        }
        self.assertTrue(all(value > 0 for value in totals.values()))

        second = self._import_file(exported)
        self.assertEqual(second.status_code, status.HTTP_200_OK, second.content)
        body = second.json()
        for section in ('anime', 'episodes', 'tags', 'collections', 'images'):
            self.assertEqual(body[section]['created'], 0, (section, body))
            self.assertEqual(body[section]['updated'], 0, (section, body))
        self.assertEqual(body['warnings'], [])

        self.assertEqual(Anime.objects.count(), totals['anime'])
        self.assertEqual(Episode.objects.count(), totals['episodes'])
        self.assertEqual(Tag.objects.count(), totals['tags'])
        self.assertEqual(Collection.objects.count(), totals['collections'])
        self.assertEqual(Image.objects.count(), totals['images'])
        self.assertEqual(CollectionImage.objects.count(), totals['members'])

    def test_raw_json_body_import_works(self):
        payload = {
            'anime': [{
                'id': 'raw-a1',
                'title': 'Raw Import Show',
                'mediaType': 'movie',
                'description': 'From a raw JSON request.',
                'coverUrl': 'https://example.com/raw-cover.jpg',
                'favourite': 'true',
            }],
        }
        res = self._import_raw(payload)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['anime'], {'created': 1, 'updated': 0})
        anime = Anime.objects.get(title='Raw Import Show')
        self.assertEqual(anime.media_type, Anime.MOVIE)
        self.assertEqual(anime.description, 'From a raw JSON request.')
        self.assertEqual(anime.cover_url, 'https://example.com/raw-cover.jpg')
        self.assertIs(anime.favourite, True)
        self.assertEqual(Anime.objects.count(), 4)

    def test_invalid_imports_return_400(self):
        # Missing file in a multipart request.
        res = self.client.post('/api/import/', {}, format='multipart')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('file', res.json())

        # Invalid JSON inside an uploaded file.
        bad_file = SimpleUploadedFile(
            'broken.json', b'{not json', content_type='application/json'
        )
        res = self.client.post('/api/import/', {'file': bad_file}, format='multipart')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)

        # Invalid raw JSON, non-object, non-list section, and no known sections.
        cases = [
            '{not json',
            json.dumps([1, 2, 3]),
            json.dumps({'anime': {'title': 'not a list'}}),
            json.dumps({'foo': []}),
            json.dumps({}),
        ]
        for raw in cases:
            res = self.client.generic(
                'POST', '/api/import/', data=raw, content_type='application/json'
            )
            self.assertEqual(
                res.status_code, status.HTTP_400_BAD_REQUEST, (raw, res.content)
            )
        self.assertEqual(Anime.objects.count(), 3)
        self.assertEqual(Image.objects.count(), 4)

    def test_import_file_over_size_limit_is_rejected(self):
        payload = {'anime': [{'id': 'big', 'title': 'Too Big'}]}
        with override_settings(MAX_UPLOAD_SIZE_MB=0):
            res = self._import_file(payload)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('Maximum upload size', res.json()['file'])
        self.assertFalse(Anime.objects.filter(title='Too Big').exists())

    def test_unknown_references_warn_and_skip_only_bad_rows(self):
        payload = {
            'anime': [
                'not-an-object',
                {'id': 'a1', 'title': 'Fresh Series', 'mediaType': 'series'},
            ],
            'episodes': [
                {
                    'id': 'e-bad', 'animeId': 'missing-anime',
                    'number': 1, 'title': 'Orphan Episode',
                },
                {
                    'id': 'e1', 'animeId': 'a1',
                    'number': 1, 'season': 1, 'title': 'Fresh Episode 1',
                },
            ],
            'images': [
                {'id': 'i-bad', 'animeId': 'missing-anime', 'title': 'Orphan Cut'},
                {
                    'id': 'i-bad-episode', 'animeId': 'a1',
                    'episodeId': 'missing-episode',
                    'title': 'Cut Without Episode', 'tags': ['fresh-tag'],
                },
                {
                    'id': 'i1', 'animeId': 'a1', 'episodeId': 'e1',
                    'title': 'Good Cut', 'sceneTitle': 'Scene',
                    'characters': ['A'], 'tags': ['fresh-tag', ''],
                    'favourite': True,
                },
            ],
        }
        res = self._import_raw(payload)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['anime']['created'], 1)
        self.assertEqual(body['episodes']['created'], 1)
        self.assertEqual(body['images']['created'], 2)
        self.assertGreaterEqual(len(body['warnings']), 4)

        fresh = Anime.objects.get(title='Fresh Series')
        self.assertEqual(Episode.objects.filter(anime=fresh).count(), 1)
        episode = Episode.objects.get(anime=fresh, season=1, number=1)
        self.assertEqual(episode.title, 'Fresh Episode 1')
        self.assertFalse(Episode.objects.filter(title='Orphan Episode').exists())
        self.assertFalse(Image.objects.filter(title='Orphan Cut').exists())

        no_episode = Image.objects.get(title='Cut Without Episode')
        self.assertIsNone(no_episode.episode)
        good = Image.objects.get(title='Good Cut')
        self.assertEqual(good.episode_id, episode.pk)
        self.assertEqual(set(good.tags.values_list('name', flat=True)), {'fresh-tag'})
        self.assertTrue(Tag.objects.filter(name='fresh-tag').exists())
        self.assertEqual(body['tags']['created'], 1)
        self.assertEqual(Image.objects.count(), 6)

    def test_merge_updates_existing_series_and_collection_without_removing_members(self):
        exported = self._export()
        edo_row = dict(next(
            row for row in exported['anime'] if row['title'] == 'Shadows of Edo'
        ))
        edo_row['description'] = 'Updated series description.'
        edo_row['coverUrl'] = 'https://example.com/updated-edo-cover.jpg'
        edo_row['mediaType'] = 'series'

        shrine_row = next(
            row for row in exported['images'] if row['title'] == 'Shrine Lantern'
        )
        episode_row = next(
            row for row in exported['episodes']
            if row['id'] == shrine_row['episodeId']
        )
        cinematic_row = dict(next(
            row for row in exported['collections']
            if row['name'] == 'Favourite Cinematic Cuts'
        ))
        cinematic_row['description'] = 'Updated collection description.'
        cinematic_row['coverUrl'] = 'https://example.com/collection-cover.jpg'
        cinematic_row['screenshotIds'] = [shrine_row['id']]

        payload = {
            'anime': [edo_row],
            'episodes': [episode_row],
            'images': [shrine_row],
            'collections': [cinematic_row],
        }
        res = self._import_raw(payload)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['warnings'], [])
        self.assertEqual(body['anime'], {'created': 0, 'updated': 1})
        self.assertEqual(body['collections']['created'], 0)
        self.assertEqual(body['collections']['updated'], 1)
        self.assertEqual(body['images'], {'created': 0, 'updated': 0})

        self.assertEqual(Anime.objects.count(), 3)
        self.edo.refresh_from_db()
        self.assertEqual(self.edo.description, 'Updated series description.')
        self.assertEqual(self.edo.cover_url, 'https://example.com/updated-edo-cover.jpg')

        self.assertEqual(Collection.objects.count(), 2)
        self.cinematic.refresh_from_db()
        self.assertEqual(self.cinematic.description, 'Updated collection description.')
        self.assertEqual(
            self.cinematic.cover_url, 'https://example.com/collection-cover.jpg'
        )
        self.assertEqual(
            set(self.cinematic.entries.values_list('image_id', flat=True)),
            {self.img_rain.pk, self.img_neon.pk, self.img_shrine.pk},
        )
        self.assertEqual(Image.objects.count(), 4)


class DriveAccountSelectionTests(ArchiveBase):
    """Picking the StorageAccount that backs a member's Drive connection."""

    def setUp(self):
        super().setUp()
        from gdrive.models import GoogleDriveConnection

        self.connection = GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-account-selection',
            google_email='owner@example.com', is_connected=True,
        )
        self.reference = f'gdrive-connection:{self.connection.pk}'

    def _drive_account_row(self, **overrides):
        fields = {
            'provider': StorageAccount.GDRIVE,
            'account_label': 'owner@example.com',
            'owner': self.owner,
            'connection_status': StorageAccount.CONNECTED,
        }
        fields.update(overrides)
        return StorageAccount.objects.create(**fields)

    def _drive_accounts(self):
        return StorageAccount.objects.filter(provider=StorageAccount.GDRIVE)

    def test_account_bound_to_another_reference_is_not_reused(self):
        from archive.ingest import _drive_account

        foreign = self._drive_account_row(
            credentials_reference='gdrive-connection:999999'
        )
        account = _drive_account(self.connection, self.owner)

        self.assertNotEqual(account.pk, foreign.pk)
        self.assertEqual(account.credentials_reference, self.reference)
        self.assertEqual(account.account_label, "Haruki's Drive")
        foreign.refresh_from_db()
        self.assertEqual(foreign.credentials_reference, 'gdrive-connection:999999')
        self.assertEqual(self._drive_accounts().count(), 2)

    def test_legacy_owner_account_without_a_reference_is_adopted(self):
        from archive.ingest import _drive_account

        legacy = self._drive_account_row(credentials_reference='')
        account = _drive_account(self.connection, self.owner)

        self.assertEqual(account.pk, legacy.pk)
        legacy.refresh_from_db()
        self.assertEqual(legacy.credentials_reference, self.reference)
        self.assertEqual(self._drive_accounts().count(), 1)

    def test_account_with_the_matching_reference_is_reused(self):
        from archive.ingest import _drive_account

        existing = self._drive_account_row(credentials_reference=self.reference)
        account = _drive_account(self.connection, self.owner)

        self.assertEqual(account.pk, existing.pk)
        self.assertEqual(self._drive_accounts().count(), 1)


class AccountLabelTests(APITestCase):
    """Public storage-account labels never echo a stored Google address."""

    def test_ownerless_legacy_drive_account_gets_a_generic_label(self):
        from archive.labels import account_label

        account = StorageAccount.objects.create(
            provider=StorageAccount.GDRIVE,
            account_label='legacy-secret@example.com',
        )
        self.assertIsNone(account.owner_id)

        label = account_label(account)
        self.assertEqual(label, 'Google Drive')
        self.assertNotIn('legacy-secret@example.com', label)

    def test_owned_drive_and_non_drive_accounts_keep_their_labels(self):
        from archive.labels import account_label

        owner = User.objects.create_user(
            username='haruki', first_name='Haruki'
        )
        owned = StorageAccount.objects.create(
            owner=owner, provider=StorageAccount.GDRIVE,
            account_label='haruki-drive@example.com',
        )
        local = StorageAccount.objects.create(
            owner=owner, provider=StorageAccount.LOCAL,
            account_label='Local archive disk',
        )

        self.assertEqual(account_label(owned), "Haruki's Drive")
        self.assertEqual(account_label(local), 'Local archive disk')
