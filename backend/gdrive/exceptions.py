"""Typed failures for the Google Drive integration.

Every failure that can reach the API consumer is expressed as one of the
exceptions here (or mapped to one via :func:`map_http_error`), so responses
always have the stable ``{'code', 'message'}`` shape and never leak raw
Google error bodies, which can contain account-identifying detail customers
should not have to parse.
"""

import json

from rest_framework.response import Response
from rest_framework.views import exception_handler

try:
    from google.auth.exceptions import GoogleAuthError
except ImportError:  # pragma: no cover - google-auth ships with services
    class GoogleAuthError(Exception):  # type: ignore[no-redef]
        """Fallback placeholder when google-auth is not installed."""

        pass

try:
    from googleapiclient.errors import HttpError
except ImportError:  # pragma: no cover - the client lib ships with services
    class HttpError(Exception):  # type: ignore[no-redef]
        """Fallback placeholder so this module imports without the client lib."""

        pass


class GoogleAPIError(Exception):
    """Base Drive failure carrying the wire ``code`` and HTTP status.

    Subclasses pin a code/status/message triple; the base constructor accepts
    the three values explicitly (positionally or by keyword) for one-off
    failures such as a failed OAuth token exchange.
    """

    code = 'GOOGLE_API_ERROR'
    http_status = 502
    message = 'Google Drive request failed.'

    def __init__(self, code=None, http_status=None, message=None):
        self.code = code if code is not None else type(self).code
        self.http_status = http_status if http_status is not None else type(self).http_status
        self.message = message if message is not None else type(self).message
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


class GoogleNotConnected(GoogleAPIError):
    code = 'GOOGLE_NOT_CONNECTED'
    http_status = 400
    message = 'Connect your Google Drive first.'

    def __init__(self, message=None, code=None, http_status=None):
        super().__init__(code=code, http_status=http_status, message=message)


class StorageQuotaExceeded(GoogleAPIError):
    code = 'STORAGE_QUOTA_EXCEEDED'
    http_status = 507
    message = 'Your Google Drive storage is full.'

    def __init__(self, message=None, code=None, http_status=None):
        super().__init__(code=code, http_status=http_status, message=message)


class InvalidFile(GoogleAPIError):
    code = 'INVALID_FILE'
    http_status = 400
    message = 'The uploaded file is invalid.'

    def __init__(self, message=None, code=None, http_status=None):
        super().__init__(code=code, http_status=http_status, message=message)


class UnsupportedFileType(GoogleAPIError):
    code = 'UNSUPPORTED_FILE_TYPE'
    http_status = 415
    message = 'Unsupported file type.'

    def __init__(self, message=None, code=None, http_status=None):
        super().__init__(code=code, http_status=http_status, message=message)


class FileTooLarge(GoogleAPIError):
    code = 'FILE_TOO_LARGE'
    http_status = 413
    message = 'File exceeds the maximum upload size.'

    def __init__(self, message=None, code=None, http_status=None):
        super().__init__(code=code, http_status=http_status, message=message)


class GoogleRateLimited(GoogleAPIError):
    code = 'GOOGLE_RATE_LIMITED'
    http_status = 429
    message = 'Google API rate limit reached. Try again shortly.'

    def __init__(self, message=None, code=None, http_status=None):
        super().__init__(code=code, http_status=http_status, message=message)


class GalleryFileNotFound(GoogleAPIError):
    code = 'FILE_NOT_FOUND'
    http_status = 404
    message = 'Screenshot not found.'

    def __init__(self, message=None, code=None, http_status=None):
        super().__init__(code=code, http_status=http_status, message=message)


class PermissionDenied(GoogleAPIError):
    """Drive-scoped permission failure (distinct from DRF/Django's classes)."""

    code = 'PERMISSION_DENIED'
    http_status = 403
    message = 'You do not have access to this screenshot.'

    def __init__(self, message=None, code=None, http_status=None):
        super().__init__(code=code, http_status=http_status, message=message)


class InvalidOAuthState(GoogleAPIError):
    code = 'INVALID_OAUTH_STATE'
    http_status = 400
    message = 'Invalid or expired OAuth state. Please log in again.'

    def __init__(self, message=None, code=None, http_status=None):
        super().__init__(code=code, http_status=http_status, message=message)


class GoogleReauthRequired(Exception):
    """The stored refresh token no longer works; the user must reconnect.

    Kept separate from :class:`GoogleAPIError` because it maps to 401 and the
    front end reacts by restarting the OAuth flow rather than showing a
    generic Drive error.
    """

    code = 'GOOGLE_REAUTH_REQUIRED'
    http_status = 401
    message = (
        'Your Google Drive connection has expired or been revoked. '
        'Please reconnect your Google account.'
    )

    def __init__(self, message=None):
        self.message = message if message is not None else type(self).message
        # Expose the wire code/status on the instance too, mirroring
        # GoogleAPIError, so generic handlers can treat both uniformly.
        self.code = type(self).code
        self.http_status = type(self).http_status
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


def _http_status(exc) -> int | None:
    """Best-effort HTTP status from a Google ``HttpError`` (or a duck-typed fake)."""
    candidates = []
    resp = getattr(exc, 'resp', None)
    if isinstance(resp, dict):
        candidates.append(resp.get('status'))
    elif resp is not None:
        candidates.append(getattr(resp, 'status', None))
    candidates.append(getattr(exc, 'status', None))
    candidates.append(getattr(exc, 'status_code', None))
    # Some fakes stash the status directly on ``code``.
    candidates.append(getattr(exc, 'code', None) if not isinstance(exc, GoogleAPIError) else None)

    for candidate in candidates:
        if candidate is None:
            continue
        try:
            return int(candidate)
        except (TypeError, ValueError):
            continue
    return None


def _http_reason(exc) -> str:
    """Extract ``errors[0].reason`` from a Google error body, if present.

    The body is inspected only to classify the failure; it is never copied
    into the mapped exception, so raw Google payloads cannot leak to clients.
    Note the JSON body is consulted *before* ``exc.reason``: on a real
    ``HttpError`` that attribute is the HTTP reason phrase (``"Forbidden"``),
    whereas Google quota/rate-limit classification lives in the body's
    ``errors[0].reason`` value.
    """

    def _attr_reason() -> str:
        # Fallback for doubles that carry the Google reason directly on the
        # exception instead of in a JSON body.
        attr_reason = getattr(exc, 'reason', None)
        return attr_reason if isinstance(attr_reason, str) else ''

    content = getattr(exc, 'content', None)
    if content is None:
        resp = getattr(exc, 'resp', None)
        if isinstance(resp, dict):
            content = resp.get('content') or resp.get('data')
        elif resp is not None:
            content = getattr(resp, 'content', None) or getattr(resp, 'data', None)
    if content is None:
        return _attr_reason()

    if isinstance(content, bytes):
        content = content.decode('utf-8', errors='ignore')
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except (TypeError, ValueError):
            return _attr_reason()
    if not isinstance(content, dict):
        return _attr_reason()

    error = content.get('error') if isinstance(content.get('error'), dict) else content
    errors = error.get('errors') if isinstance(error, dict) else None
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        first_reason = errors[0].get('reason')
        if isinstance(first_reason, str):
            return first_reason
    if isinstance(error, dict):
        direct_reason = error.get('reason')
        if isinstance(direct_reason, str) and direct_reason:
            return direct_reason
    return _attr_reason()


def _is_http_error_like(exc) -> bool:
    """True for real ``HttpError``s and for test doubles shaped like them."""
    if isinstance(exc, HttpError):
        return True
    resp = getattr(exc, 'resp', None)
    return resp is not None and (
        getattr(exc, 'content', None) is not None
        or (isinstance(resp, dict) and 'status' in resp)
        or getattr(resp, 'status', None) is not None
    )


def map_http_error(exc: HttpError) -> GoogleAPIError:
    """Translate a Google ``HttpError`` into a typed, client-safe error.

    Classification checks the machine-readable ``reason`` first because
    Google reports quota and rate-limit failures as 403s distinguished only
    by that reason; the HTTP status is the fallback signal.
    """
    reason = _http_reason(exc)
    status = _http_status(exc)

    if reason == 'storageQuotaExceeded':
        return StorageQuotaExceeded()
    if reason in {'rateLimitExceeded', 'userRateLimitExceeded'}:
        return GoogleRateLimited()
    if status == 404:
        return GalleryFileNotFound()
    if status == 403:
        return PermissionDenied()
    return GoogleAPIError(
        code='GOOGLE_API_ERROR',
        http_status=502,
        message='Google Drive request failed.',
    )


def google_exception_handler(exc, context):
    """DRF exception handler that renders gdrive errors as ``{code, message}``.

    Registered centrally as the project's ``EXCEPTION_HANDLER``; anything
    that is not a gdrive/Google error falls through to DRF's default handler
    unchanged so unrelated endpoints keep their usual error shape.
    """
    if isinstance(exc, GoogleReauthRequired):
        return Response(
            {'code': 'GOOGLE_REAUTH_REQUIRED', 'message': exc.message},
            status=401,
        )
    if isinstance(exc, GoogleAuthError):
        return Response(
            {
                'code': 'GOOGLE_REAUTH_REQUIRED',
                'message': GoogleReauthRequired.message,
            },
            status=401,
        )
    if isinstance(exc, GoogleAPIError):
        return Response(
            {'code': exc.code, 'message': exc.message},
            status=exc.http_status,
        )
    if _is_http_error_like(exc):
        mapped = map_http_error(exc)
        return Response(
            {'code': mapped.code, 'message': mapped.message},
            status=mapped.http_status,
        )
    return exception_handler(exc, context)
