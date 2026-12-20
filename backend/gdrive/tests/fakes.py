"""Fakes and shared helpers for the gdrive test suite.

The fakes mirror the small surface of googleapiclient / google-auth that
``gdrive.services`` uses: ``build(...)`` resources (``files()`` / ``about()``),
``MediaIoBaseUpload`` / ``MediaIoBaseDownload``, ``Flow`` and ``Credentials``.
Tests patch those module-level names on ``gdrive.services``.
"""

import copy
import io
import json
import re
import secrets
import shutil
import tempfile
from datetime import timedelta
from unittest import mock
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.models import User
from django.test.utils import override_settings
from django.utils import timezone
from PIL import Image as PILImage
from cryptography.fernet import Fernet
from rest_framework.test import APIClient, APITestCase

from gdrive import services
from gdrive.models import GalleryMember, GoogleDriveConnection, OAuthState, Screenshot

try:  # pragma: no cover - exercised implicitly when deps are installed
    from googleapiclient.errors import HttpError
except Exception:  # pragma: no cover - fallback for minimal environments
    class HttpError(Exception):
        """Minimal stand-in compatible with the real HttpError surface."""

        def __init__(self, resp, content, uri=None):
            self.resp = resp
            self.content = content if isinstance(content, bytes) else str(content).encode()
            self.uri = uri
            super().__init__(f'<HttpError {getattr(resp, "status", "?")}>')

try:  # pragma: no cover
    from google.auth.exceptions import RefreshError
except Exception:  # pragma: no cover
    class RefreshError(Exception):
        pass


# --------------------------------------------------------------------------- #
# URLs / constants
# --------------------------------------------------------------------------- #

LOGIN_URL = '/api/auth/google/login/'
CALLBACK_URL = '/api/auth/google/callback/'
STATUS_URL = '/api/auth/google/status/'
DISCONNECT_URL = '/api/auth/google/disconnect/'
STORAGE_URL = '/api/drive/storage/'
UPLOAD_URL = '/api/drive/upload/'
FILES_URL = '/api/drive/files/'

REAUTH_REQUIRED_MESSAGE = (
    'Your Google Drive connection has expired or been revoked. '
    'Please reconnect your Google account.'
)

DEFAULT_QUOTA = {
    'limit': str(15 * 1024 * 1024 * 1024),
    'usage': '1024',
    'usageInDrive': '512',
}
FULL_QUOTA = {'limit': '1000', 'usage': '1000', 'usageInDrive': '1000'}


def file_url(google_file_id, action=None):
    url = f'{FILES_URL}{google_file_id}/'
    if action:
        url += f'{action}/'
    return url


# --------------------------------------------------------------------------- #
# HTTP error plumbing
# --------------------------------------------------------------------------- #

class FakeHttpResponse:
    _REASONS = {
        400: 'Bad Request',
        401: 'Unauthorized',
        403: 'Forbidden',
        404: 'Not Found',
        429: 'Too Many Requests',
        500: 'Internal Server Error',
        507: 'Insufficient Storage',
    }

    def __init__(self, status):
        self.status = status
        # Real HttpError construction reads resp.reason.
        self.reason = self._REASONS.get(status, '')

    @property
    def status_code(self):
        return self.status

    def getheader(self, name, default=None):
        return default


class FakeHttpRequest:
    """Stand-in for googleapiclient's HttpRequest (.execute())."""

    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def execute(self, *args, **kwargs):
        if self.error is not None:
            raise self.error
        return self.result


def make_http_error(status, reason, message=''):
    body = {
        'error': {
            'code': status,
            'message': message,
            'errors': [{'reason': reason, 'message': message}],
        }
    }
    return HttpError(FakeHttpResponse(status), json.dumps(body).encode())


class DummyRequest:
    """Dummy stand-in for google.auth.transport.Request (services.GoogleRequest)."""

    def __init__(self, *args, **kwargs):
        pass


# --------------------------------------------------------------------------- #
# Credentials / OAuth flow fakes
# --------------------------------------------------------------------------- #

class FakeCreds:
    """Mimics google.oauth2.credentials.Credentials."""

    _POSITIONAL_FIELDS = (
        'token', 'refresh_token', 'token_uri', 'client_id',
        'client_secret', 'scopes', 'expiry',
    )

    instances = []
    refresh_raises = False
    refreshed_token = 'ya29.refreshed'
    refreshed_expiry = None          # None -> now + 1h
    refreshed_refresh_token = None   # Google often returns None here.

    def __init__(self, *args, **kwargs):
        values = {}
        for name, value in zip(self._POSITIONAL_FIELDS, args):
            values[name] = value
        values.update(kwargs)
        access_token_value = values.pop('access_token', None)
        self.token = values.pop('token', None) or access_token_value
        self.refresh_token = values.pop('refresh_token', None)
        self.token_uri = values.pop('token_uri', 'https://oauth2.googleapis.com/token')
        self.client_id = values.pop('client_id', None)
        self.client_secret = values.pop('client_secret', None)
        self.scopes = values.pop('scopes', None)
        self.expiry = values.pop('expiry', None)
        if self.expiry is None and 'token_expiry' in values:
            self.expiry = values.pop('token_expiry')
        self.id_token = values.pop('id_token', 'fake.jwt')
        self.universe_domain = values.pop('universe_domain', 'googleapis.com')
        for key, value in values.items():
            setattr(self, key, value)
        self.refresh_calls = []
        type(self).instances.append(self)

    @property
    def access_token(self):
        return self.token

    @access_token.setter
    def access_token(self, value):
        self.token = value

    def _expiry_utc(self):
        expiry = self.expiry
        if expiry is None:
            return None
        if timezone.is_naive(expiry):
            return expiry.replace(tzinfo=timezone.utc)
        return expiry

    @property
    def expired(self):
        expiry = self._expiry_utc()
        if expiry is None:
            return False
        return expiry <= timezone.now()

    @property
    def valid(self):
        return bool(self.token) and not self.expired

    def refresh(self, request=None):
        self.refresh_calls.append(request)
        if type(self).refresh_raises:
            raise RefreshError('invalid_grant: Token has been revoked.')
        self.token = type(self).refreshed_token
        self.expiry = type(self).refreshed_expiry or (timezone.now() + timedelta(hours=1))
        self.refresh_token = type(self).refreshed_refresh_token

    def with_scopes(self, scopes):
        return self

    def to_json(self):
        return json.dumps({
            'token': self.token,
            'refresh_token': self.refresh_token,
            'token_uri': self.token_uri,
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'expiry': self.expiry.isoformat() if self.expiry else None,
        })


class FakeFlow:
    """Mimics google_auth_oauthlib.flow.Flow (from_client_config surface)."""

    instances = []
    next_access_token = 'ya29.test'
    next_refresh_token = 'rt-new'
    next_id_token = 'fake.jwt'
    next_expiry = None  # None -> now + 1h

    def __init__(self, *args, **kwargs):
        self._args = args
        self._init_kwargs = kwargs
        self.code_verifier = 'test-verifier'
        self.credentials = None
        self.state = None
        self.fetch_token_calls = []
        type(self).instances.append(self)

    @classmethod
    def from_client_config(cls, client_config, scopes=None, **kwargs):
        flow = cls(**kwargs)
        flow.client_config = client_config
        flow.scopes = scopes
        return flow

    @classmethod
    def from_client_secrets_file(cls, filename, scopes=None, **kwargs):
        flow = cls(**kwargs)
        flow.scopes = scopes
        return flow

    def authorization_url(self, access_type=None, prompt=None, state=None, **kwargs):
        if state is None:
            state = self.state or secrets.token_urlsafe(24)
        self.state = state
        scopes = (
            self._init_kwargs.get('scopes')
            or getattr(self, 'scopes', None)
            or getattr(settings, 'GOOGLE_OAUTH_SCOPES', [])
        )
        params = {
            'client_id': getattr(settings, 'GOOGLE_CLIENT_ID', 'test-client-id'),
            'redirect_uri': getattr(
                settings, 'GOOGLE_REDIRECT_URI',
                'http://testserver/api/auth/google/callback/',
            ),
            'response_type': 'code',
            'scope': ' '.join(scopes) if scopes else '',
            'access_type': access_type or 'offline',
            'prompt': prompt or 'consent',
            'state': state,
            'code_challenge': 'test-challenge',
            'code_challenge_method': 'S256',
        }
        url = f'https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}'
        return url, state

    def fetch_token(self, code=None, **kwargs):
        if code is None:
            code = kwargs.get('code') or kwargs.get('auth_code')
        self.fetch_token_calls.append(code)
        expiry = type(self).next_expiry or (timezone.now() + timedelta(hours=1))
        self.credentials = FakeCreds(
            token=type(self).next_access_token,
            refresh_token=type(self).next_refresh_token,
            expiry=expiry,
            id_token=type(self).next_id_token,
        )
        return {
            'access_token': type(self).next_access_token,
            'refresh_token': type(self).next_refresh_token,
            'id_token': type(self).next_id_token,
            'expires_in': 3600,
            'token_type': 'Bearer',
        }


# --------------------------------------------------------------------------- #
# Media up/download fakes
# --------------------------------------------------------------------------- #

class FakeMediaIoBaseUpload:
    """Mimics googleapiclient.http.MediaIoBaseUpload."""

    instances = []

    def __init__(self, fd, mimetype, chunksize=256 * 1024, resumable=False):
        self.fd = fd
        self._fd = fd
        self.mimetype = mimetype
        self._mimetype = mimetype
        self.chunksize = chunksize
        self.resumable = resumable
        self._resumable = resumable
        type(self).instances.append(self)

    def size(self):
        fd = self.fd
        if isinstance(fd, (bytes, bytearray)):
            return len(fd)
        try:
            position = fd.tell()
            fd.seek(0, 2)
            end = fd.tell()
            fd.seek(position)
            return end
        except Exception:
            return int(getattr(fd, 'size', 0) or 0)

    def next_chunk(self):
        return None, True

    def has_next(self):
        return False


class FakeDownloadStatus:
    def __init__(self, done_bytes, total_bytes):
        self._done = done_bytes
        self.total_size = total_bytes

    def progress(self):
        if not self.total_size:
            return 1.0
        return self._done / self.total_size


class FakeMediaIoBaseDownload:
    """Mimics googleapiclient.http.MediaIoBaseDownload.

    ``content_by_file_id`` maps google_file_id -> bytes; anything unregistered
    falls back to ``default_content``.
    """

    instances = []
    content_by_file_id = {}
    default_content = b'fake-image-bytes'

    def __init__(self, fd=None, request=None, chunksize=None, *args, **kwargs):
        if fd is None:
            fd = kwargs.get('fd') or (args[0] if args else None)
        if request is None and not args and 'request' in kwargs:
            request = kwargs.get('request')
        self._fd = fd
        self.fd = fd
        self.request = request
        self.file_id = self._extract_file_id(request)
        self.chunksize = chunksize or kwargs.get('chunksize') or 8 * 1024
        self._position = 0
        type(self).instances.append(self)

    @staticmethod
    def _extract_file_id(request):
        if isinstance(request, (tuple, list)) and len(request) >= 2:
            return request[1]
        if isinstance(request, dict):
            return request.get('fileId') or request.get('id')
        return getattr(request, 'fileId', None) or getattr(request, 'file_id', None)

    @property
    def total_size(self):
        return len(self._content())

    def _content(self):
        content = type(self).content_by_file_id.get(self.file_id) if self.file_id else None
        return type(self).default_content if content is None else content

    def next_chunk(self):
        content = self._content()
        if self._position >= len(content):
            return FakeDownloadStatus(len(content), len(content)), True
        chunk = content[self._position:self._position + self.chunksize]
        if self._fd is not None:
            self._fd.write(chunk)
        self._position += len(chunk)
        done = self._position >= len(content)
        return FakeDownloadStatus(self._position, len(content)), done

    def progress(self):
        total = len(self._content())
        return self._position / total if total else 1.0


# --------------------------------------------------------------------------- #
# Drive service fakes
# --------------------------------------------------------------------------- #

_FOLDER_MIME = 'application/vnd.google-apps.folder'


class FakeFilesResource:
    def __init__(self, files=None):
        self.files = {}  # id -> entry dict (internal: size int, parents list)
        self.create_calls = []
        self.list_calls = []
        self.get_calls = []
        self.delete_calls = []
        self.get_media_calls = []
        self.create_error = None
        self._counter = 1
        for entry in files or []:
            self.files[entry['id']] = dict(entry)

    # -- seeding helpers ---------------------------------------------------- #

    def register_folder(self, folder_id, name='ScreenshotLibrary'):
        entry = {
            'id': folder_id,
            'name': name,
            'mimeType': _FOLDER_MIME,
            'size': 0,
            'createdTime': '2026-01-01T00:00:00.000Z',
            'thumbnailLink': None,
            'description': '',
            'parents': [],
            'trashed': False,
        }
        self.files[folder_id] = entry
        return entry

    def register_file(self, file_id=None, name='frame.png', mime_type='image/png',
                      size=1024, created_time='2026-01-01T00:00:00.000Z',
                      parents=None, thumbnail_link=None, description='', **extra):
        if file_id is None:
            file_id = self._generate_id('file')
        entry = {
            'id': file_id,
            'name': name,
            'mimeType': mime_type,
            'size': int(size),
            'createdTime': created_time,
            'thumbnailLink': thumbnail_link if thumbnail_link is not None
                else f'https://thumb/{file_id}',
            'description': description,
            'parents': list(parents or []),
            'trashed': False,
        }
        entry.update(extra)
        self.files[file_id] = entry
        return entry

    add_file = register_file
    add_folder = register_folder

    # -- internals ---------------------------------------------------------- #

    def _generate_id(self, prefix):
        while True:
            candidate = f'{prefix}-{self._counter}'
            self._counter += 1
            if candidate not in self.files:
                return candidate

    @staticmethod
    def _public(entry):
        result = copy.deepcopy(entry)
        result['size'] = str(result.get('size', 0))
        return result

    @staticmethod
    def _media_size(media_body):
        if media_body is None:
            return 0
        size_method = getattr(media_body, 'size', None)
        if callable(size_method):
            try:
                return int(size_method())
            except Exception:
                pass
        fd = getattr(media_body, 'fd', None) or getattr(media_body, '_fd', None)
        if fd is None and hasattr(media_body, 'read'):
            fd = media_body
        if isinstance(fd, (bytes, bytearray)):
            return len(fd)
        if fd is not None:
            try:
                position = fd.tell()
                fd.seek(0, 2)
                end = fd.tell()
                fd.seek(position)
                return end
            except Exception:
                return int(getattr(fd, 'size', 0) or 0)
        return int(getattr(media_body, 'size', 0) or 0)

    # -- googleapiclient surface ------------------------------------------- #

    def list(self, q=None, fields=None, pageSize=None, pageToken=None, **kwargs):
        self.list_calls.append({
            'q': q, 'fields': fields, 'pageSize': pageSize, 'pageToken': pageToken,
        })
        entries = [e for e in self.files.values() if not e.get('trashed')]
        query = q or ''
        name_match = re.search(r"name\s*=\s*'([^']+)'", query)
        if name_match:
            entries = [e for e in entries if e.get('name') == name_match.group(1)]
        mime_match = re.search(r"mimeType\s*=\s*'([^']+)'", query)
        if mime_match:
            entries = [e for e in entries if e.get('mimeType') == mime_match.group(1)]
        parents_match = re.search(r"'([^']+)'\s+in\s+parents", query)
        if parents_match:
            folder_id = parents_match.group(1)
            entries = [e for e in entries if folder_id in (e.get('parents') or [])]

        total = len(entries)
        start = int(pageToken) if pageToken else 0
        if pageSize:
            end = start + int(pageSize)
            page = entries[start:end]
            result = {'files': [self._public(e) for e in page]}
            if end < total:
                result['nextPageToken'] = str(end)
        else:
            result = {'files': [self._public(e) for e in entries[start:]]}
        return FakeHttpRequest(result)

    def create(self, body=None, media_body=None, fields=None, **kwargs):
        body = dict(body or {})
        self.create_calls.append({
            'body': copy.deepcopy(body),
            'media_body': media_body,
            'fields': fields,
        })
        if self.create_error is not None:
            return FakeHttpRequest(error=self.create_error)

        # Real Drive derives the stored type from the uploaded media when
        # the metadata body carries no mimeType of its own.
        mime_type = (
            body.get('mimeType')
            or getattr(media_body, 'mimetype', None)
            or 'application/octet-stream'
        )
        stamp = '2026-01-01T00:00:%02d.000Z' % (self._counter % 60)
        if mime_type == _FOLDER_MIME:
            file_id = self._generate_id('folder')
            entry = {
                'id': file_id,
                'name': body.get('name', ''),
                'mimeType': _FOLDER_MIME,
                'size': 0,
                'createdTime': stamp,
                'thumbnailLink': None,
                'description': body.get('description', ''),
                'parents': list(body.get('parents') or []),
                'trashed': False,
            }
        else:
            file_id = self._generate_id('file')
            entry = {
                'id': file_id,
                'name': body.get('name', ''),
                'mimeType': mime_type,
                'size': self._media_size(media_body) or int(body.get('size', 0) or 0),
                'createdTime': stamp,
                'thumbnailLink': f'https://thumb/{file_id}',
                'description': body.get('description', ''),
                'parents': list(body.get('parents') or []),
                'trashed': False,
            }
        self.files[file_id] = entry
        return FakeHttpRequest(self._public(entry))

    def get(self, fileId=None, fields=None, **kwargs):
        self.get_calls.append({'fileId': fileId, 'fields': fields})
        entry = self.files.get(fileId)
        if entry is None:
            return FakeHttpRequest(error=make_http_error(404, 'notFound', 'File not found'))
        return FakeHttpRequest(self._public(entry))

    def get_media(self, fileId=None, **kwargs):
        self.get_media_calls.append(fileId)
        return ('media-request', fileId)

    def update(self, fileId=None, body=None, media_body=None, fields=None, **kwargs):
        entry = self.files.get(fileId)
        if entry is None:
            return FakeHttpRequest(error=make_http_error(404, 'notFound', 'File not found'))
        if body:
            entry.update({k: v for k, v in body.items() if k != 'id'})
        return FakeHttpRequest(self._public(entry))

    def delete(self, fileId=None, **kwargs):
        self.delete_calls.append({'fileId': fileId})
        if self.files.pop(fileId, None) is None:
            return FakeHttpRequest(error=make_http_error(404, 'notFound', 'File not found'))
        return FakeHttpRequest({})


class FakeAboutResource:
    def __init__(self, quota=None):
        self.quota = dict(DEFAULT_QUOTA if quota is None else quota)
        self.get_calls = []
        self.get_error = None

    def get(self, fields=None, **kwargs):
        self.get_calls.append({'fields': fields})
        if self.get_error is not None:
            return FakeHttpRequest(error=self.get_error)
        return FakeHttpRequest({'storageQuota': dict(self.quota)})


class FakeDriveService:
    def __init__(self, quota=None):
        self.files_resource = FakeFilesResource()
        self.about_resource = FakeAboutResource(quota=quota)

    def files(self):
        return self.files_resource

    def about(self):
        return self.about_resource

    # convenience pass-throughs for seeding
    def register_folder(self, folder_id, name='ScreenshotLibrary'):
        return self.files_resource.register_folder(folder_id, name=name)

    def register_file(self, **kwargs):
        return self.files_resource.register_file(**kwargs)


# --------------------------------------------------------------------------- #
# DB fixture helpers
# --------------------------------------------------------------------------- #

def reset_fakes():
    FakeCreds.instances.clear()
    FakeCreds.refresh_raises = False
    FakeCreds.refreshed_token = 'ya29.refreshed'
    FakeCreds.refreshed_expiry = None
    FakeCreds.refreshed_refresh_token = None
    FakeFlow.instances.clear()
    FakeFlow.next_access_token = 'ya29.test'
    FakeFlow.next_refresh_token = 'rt-new'
    FakeFlow.next_id_token = 'fake.jwt'
    FakeFlow.next_expiry = None
    FakeMediaIoBaseUpload.instances.clear()
    FakeMediaIoBaseDownload.instances.clear()
    FakeMediaIoBaseDownload.content_by_file_id.clear()
    FakeMediaIoBaseDownload.default_content = b'fake-image-bytes'


def make_png_bytes(size=(64, 48), color=(24, 24, 32)):
    buffer = io.BytesIO()
    PILImage.new('RGB', size, color).save(buffer, format='PNG')
    return buffer.getvalue()


def make_user(username, email=None):
    return User.objects.create_user(
        username=username,
        email=email or f'{username}@example.com',
        password='test-password-12345',
    )


def connect_user(user, sub=None, email=None, folder_id=None, refresh=None,
                 access='ya29.test', token_expiry=None, is_connected=True):
    """Create a connected GoogleDriveConnection (+ gallery membership)."""
    if sub is None:
        sub = 'g-haru' if user.username == 'haruki' else f'g-{user.username}'
    if email is None:
        email = 'haru@example.com' if user.username == 'haruki' else f'{user.username}@example.com'
    if folder_id is None:
        folder_id = 'folder-haru' if user.username == 'haruki' else f'folder-{user.username}'
    if refresh is None:
        refresh = f'rt-{user.username}'
    if token_expiry is None:
        token_expiry = timezone.now() + timedelta(hours=1)
    connection = GoogleDriveConnection(
        user=user,
        google_account_id=sub,
        google_email=email,
        drive_folder_id=folder_id,
        token_expiry=token_expiry,
        is_connected=is_connected,
        reauth_required=False,
    )
    connection.set_access_token(access)
    connection.set_refresh_token(refresh)
    connection.save()
    GalleryMember.ensure_member(user)
    connection.refresh_from_db()
    return connection


def make_screenshot(connection, uploaded_by=None, google_file_id=None,
                    filename='frame.png', mime_type='image/png', file_size=2048,
                    width=64, height=48, thumbnail_url=None, drive_created_at=None,
                    status='available', description='', tags=''):
    if google_file_id is None:
        google_file_id = f'file-shot-{Screenshot.objects.count() + 1}'
    if drive_created_at is None:
        drive_created_at = timezone.now()
    return Screenshot.objects.create(
        connection=connection,
        uploaded_by=uploaded_by or connection.user,
        google_file_id=google_file_id,
        filename=filename,
        mime_type=mime_type,
        file_size=file_size,
        width=width,
        height=height,
        thumbnail_url=thumbnail_url if thumbnail_url is not None else f'https://thumb/{google_file_id}',
        drive_created_at=drive_created_at,
        status=status,
        description=description,
        tags=tags,
    )


# --------------------------------------------------------------------------- #
# Response inspection helpers
# --------------------------------------------------------------------------- #

def response_payload(response):
    payload = getattr(response, 'data', None)
    if payload is not None:
        return payload
    try:
        return response.json()
    except Exception:
        return {}


def response_body_bytes(response):
    streaming = getattr(response, 'streaming_content', None)
    if streaming is not None:
        chunks = []
        for chunk in streaming:
            chunks.append(chunk.encode() if isinstance(chunk, str) else chunk)
        return b''.join(chunks)
    content = getattr(response, 'content', b'')
    return content.encode() if isinstance(content, str) else (content or b'')


def _payload_strings(payload):
    values = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            values.append(str(key))
            values.extend(_payload_strings(value))
    elif isinstance(payload, (list, tuple)):
        for item in payload:
            values.extend(_payload_strings(item))
    elif payload is not None:
        values.append(str(payload))
    return values


def file_create_calls(fake_service):
    return [
        call for call in fake_service.files_resource.create_calls
        if call['body'].get('mimeType') != _FOLDER_MIME
    ]


# --------------------------------------------------------------------------- #
# Shared TestCase base
# --------------------------------------------------------------------------- #

class GDriveTestCase(APITestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._gdrive_override = override_settings(
            GOOGLE_TOKEN_ENCRYPTION_KEY=Fernet.generate_key().decode(),
            GOOGLE_CLIENT_ID='test-client-id',
            GOOGLE_CLIENT_SECRET='test-secret',
            GOOGLE_REDIRECT_URI='http://testserver/api/auth/google/callback/',
            GOOGLE_OAUTH_SCOPES=[
                'openid', 'email', 'profile',
                'https://www.googleapis.com/auth/drive.file',
            ],
            GOOGLE_DRIVE_MAX_UPLOAD_MB=50,
            ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1'],
        )
        cls._gdrive_override.enable()
        cls.addClassCleanup(cls._gdrive_override.disable)

    def setUp(self):
        self.client = APIClient()
        self.haruki = make_user('haruki')
        self.miyu = make_user('miyu')
        reset_fakes()
        cache_dir = tempfile.mkdtemp(prefix='aa-drive-cache-')
        cache_override = override_settings(DRIVE_PREVIEW_CACHE_DIR=cache_dir)
        cache_override.enable()
        self.addCleanup(cache_override.disable)
        self.addCleanup(shutil.rmtree, cache_dir, ignore_errors=True)

    # -- patching helpers --------------------------------------------------- #

    def _start_patch(self, patcher):
        started = patcher.start()
        self.addCleanup(patcher.stop)
        return started

    def make_service(self, quota=None, folder_ids=()):
        fake = FakeDriveService(quota=quota)
        for folder_id in folder_ids:
            fake.files_resource.register_folder(folder_id)
        return fake

    def patch_drive_service(self, fake_service):
        """Patch services.build + media classes + GoogleRequest to fakes."""
        build_mock = self._start_patch(
            mock.patch.object(services, 'build', return_value=fake_service)
        )
        self._start_patch(mock.patch.object(
            services, 'MediaIoBaseUpload', FakeMediaIoBaseUpload))
        self._start_patch(mock.patch.object(
            services, 'MediaIoBaseDownload', FakeMediaIoBaseDownload))
        self._start_patch(mock.patch.object(services, 'GoogleRequest', DummyRequest))
        return build_mock

    def patch_credentials(self):
        return self._start_patch(mock.patch.object(services, 'Credentials', FakeCreds))

    def patch_oauth(self, verify_payload=None):
        if verify_payload is None:
            verify_payload = {'sub': 'g-haru', 'email': 'haru@example.com'}
        self._start_patch(mock.patch.object(services, 'Flow', FakeFlow))
        verify_mock = self._start_patch(mock.patch.object(
            services.id_token, 'verify_oauth2_token', return_value=verify_payload))
        return verify_mock

    def patch_build_for_connections(self, fake_by_refresh_token, default_fake=None):
        """Route services.build to per-connection fakes via credentials."""
        def build_side_effect(*args, **kwargs):
            credentials = kwargs.get('credentials')
            if credentials is None and len(args) > 2:
                credentials = args[2]
            refresh_token = getattr(credentials, 'refresh_token', None)
            return fake_by_refresh_token.get(refresh_token, default_fake)

        build_mock = self._start_patch(
            mock.patch.object(services, 'build', side_effect=build_side_effect))
        return build_mock

    # -- flow / API helpers ------------------------------------------------- #

    def login_state(self, user):
        # The login response sets the signed browser-nonce cookie on
        # self.client's jar; a callback from this same client presents it,
        # while a fresh/separate client simulates a different browser.
        self.client.force_authenticate(user=user)
        response = self.client.get(LOGIN_URL)
        self.assertEqual(response.status_code, 200, response_payload(response))
        state_row = (
            OAuthState.objects.filter(user=user).order_by('-id').first()
        )
        self.assertIsNotNone(state_row, 'login must store an OAuthState row')
        return state_row.state, response

    def assert_error_response(self, response, expected_status, expected_code):
        payload = response_payload(response)
        self.assertEqual(response.status_code, expected_status, payload)
        self.assertIn(expected_code, _payload_strings(payload))
        return payload

    def assert_error_message(self, payload, expected_message):
        self.assertIn(expected_message, _payload_strings(payload))

    def list_payload(self, response):
        payload = response_payload(response)
        if isinstance(payload, dict):
            results = payload.get('results', [])
        else:
            results = payload
        return payload, list(results)
