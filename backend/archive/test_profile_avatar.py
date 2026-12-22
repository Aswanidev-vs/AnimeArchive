"""Member profile avatars stored on the archive media volume."""

import io
from urllib.parse import urlparse

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image as PILImage
from rest_framework import status

from archive.models import Profile

from .tests import ArchiveBase

PROFILE_URL = '/api/auth/profile/'
MEMBERS_URL = '/api/members/'


def avatar_upload(name='me.png', size=(320, 240), fmt='PNG', content_type='image/png'):
    buffer = io.BytesIO()
    color = (230, 120, 90, 255) if fmt == 'PNG' else (230, 120, 90)
    if fmt == 'JPEG':
        PILImage.new('RGB', size, color).save(buffer, format='JPEG')
    else:
        PILImage.new('RGBA', size, color).save(buffer, format=fmt)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)


class ProfileAvatarTests(ArchiveBase):
    def _url_path_query(self, url):
        parsed = urlparse(url)
        return f'{parsed.path}?{parsed.query}'

    def test_profile_endpoints_require_authentication(self):
        self.assertEqual(
            self.anon_client.get(PROFILE_URL).status_code, status.HTTP_403_FORBIDDEN
        )
        upload = avatar_upload()
        self.assertEqual(
            self.anon_client.post(
                PROFILE_URL, {'avatar': upload}, format='multipart'
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.anon_client.delete(PROFILE_URL).status_code, status.HTTP_403_FORBIDDEN
        )

    def test_upload_sets_current_member_avatar_and_serves_processed_image(self):
        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            PROFILE_URL, {'avatar': avatar_upload(size=(640, 480))}, format='multipart'
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        data = res.json()
        self.assertEqual(data['id'], 'u1')
        self.assertEqual(data['username'], 'haruki')
        self.assertEqual(data['name'], 'Haruki')
        self.assertIn('/media/avatars/', data['avatarUrl'])
        self.assertIn('sig=', data['avatarUrl'])

        owner_profile = Profile.objects.get(user=self.owner)
        other_profile = Profile.objects.get(user=self.collab)
        self.assertTrue(owner_profile.avatar.name.startswith('avatars/u1-'))
        self.assertTrue(owner_profile.avatar.storage.exists(owner_profile.avatar.name))
        self.assertFalse(other_profile.avatar)

        members = self.client.get(MEMBERS_URL).json()
        by_id = {member['id']: member for member in members}
        self.assertIn('/media/avatars/', by_id['u1']['avatarUrl'])
        self.assertEqual(by_id['u2']['avatarUrl'], '')

        media_res = self.client.get(self._url_path_query(data['avatarUrl']))
        self.assertEqual(media_res.status_code, status.HTTP_200_OK)
        decoded = PILImage.open(io.BytesIO(b''.join(media_res.streaming_content)))
        self.assertEqual(decoded.size, (256, 256))

    def test_replacing_avatar_removes_old_file(self):
        self.client.force_authenticate(user=self.owner)
        first = self.client.post(
            PROFILE_URL, {'avatar': avatar_upload(name='one.png')}, format='multipart'
        )
        self.assertEqual(first.status_code, status.HTTP_200_OK, first.content)
        profile = Profile.objects.get(user=self.owner)
        old_name = profile.avatar.name

        second = self.client.post(
            PROFILE_URL,
            {'avatar': avatar_upload(name='two.jpg', fmt='JPEG', content_type='image/jpeg')},
            format='multipart',
        )
        self.assertEqual(second.status_code, status.HTTP_200_OK, second.content)
        profile.refresh_from_db()
        self.assertNotEqual(profile.avatar.name, old_name)
        self.assertFalse(profile.avatar.storage.exists(old_name))
        self.assertTrue(profile.avatar.storage.exists(profile.avatar.name))

    def test_invalid_upload_is_rejected_with_static_message_and_keeps_existing_avatar(self):
        self.client.force_authenticate(user=self.owner)
        ok = self.client.post(
            PROFILE_URL, {'avatar': avatar_upload()}, format='multipart'
        )
        self.assertEqual(ok.status_code, status.HTTP_200_OK, ok.content)
        before = Profile.objects.get(user=self.owner).avatar.name

        bad_bytes = SimpleUploadedFile(
            'not-an-image.png', b'this is not an image', content_type='image/png'
        )
        bad = self.client.post(PROFILE_URL, {'avatar': bad_bytes}, format='multipart')
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(bad.json()['code'], 'INVALID_AVATAR')
        self.assertEqual(
            bad.json()['message'],
            'Could not use that image. Choose a JPG, PNG, WebP or GIF up to 5 MB.',
        )

        svg = SimpleUploadedFile(
            'vector.svg', b'<svg xmlns="http://www.w3.org/2000/svg"/>',
            content_type='image/svg+xml',
        )
        wrong_type = self.client.post(PROFILE_URL, {'avatar': svg}, format='multipart')
        self.assertEqual(wrong_type.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(wrong_type.json()['code'], 'INVALID_AVATAR')

        missing = self.client.post(PROFILE_URL, {}, format='multipart')
        self.assertEqual(missing.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(missing.json()['code'], 'AVATAR_REQUIRED')

        profile = Profile.objects.get(user=self.owner)
        self.assertEqual(profile.avatar.name, before)
        self.assertTrue(profile.avatar.storage.exists(before))

    def test_profile_less_user_gets_404_and_no_invented_profile(self):
        outsider = User.objects.create_user(username='outsider')
        self.client.force_authenticate(user=outsider)
        self.assertEqual(self.client.get(PROFILE_URL).status_code, status.HTTP_404_NOT_FOUND)
        upload = avatar_upload()
        self.assertEqual(
            self.client.post(PROFILE_URL, {'avatar': upload}, format='multipart').status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(self.client.delete(PROFILE_URL).status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(Profile.objects.filter(user=outsider).exists())
        member_usernames = [m['username'] for m in self.client.get(MEMBERS_URL).json()]
        self.assertNotIn('outsider', member_usernames)

    def test_remove_avatar_deletes_file_and_clears_url(self):
        self.client.force_authenticate(user=self.owner)
        res = self.client.post(
            PROFILE_URL, {'avatar': avatar_upload()}, format='multipart'
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
        preview_url = res.json()['avatarUrl']
        profile = Profile.objects.get(user=self.owner)
        name = profile.avatar.name

        removed = self.client.delete(PROFILE_URL)
        self.assertEqual(removed.status_code, status.HTTP_200_OK, removed.content)
        self.assertEqual(removed.json()['avatarUrl'], '')
        profile.refresh_from_db()
        self.assertFalse(profile.avatar)
        self.assertFalse(profile.avatar.storage.exists(name))
        self.assertEqual(self.client.get(MEMBERS_URL).json()[0]['avatarUrl'], '')
        self.assertEqual(
            self.client.get(self._url_path_query(preview_url)).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_legacy_external_avatar_url_is_fallback_until_local_photo_uploaded(self):
        profile = Profile.objects.get(user=self.owner)
        profile.avatar_url = 'https://example.com/haruki.png'
        profile.save(update_fields=['avatar_url'])
        members = self.client.get(MEMBERS_URL).json()
        self.assertEqual(members[0]['avatarUrl'], 'https://example.com/haruki.png')

        self.client.force_authenticate(user=self.owner)
        upload = self.client.post(
            PROFILE_URL, {'avatar': avatar_upload()}, format='multipart'
        )
        self.assertEqual(upload.status_code, status.HTTP_200_OK, upload.content)
        profile.refresh_from_db()
        self.assertEqual(profile.avatar_url, '')
        self.assertIn('/media/avatars/', upload.json()['avatarUrl'])
