"""Signed local-media URLs and the guarded `/media/` view.

The SPA loads local originals, thumbnails and collection covers straight from
the API origin (``<img>`` tags carry no cookies cross-origin), so access is
capability-based: every URL carries an expiry and a signature bound to the
storage path. Unsigned, tampered and expired links are refused, and responses
carry private cache headers instead of a year-long public immutable cache.
"""

import mimetypes
import os
import posixpath
import time
from urllib.parse import quote, urlencode

from django.conf import settings
from django.core import signing
from django.core.exceptions import SuspiciousFileOperation
from django.http import FileResponse, Http404, HttpResponseNotAllowed, JsonResponse
from django.utils._os import safe_join

_MEDIA_SIGNER_SALT = 'archive.media.v1'
# The derived Drive preview cache used to live under MEDIA_ROOT/drive-cache;
# never serve anything from that prefix even if stale files remain.
_BLOCKED_PREFIXES = ('drive-cache',)

DEFAULT_URL_TTL_SECONDS = 6 * 60 * 60


def media_expiry(now=None) -> int:
    """Stable unix expiry bucketed by the configured URL window."""
    window = max(60, int(getattr(settings, 'MEDIA_URL_TTL_SECONDS', DEFAULT_URL_TTL_SECONDS)))
    current = int(time.time() if now is None else now)
    return (current // window + 2) * window


def sign_media_path(name: str, expires_at: int | None = None) -> str:
    """Signature for one stored media path, bound to an explicit expiry."""
    expires = int(expires_at if expires_at is not None else media_expiry())
    return signing.Signer(salt=_MEDIA_SIGNER_SALT).sign(f'{name}:{expires}')


def verify_media_access(name: str, expires_at, signature: str) -> bool:
    """True only for a signature bound to `name` with an unexpired `expires_at`."""
    if not name or not signature or expires_at in (None, ''):
        return False
    try:
        expires = int(expires_at)
    except (TypeError, ValueError):
        return False
    if expires <= int(time.time()):
        return False
    try:
        signed = signing.Signer(salt=_MEDIA_SIGNER_SALT).unsign(signature)
    except signing.BadSignature:
        return False
    return signed == f'{name}:{expires}'


def build_media_path(name: str, expires_at: int | None = None) -> str:
    """Relative signed media URL for a stored file name."""
    expires = int(expires_at if expires_at is not None else media_expiry())
    signature = sign_media_path(name, expires_at=expires)
    query = urlencode({'exp': expires, 'sig': signature})
    return f'/media/{quote(name)}?{query}'


def _invalid_link():
    return JsonResponse(
        {'code': 'MEDIA_LINK_INVALID', 'message': 'The media link is invalid or has expired.'},
        status=403,
    )


def serve_media(request, path):
    """Serve `path` under MEDIA_ROOT only with a valid, unexpired signature."""
    if request.method not in ('GET', 'HEAD'):
        return HttpResponseNotAllowed(['GET', 'HEAD'])
    expires_param = request.GET.get('exp')
    signature = request.GET.get('sig') or ''
    if not verify_media_access(path, expires_param, signature):
        return _invalid_link()

    normalized = posixpath.normpath(path or '').lstrip('/')
    if (
        not normalized
        or normalized.startswith('..')
        or normalized.split('/', 1)[0] in _BLOCKED_PREFIXES
    ):
        raise Http404('Media not found.')
    try:
        full_path = safe_join(str(settings.MEDIA_ROOT), *normalized.split('/'))
    except SuspiciousFileOperation:
        raise Http404('Media not found.')
    try:
        handle = open(full_path, 'rb')
    except OSError:
        raise Http404('Media not found.')

    content_type = mimetypes.guess_type(full_path)[0] or 'application/octet-stream'
    response = FileResponse(handle, content_type=content_type)
    try:
        response['Content-Length'] = str(os.path.getsize(full_path))
    except OSError:
        pass
    max_age = max(0, int(expires_param) - int(time.time()))
    response['Cache-Control'] = f'private, max-age={max_age}'
    return response
