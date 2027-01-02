"""Full-archive bundle (.zip) export/import tests (issue #113)."""

import hashlib
import io
import json
import os
import zipfile
from pathlib import Path
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.utils import override_settings
from PIL import Image as PILImage
from rest_framework import status

from archive import bundle as bundle_module
from archive.ingest import local_account, set_custom_cover
from archive.models import Anime, Collection, Episode, Image, Tag
from gdrive import services as drive_services
from gdrive.models import GoogleDriveConnection, Screenshot as DriveScreenshot
from storage.models import ImageLocation, StorageAccount

from .tests import ArchiveBase


def png_bytes(color=(200, 60, 40), size=(160, 120)):
    buffer = io.BytesIO()
    PILImage.new('RGB', size, color).save(buffer, format='PNG')
    return buffer.getvalue()


def jpeg_bytes(color=(40, 90, 200), size=(32, 24)):
    buffer = io.BytesIO()
    PILImage.new('RGB', size, color).save(buffer, format='JPEG')
    return buffer.getvalue()


def store_local_bytes(image, payload):
    """Give ``image`` canonical local bytes the way ``ingest_image`` would."""
    with PILImage.open(io.BytesIO(payload)) as probe:
        width, height = probe.size
        mime_type = PILImage.MIME[probe.format]
    suffix = '.png' if mime_type == 'image/png' else '.jpg'
    image.original.save(f'stored-{image.pk}{suffix}', ContentFile(payload), save=False)
    image.thumbnail.save(f'{image.pk}.jpg', ContentFile(jpeg_bytes()), save=False)
    image.mime_type = mime_type
    image.file_size = len(payload)
    image.checksum_sha256 = hashlib.sha256(payload).hexdigest()
    image.width = width
    image.height = height
    image.save()
    account = local_account()
    for location_type, field in (
        (ImageLocation.ORIGINAL, image.original),
        (ImageLocation.THUMBNAIL, image.thumbnail),
    ):
        ImageLocation.objects.get_or_create(
            image=image, storage_account=account, object_key=field.name,
            defaults={
                'location_type': location_type,
                'verification_status': ImageLocation.VERIFIED,
                'size_bytes': field.size,
            },
        )
    return payload


def bundle_bytes(manifest, files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, payload in files.items():
            archive.writestr(path, payload)
        archive.writestr('manifest.json', json.dumps(manifest).encode('utf-8'))
    return buffer.getvalue()


def minimal_manifest(images=(), collections=(), anime=None):
    return {
        'exportedAt': '2026-12-24T00:00:00+00:00',
        'format': 'animearchive-full',
        'version': 1,
        'anime': anime or [{
            'id': 'a1', 'title': 'Bundle Series', 'altTitle': '',
            'mediaType': 'series', 'description': '', 'coverUrl': '',
            'favourite': False,
        }],
        'episodes': [],
        'tags': [],
        'collections': list(collections),
        'images': list(images),
    }


def image_row(image_id, title, ref=None, **extra):
    row = {
        'id': image_id, 'animeId': 'a1', 'episodeId': None,
        'title': title, 'sceneTitle': '', 'characters': [], 'tags': [],
        'notes': '', 'description': '', 'timecode': '', 'favourite': False,
        'width': 160, 'height': 120,
    }
    row.update(extra)
    if ref is not None:
        row['file'] = ref
    return row


def file_ref(path, payload, mime_type='image/png'):
    return {
        'path': path,
        'checksum_sha256': hashlib.sha256(payload).hexdigest(),
        'mimeType': mime_type,
        'size': len(payload),
    }


class BundleExportTests(ArchiveBase):
    """`GET /api/export/?mode=zip` — manifest + files, no secrets."""

    def setUp(self):
        super().setUp()
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.owner)

    def _export_zip(self):
        res = self.client.get('/api/export/?mode=zip')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return res, b''.join(res.streaming_content)

    def _manifest(self, raw):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            return json.loads(archive.read('manifest.json').decode('utf-8')), archive.namelist()

    def test_zip_export_contains_manifest_files_and_no_secrets(self):
        rain_payload = store_local_bytes(self.img_rain, png_bytes((200, 60, 40)))
        neon_payload = store_local_bytes(
            self.img_neon, png_bytes((40, 90, 200), size=(200, 150))
        )
        self.cinematic.cover_file.save(
            'cover.png', ContentFile(png_bytes((90, 200, 90))), save=False
        )
        self.cinematic.save()
        self.empty_collection.cover_image = self.img_shrine
        self.empty_collection.save(update_fields=['cover_image'])

        res, raw = self._export_zip()
        self.assertIn('application/zip', res['Content-Type'])
        self.assertIn('animearchive-bundle-', res['Content-Disposition'])
        manifest, names = self._manifest(raw)

        self.assertEqual(manifest['format'], 'animearchive-full')
        self.assertEqual(manifest['version'], 1)
        self.assertEqual(len(manifest['anime']), Anime.objects.count())
        self.assertEqual(len(manifest['episodes']), Episode.objects.count())
        self.assertEqual(len(manifest['tags']), Tag.objects.count())
        self.assertEqual(len(manifest['collections']), Collection.objects.count())
        self.assertEqual(len(manifest['images']), Image.objects.count())

        rows = {row['title']: row for row in manifest['images']}
        rain_ref = rows['Rain on Stone']['file']
        self.assertIsNotNone(rain_ref)
        self.assertEqual(
            rain_ref['checksum_sha256'],
            hashlib.sha256(rain_payload).hexdigest(),
        )
        self.assertEqual(rain_ref['size'], len(rain_payload))
        self.assertIn(rain_ref['path'], names)
        neon_ref = rows['Neon Alley']['file']
        self.assertIsNotNone(neon_ref)
        self.assertIn(neon_ref['path'], names)
        # Fixtures without readable bytes export metadata-only.
        self.assertIsNone(rows['Shrine Lantern']['file'])
        # Signed/instance URLs are stripped from the bundle.
        self.assertEqual(rows['Rain on Stone']['thumbUrl'], '')
        self.assertEqual(rows['Rain on Stone']['originalUrl'], '')

        cover_row = next(
            c for c in manifest['collections']
            if c['name'] == 'Favourite Cinematic Cuts'
        )
        self.assertIsNotNone(cover_row['coverFile'])
        self.assertIn(cover_row['coverFile']['path'], names)
        empty_row = next(
            c for c in manifest['collections'] if c['name'] == 'Background Art'
        )
        self.assertEqual(empty_row['coverImageId'], str(self.img_shrine.pk))

        manifest_bytes = json.dumps(manifest).encode('utf-8').lower()
        for forbidden in (b'sig=', b'/api/drive/files/', b'testserver/media',
                          b'example.com', b'refresh', b'password'):
            self.assertNotIn(forbidden, manifest_bytes)

        def walk_keys(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    lowered = key.lower()
                    self.assertNotIn('token', lowered)
                    self.assertNotIn('secret', lowered)
                    self.assertNotIn('credential', lowered)
                    walk_keys(value)
            elif isinstance(node, list):
                for item in node:
                    walk_keys(item)

        walk_keys(manifest)

    def test_zip_export_summary_and_unknown_format(self):
        payload = store_local_bytes(self.img_rain, png_bytes())
        res = self.client.get('/api/export/?mode=zip&summary=1')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['format'], 'zip')
        self.assertEqual(body['images'], Image.objects.count())
        self.assertEqual(body['totalBytes'], len(payload))

        res = self.client.get('/api/export/?mode=xml')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)

    def test_zip_export_requires_staff(self):
        res = self.anon_client.get('/api/export/?mode=zip')
        self.assertIn(
            res.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def test_zip_export_reads_drive_bytes_from_cache_and_download(self):
        connection = GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id='g-export',
            google_email='owner@example.com', is_connected=True,
        )
        account = StorageAccount.objects.create(
            owner=self.owner, provider=StorageAccount.GDRIVE,
            account_label='Owner Drive', connection_status=StorageAccount.CONNECTED,
            credentials_reference=f'gdrive-connection:{connection.pk}',
        )
        cached_payload = png_bytes((10, 200, 10))
        DriveScreenshot.objects.create(
            connection=connection, uploaded_by=self.owner,
            google_file_id='drive-cached-1', filename='cached.png',
            mime_type='image/png', status=DriveScreenshot.AVAILABLE,
        )
        drive_services.store_cached_drive_bytes('drive-cached-1', cached_payload)
        ImageLocation.objects.create(
            image=self.img_shrine, storage_account=account,
            object_key='drive-cached-1',
            location_type=ImageLocation.ORIGINAL, size_bytes=len(cached_payload),
        )

        downloaded_payload = png_bytes((10, 10, 200), size=(180, 135))
        DriveScreenshot.objects.create(
            connection=connection, uploaded_by=self.owner,
            google_file_id='drive-download-1', filename='downloaded.png',
            mime_type='image/png', status=DriveScreenshot.AVAILABLE,
        )
        ImageLocation.objects.create(
            image=self.img_rooftop, storage_account=account,
            object_key='drive-download-1',
            location_type=ImageLocation.ORIGINAL,
            size_bytes=len(downloaded_payload),
        )

        def fake_download(shot):
            if shot.google_file_id == 'drive-download-1':
                yield downloaded_payload[:5]
                yield downloaded_payload[5:]

        with mock.patch('gdrive.services.download_screenshot', fake_download):
            _res, raw = self._export_zip()
        manifest, _names = self._manifest(raw)
        rows = {row['title']: row for row in manifest['images']}
        self.assertEqual(
            rows['Shrine Lantern']['file']['checksum_sha256'],
            hashlib.sha256(cached_payload).hexdigest(),
        )
        self.assertEqual(
            rows['Rooftop Signal']['file']['checksum_sha256'],
            hashlib.sha256(downloaded_payload).hexdigest(),
        )


class BundleProgressTests(ArchiveBase):
    """NDJSON progress spool + one-time token download."""

    def setUp(self):
        super().setUp()
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.owner)

    def test_progress_stream_then_token_download_once(self):
        store_local_bytes(self.img_rain, png_bytes((200, 60, 40)))
        res = self.client.get('/api/export/bundle-progress/')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content if hasattr(res, 'content') else '')
        lines = b''.join(res.streaming_content).decode('utf-8').strip().splitlines()
        events = [json.loads(line) for line in lines]
        self.assertEqual(events[0]['stage'], 'metadata')
        self.assertGreaterEqual(events[0]['total'], 1)
        # Resolution reports progress instead of running silently, and the
        # manifest phase is announced before the ready event.
        metadata_done = [
            e['done'] for e in events if e['stage'] == 'metadata' and 'done' in e
        ]
        self.assertEqual(metadata_done, sorted(metadata_done))
        self.assertEqual(metadata_done[-1], events[0]['total'])
        self.assertIn('finalizing', [e['stage'] for e in events])
        self.assertEqual(events[-1]['stage'], 'ready')
        self.assertNotIn('spoolPath', events[-1])
        token = events[-1]['token']

        download = self.client.get(f'/api/export/bundle-download/{token}/')
        self.assertEqual(download.status_code, status.HTTP_200_OK)
        raw = b''.join(download.streaming_content)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            self.assertTrue(any(i.filename == 'manifest.json' for i in infos))
            stored = [i for i in infos if i.filename.startswith('files/')]
            self.assertTrue(stored)
            self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED for i in stored))

        again = self.client.get(f'/api/export/bundle-download/{token}/')
        self.assertEqual(again.status_code, status.HTTP_404_NOT_FOUND)

    def test_progress_requires_staff(self):
        res = self.anon_client.get('/api/export/bundle-progress/')
        self.assertIn(res.status_code, (401, 403))

    def test_download_rejects_bad_token(self):
        res = self.client.get('/api/export/bundle-download/nope.zip/')
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


class BundleImportTests(ArchiveBase):
    """`POST /api/import/` with a bundle ZIP — rows + verified bytes."""

    def setUp(self):
        super().setUp()
        self.owner.is_staff = True
        self.owner.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.owner)

    # -- helpers -------------------------------------------------------------
    def _wipe_rows(self):
        Collection.objects.all().delete()
        Image.objects.all().delete()
        Episode.objects.all().delete()
        Anime.objects.all().delete()
        Tag.objects.all().delete()
        DriveScreenshot.objects.all().delete()

    def _export_source(self):
        payloads = {
            'rain': store_local_bytes(self.img_rain, png_bytes((200, 60, 40))),
            'neon': store_local_bytes(
                self.img_neon, png_bytes((40, 90, 200), size=(200, 150))
            ),
        }
        self.cinematic.cover_file.save(
            'cover.png', ContentFile(png_bytes((90, 200, 90))), save=False
        )
        self.cinematic.save()
        self.empty_collection.cover_image = self.img_shrine
        self.empty_collection.save(update_fields=['cover_image'])
        res = self.client.get('/api/export/?mode=zip')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return b''.join(res.streaming_content), payloads

    def _import_zip(self, raw, name='bundle.zip',
                    content_type='application/zip'):
        upload = SimpleUploadedFile(name, raw, content_type=content_type)
        return self.client.post(
            '/api/import/', {'file': upload}, format='multipart'
        )

    def _fake_drive_upload(self, uploaded, file_ids):
        from types import SimpleNamespace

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

    def _connect_drive(self, account_id='g-import', **kwargs):
        return GoogleDriveConnection.objects.create(
            user=self.owner, google_account_id=account_id,
            google_email='owner@example.com', is_connected=True, **kwargs,
        )

    # -- tests ---------------------------------------------------------------
    def test_round_trip_restores_local_images_and_cover(self):
        raw, payloads = self._export_source()
        self._wipe_rows()
        self.assertEqual(Anime.objects.count(), 0)

        res = self._import_zip(raw)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['files']['stored'], 2)
        self.assertEqual(body['files']['coversStored'], 1)
        self.assertEqual(body['files']['failed'], 0)
        self.assertEqual(body['images'], {'created': 4, 'updated': 0})
        self.assertTrue(any(w.startswith('Export:') for w in body['warnings']))

        self.assertEqual(Anime.objects.count(), 3)
        self.assertEqual(Episode.objects.count(), 7)
        self.assertEqual(Image.objects.count(), 4)
        self.assertEqual(Collection.objects.count(), 2)

        rain = Image.objects.get(title='Rain on Stone')
        self.assertTrue(rain.original.name)
        self.assertTrue(rain.thumbnail.name)
        with rain.original.open('rb') as handle:
            self.assertEqual(handle.read(), payloads['rain'])
        self.assertEqual(
            rain.checksum_sha256,
            hashlib.sha256(payloads['rain']).hexdigest(),
        )
        self.assertTrue(rain.locations.filter(
            location_type=ImageLocation.ORIGINAL
        ).exists())

        detail = self.client.get(f'/api/screenshots/{rain.pk}/')
        self.assertEqual(detail.status_code, status.HTTP_200_OK, detail.content)
        self.assertTrue(detail.json()['thumbUrl'].startswith('http'))

        cinematic = Collection.objects.get(name='Favourite Cinematic Cuts')
        self.assertTrue(cinematic.cover_file)
        empty = Collection.objects.get(name='Background Art')
        self.assertEqual(
            empty.cover_image_id,
            Image.objects.get(title='Shrine Lantern').pk,
        )

    def test_round_trip_restores_custom_cover(self):
        audio = Image.objects.create(
            anime=self.edo, episode=self.edo_eps[0], title='Ending Theme',
            mime_type='audio/mpeg', duration_seconds=90,
        )
        audio.original.save('theme.mp3', ContentFile(b'fake-mp3-bytes'), save=False)
        audio.file_size = len(b'fake-mp3-bytes')
        audio.checksum_sha256 = hashlib.sha256(b'fake-mp3-bytes').hexdigest()
        audio.save()
        set_custom_cover(audio, io.BytesIO(png_bytes((120, 40, 90), size=(800, 1000))))

        res = self.client.get('/api/export/?mode=zip')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        raw = b''.join(res.streaming_content)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            manifest = json.loads(archive.read('manifest.json'))
        row = next(r for r in manifest['images'] if r['title'] == 'Ending Theme')
        self.assertIsNotNone(row['customCoverFile'])
        self.assertEqual(row['customCoverUrl'], '')

        self._wipe_rows()
        res = self._import_zip(raw)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)

        restored = Image.objects.get(title='Ending Theme')
        self.assertTrue(restored.custom_cover)
        self.assertTrue(restored.custom_cover_thumbnail)
        with restored.custom_cover_thumbnail.open('rb') as handle:
            self.assertEqual(handle.read(2), b'\xff\xd8')  # JPEG thumbnail

    def test_round_trip_exports_and_restores_drive_backed_custom_cover(self):
        cover_payload = png_bytes((120, 40, 90), size=(800, 1000))
        audio = Image.objects.create(
            anime=self.edo, episode=self.edo_eps[0], title='Drive Ending',
            mime_type='audio/mpeg', duration_seconds=90,
            custom_cover_drive_file_id='audio-cover-export-1',
        )
        audio.original.save('theme.mp3', ContentFile(b'fake-mp3-bytes'), save=False)
        audio.file_size = len(b'fake-mp3-bytes')
        audio.checksum_sha256 = hashlib.sha256(b'fake-mp3-bytes').hexdigest()
        audio.save()
        connection = self._connect_drive('g-export-audio-cover')
        DriveScreenshot.objects.create(
            connection=connection, uploaded_by=self.owner,
            google_file_id='audio-cover-export-1', filename='cover.png',
            mime_type='image/png', status=DriveScreenshot.AVAILABLE,
        )
        drive_services.store_cached_drive_bytes(
            'audio-cover-export-1', cover_payload
        )

        res = self.client.get('/api/export/?mode=zip')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        raw = b''.join(res.streaming_content)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            row = next(
                r for r in manifest['images'] if r['title'] == 'Drive Ending'
            )
            self.assertIsNotNone(row['customCoverFile'])
            self.assertEqual(
                archive.read(row['customCoverFile']['path']), cover_payload
            )
        self.assertEqual(row['customCoverUrl'], '')

        self._wipe_rows()
        GoogleDriveConnection.objects.all().delete()
        res = self._import_zip(raw)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        restored = Image.objects.get(title='Drive Ending')
        self.assertTrue(restored.custom_cover)
        self.assertTrue(restored.custom_cover_thumbnail)

    def test_import_into_connected_drive_lands_in_series_folders(self):
        raw, payloads = self._export_source()
        self._wipe_rows()
        self._connect_drive()
        uploaded = []
        fake = self._fake_drive_upload(uploaded, ['imp-1', 'imp-2', 'imp-cover'])

        with mock.patch('gdrive.services.upload_screenshot', fake):
            res = self._import_zip(raw)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['files']['stored'], 2)
        self.assertEqual(body['files']['coversStored'], 1)
        self.assertEqual(body['files']['failed'], 0)

        series_by_payload = {
            hashlib.sha256(payloads['rain']).hexdigest(): 'Shadows of Edo',
            hashlib.sha256(payloads['neon']).hexdigest(): 'Neon Kowloon',
        }
        seen_series = set()
        for entry in uploaded:
            checksum = hashlib.sha256(entry['payload']).hexdigest()
            if checksum in series_by_payload:
                self.assertEqual(entry['series_name'], series_by_payload[checksum])
                seen_series.add(entry['series_name'])
        self.assertEqual(seen_series, {'Shadows of Edo', 'Neon Kowloon'})
        self.assertTrue(any(
            entry['series_name'] == 'Collection Covers' for entry in uploaded
        ))

        rain = Image.objects.get(title='Rain on Stone')
        location = rain.locations.get(location_type=ImageLocation.ORIGINAL)
        self.assertEqual(
            location.storage_account.provider, StorageAccount.GDRIVE
        )
        self.assertIsNotNone(
            drive_services.get_cached_drive_path(location.object_key)
        )
        cinematic = Collection.objects.get(name='Favourite Cinematic Cuts')
        self.assertEqual(cinematic.cover_drive_file_id, 'imp-cover')

    def test_reimport_dedupes_without_new_drive_files(self):
        raw, _payloads = self._export_source()
        self._wipe_rows()
        self._connect_drive()
        uploaded = []
        fake = self._fake_drive_upload(
            uploaded, ['imp-1', 'imp-2', 'imp-cover', 'imp-x1', 'imp-x2']
        )

        with mock.patch('gdrive.services.upload_screenshot', fake):
            first = self._import_zip(raw)
            self.assertEqual(first.status_code, status.HTTP_200_OK, first.content)
            self.assertEqual(len(uploaded), 3)
            shots_after_first = DriveScreenshot.objects.count()
            uploaded.clear()

            second = self._import_zip(raw)
        self.assertEqual(second.status_code, status.HTTP_200_OK, second.content)
        body = second.json()
        self.assertEqual(body['files'], {
            'stored': 0, 'existing': 2, 'failed': 0, 'coversStored': 0,
        })
        self.assertEqual(body['images'], {'created': 0, 'updated': 0})
        self.assertEqual(uploaded, [])
        self.assertEqual(DriveScreenshot.objects.count(), shots_after_first)
        self.assertEqual(Image.objects.count(), 4)
        self.assertEqual(Anime.objects.count(), 3)

    def test_corrupt_entries_warn_and_valid_files_still_import(self):
        good = png_bytes((1, 2, 3))
        bad_payload = png_bytes((9, 9, 9))
        slip_payload = png_bytes((5, 5, 5))
        text_payload = b'not an image at all'
        files = {
            'files/good.png': good,
            'files/bad.png': bad_payload,
            'files/cut-text.png': text_payload,
            '../evil.png': slip_payload,
        }
        rows = [
            image_row('i-good', 'Good Cut', file_ref('files/good.png', good)),
            image_row('i-bad', 'Bad Checksum Cut', {
                'path': 'files/bad.png',
                'checksum_sha256': hashlib.sha256(good).hexdigest(),
                'mimeType': 'image/png',
                'size': len(bad_payload),
            }),
            image_row('i-slip', 'Slip Cut', file_ref('../evil.png', slip_payload)),
            image_row('i-text', 'Text Cut', file_ref('files/cut-text.png', text_payload)),
            image_row('i-ghost', 'Ghost Cut', {
                'path': 'files/ghost.png',
                'checksum_sha256': '0' * 64,
                'mimeType': 'image/png',
                'size': 3,
            }),
        ]
        raw = bundle_bytes(minimal_manifest(images=rows), files)

        res = self._import_zip(raw)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['files']['stored'], 1)
        self.assertEqual(body['files']['failed'], 4)
        joined = '\n'.join(body['warnings']).lower()
        self.assertIn('checksum does not match', joined)
        self.assertIn('unsafe', joined)
        self.assertIn('is missing', joined)
        self.assertIn('not a readable image', joined)

        good_image = Image.objects.get(title='Good Cut')
        self.assertTrue(good_image.original.name)
        for title in ('Bad Checksum Cut', 'Slip Cut', 'Text Cut', 'Ghost Cut'):
            self.assertFalse(Image.objects.get(title=title).original.name, title)
        evil_parent = os.path.dirname(self.media_dir)
        self.assertFalse(Image.objects.filter(
            original__icontains='evil',
        ).exists())
        self.assertEqual(list(Path(self.media_dir).rglob('evil.png')), [])
        self.assertFalse(os.path.exists(os.path.join(evil_parent, 'evil.png')))

    def test_reauth_drive_skips_images_but_restores_metadata(self):
        raw, _payloads = self._export_source()
        self._wipe_rows()
        self._connect_drive('g-reauth', reauth_required=True)

        res = self._import_zip(raw)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        body = res.json()
        self.assertEqual(body['files']['stored'], 0)
        self.assertEqual(body['files']['failed'], 2)
        self.assertEqual(body['files']['coversStored'], 0)
        self.assertTrue(any('reconnecting' in w for w in body['warnings']))

        self.assertEqual(Anime.objects.count(), 3)
        self.assertEqual(Image.objects.count(), 4)
        rain = Image.objects.get(title='Rain on Stone')
        self.assertFalse(rain.original.name)
        self.assertFalse(rain.locations.filter(
            location_type=ImageLocation.ORIGINAL
        ).exists())

    def test_zip_detected_by_content_and_bad_bundles_rejected(self):
        payload = png_bytes((3, 3, 3))
        raw = bundle_bytes(
            minimal_manifest(images=[
                image_row('i1', 'Sniffed Cut', file_ref('files/a.png', payload)),
            ]),
            {'files/a.png': payload},
        )
        res = self._import_zip(raw, name='export.json',
                               content_type='application/json')
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['files']['stored'], 1)

        bad_zip = self._import_zip(b'PK\x03\x04garbage-not-a-zip')
        self.assertEqual(bad_zip.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn(
            'not a readable AnimeArchive bundle', bad_zip.json()['file']
        )

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('files/a.png', payload)
        no_manifest = self._import_zip(buffer.getvalue())
        self.assertEqual(no_manifest.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn(
            'not a readable AnimeArchive bundle', no_manifest.json()['file']
        )

        wrong_format = minimal_manifest()
        wrong_format['format'] = 'something-else'
        wrong = self._import_zip(bundle_bytes(wrong_format, {}))
        self.assertEqual(wrong.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn(
            'not a readable AnimeArchive bundle', wrong.json()['file']
        )

        self.assertEqual(Anime.objects.filter(title='Bundle Series').count(), 1)

    def test_oversized_manifest_rejected_before_any_writes(self):
        payload = png_bytes((6, 6, 6))
        raw = bundle_bytes(
            minimal_manifest(images=[
                image_row('i1', 'Capped Cut', file_ref('files/a.png', payload)),
            ]),
            {'files/a.png': payload},
        )
        with mock.patch.object(bundle_module, 'MANIFEST_MAX_BYTES', 64):
            res = self._import_zip(raw)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn(
            'not a readable AnimeArchive bundle', res.json()['file']
        )
        self.assertFalse(Anime.objects.filter(title='Bundle Series').exists())
        self.assertFalse(Image.objects.filter(title='Capped Cut').exists())

    def test_stored_name_extension_matches_decoded_bytes(self):
        payload = jpeg_bytes()
        ref = file_ref('files/mismatch.png', payload, mime_type='image/png')
        raw = bundle_bytes(
            minimal_manifest(images=[
                image_row('i1', 'Mismatch Cut', ref),
            ]),
            {'files/mismatch.png': payload},
        )
        res = self._import_zip(raw)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['files']['stored'], 1)
        image = Image.objects.get(title='Mismatch Cut')
        self.assertEqual(image.mime_type, 'image/jpeg')
        self.assertTrue(image.original.name.endswith('.jpg'), image.original.name)

    def test_bundle_over_size_limit_rejected_before_writes(self):
        payload = png_bytes((4, 4, 4))
        raw = bundle_bytes(
            minimal_manifest(images=[
                image_row('i1', 'Too Big Cut', file_ref('files/a.png', payload)),
            ]),
            {'files/a.png': payload},
        )
        with override_settings(ARCHIVE_BUNDLE_MAX_UPLOAD_MB=0):
            res = self._import_zip(raw)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, res.content)
        self.assertIn('Maximum upload size is 0 MB', res.json()['file'])
        self.assertFalse(Anime.objects.filter(title='Bundle Series').exists())

    def test_json_import_still_works_through_same_endpoint(self):
        res = self.client.post(
            '/api/import/',
            data=json.dumps({'anime': [
                {'id': 'j1', 'title': 'Json Still Works'},
            ]}),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        self.assertEqual(res.json()['anime'], {'created': 1, 'updated': 0})
        self.assertNotIn('files', res.json())
