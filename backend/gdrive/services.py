"""Google Drive service layer: OAuth, folder/quota access, upload, sync.

This module is the only place that talks to Google. Views call these
functions and let the typed exceptions from ``gdrive.exceptions`` bubble up
to the central exception handler, so HTTP mapping lives in exactly one
place. Nothing here returns token material to callers: decrypted tokens are
used to build Google credentials in memory and then discarded.
"""

import hashlib
import hmac
import io
import logging
import os
import secrets
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone
from google.auth.exceptions import GoogleAuthError, RefreshError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

from .exceptions import (
    GoogleAPIError,
    GoogleNotConnected,
    GoogleReauthRequired,
    InvalidOAuthState,
    PermissionDenied,
    StorageQuotaExceeded,
    map_http_error,
)
from .hosts import DEFAULT_REDIRECT_URI, effective_redirect_uri
from .models import (
    DriveStorageSnapshot,
    DriveSyncRecord,
    Gallery,
    GalleryMember,
    GoogleDriveConnection,
    OAuthState,
    Screenshot,
    UploadRecord,
)

# Derived preview cache settings are read at runtime so tests/media moves apply.
# (Defaults live in config.settings.)
_DEFAULT_REDIRECT_URI = DEFAULT_REDIRECT_URI
_DEFAULT_SCOPES = [
    'openid',
    'https://www.googleapis.com/auth/userinfo.email',
    'https://www.googleapis.com/auth/userinfo.profile',
    'https://www.googleapis.com/auth/drive.file',
]
_SCOPE_ALIASES = {
    'email': 'https://www.googleapis.com/auth/userinfo.email',
    'profile': 'https://www.googleapis.com/auth/userinfo.profile',
}
_TOKEN_URI = 'https://oauth2.googleapis.com/token'
_REVOKE_URL = 'https://oauth2.googleapis.com/revoke'
_FOLDER_NAME = 'ScreenshotLibrary'
_FOLDER_MIME_TYPE = 'application/vnd.google-apps.folder'
logger = logging.getLogger(__name__)


def _setting(name, default):
    return getattr(settings, name, default)


def _oauth_scopes() -> list[str]:
    """Return unique canonical scopes for Google's token response."""
    scopes = []
    for scope in list(_setting('GOOGLE_OAUTH_SCOPES', _DEFAULT_SCOPES) or _DEFAULT_SCOPES):
        canonical_scope = _SCOPE_ALIASES.get(scope, scope)
        if canonical_scope not in scopes:
            scopes.append(canonical_scope)
    return scopes


def _ensure_aware(value):
    """Return `value` as a timezone-aware datetime (naive means UTC).

    Google returns naive expiry/creation times in places, while Django with
    ``USE_TZ`` requires aware values on save; untouched non-datetime values
    (e.g. from test doubles) pass through as-is.
    """
    if isinstance(value, datetime):
        if timezone.is_naive(value):
            return timezone.make_aware(value, dt_timezone.utc)
        return value
    return value


def _naive_utc(value):
    """Return `value` as a naive UTC datetime, the form google-auth expects.

    The library compares expiry against its own naive-UTC clock in places;
    handing it an aware datetime crashes ``Credentials.expired`` with a
    naive-vs-aware TypeError (seen live against a real connection).
    """
    if not isinstance(value, datetime):
        return value
    if timezone.is_aware(value):
        return value.astimezone(dt_timezone.utc).replace(tzinfo=None)
    return value


def _is_token_expired(expiry) -> bool:
    """Expiry check on our side, mirroring google-auth's five-minute skew."""
    if not isinstance(expiry, datetime):
        return True
    return timezone.now() >= _ensure_aware(expiry) - timedelta(minutes=5)


def preview_expiry(now=None) -> int:
    """Stable unix expiry bucketed by the configured URL window."""
    window = max(60, int(_setting('DRIVE_PREVIEW_URL_TTL_SECONDS', 6 * 60 * 60)))
    current = int(time.time() if now is None else now)
    return (current // window + 2) * window


# Domain-separated salt for signed preview capabilities. v2 keeps current
# tokens apart from the retired TimestampSigner format, which shared the old
# salt and let a token dropped of its `exp` query parameter verify forever.
_PREVIEW_SIGNER_SALT = 'gdrive.preview.v2'


def sign_drive_preview(google_file_id: str, expires_at: int | None = None) -> str:
    """Signature for one file's preview URL, bound to an explicit expiry.

    ``expires_at`` is bucketed by :func:`preview_expiry` so repeated API
    responses hand out the exact same URL for hours and browser caches can
    reuse the image.
    """
    expires = int(expires_at if expires_at is not None else preview_expiry())
    return signing.Signer(salt=_PREVIEW_SIGNER_SALT).sign(f'{google_file_id}:{expires}')


def verify_drive_preview(
    google_file_id: str, token: str, expires_at: int | str | None = None
) -> bool:
    """Verify a signed preview token against an explicit, unexpired `exp`.

    The expiry is mandatory and checked on our clock: a token without one, an
    expired one, a token signed under a different key (a rotated or default
    SECRET_KEY), or one in the retired timestamp-signature format is rejected.
    """
    if not token or expires_at is None:
        return False
    try:
        expires = int(expires_at)
    except (TypeError, ValueError):
        return False
    if expires <= int(time.time()):
        return False
    try:
        signed = signing.Signer(salt=_PREVIEW_SIGNER_SALT).unsign(token)
    except signing.BadSignature:
        return False
    return signed == f'{google_file_id}:{expires}'


def build_drive_preview_path(google_file_id: str, expires_at: int | None = None) -> str:
    """Relative signed preview URL with an explicit, stable expiry."""
    expires = int(expires_at if expires_at is not None else preview_expiry())
    signature = sign_drive_preview(google_file_id, expires_at=expires)
    query = urllib.parse.urlencode({'exp': expires, 'sig': signature})
    return f'/api/drive/files/{google_file_id}/preview/?{query}'


def _preview_cache_dir() -> Path:
    configured = _setting('DRIVE_PREVIEW_CACHE_DIR', '') or ''
    if configured:
        return Path(configured)
    # Never under MEDIA_ROOT: cached Drive bytes must not be reachable through
    # the local-media route.
    return Path(settings.BASE_DIR) / 'drive-cache'


def _preview_cache_path(google_file_id: str) -> Path:
    digest = hashlib.sha256(google_file_id.encode('utf-8')).hexdigest()
    return _preview_cache_dir() / digest[:2] / digest


def get_cached_drive_path(google_file_id: str) -> Path | None:
    """Return the cached file path for `google_file_id`, or None when absent/expired."""
    path = _preview_cache_path(google_file_id)
    try:
        stat = path.stat()
    except OSError:
        return None
    ttl = int(_setting('DRIVE_PREVIEW_CACHE_TTL_SECONDS', 7 * 24 * 60 * 60))
    if ttl <= 0 or time.time() - stat.st_mtime > ttl:
        try:
            path.unlink()
        except OSError:
            pass
        return None
    try:
        os.utime(path, None)
    except OSError:
        pass
    return path


def prune_preview_cache() -> None:
    """Drop expired entries and oldest files until the cache fits its budget."""
    cache_dir = _preview_cache_dir()
    if not cache_dir.exists():
        return
    max_total = int(_setting('DRIVE_PREVIEW_CACHE_MAX_BYTES', 3 * 1024 * 1024 * 1024))
    ttl = int(_setting('DRIVE_PREVIEW_CACHE_TTL_SECONDS', 7 * 24 * 60 * 60))
    now = time.time()
    entries = []
    for path in cache_dir.rglob('*'):
        if not path.is_file() or path.name.endswith('.tmp'):
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        if ttl > 0 and now - stat.st_mtime > ttl:
            try:
                path.unlink()
            except OSError:
                pass
            continue
        entries.append((stat.st_mtime, stat.st_size, path))
    total = sum(size for _mtime, size, _path in entries)
    if total <= max_total:
        return
    for _mtime, size, path in sorted(entries):
        if total <= max_total:
            break
        try:
            path.unlink()
        except OSError:
            continue
        total -= size


def delete_cached_drive_file(google_file_id: str) -> None:
    try:
        _preview_cache_path(google_file_id).unlink()
    except OSError:
        pass


def store_cached_drive_bytes(google_file_id: str, payload: bytes) -> bool:
    """Atomically seed the preview cache for `google_file_id` with `payload`.

    Upload-time seeding lets the first preview request be served from local
    disk without fetching the file back from Drive. Returns ``True`` only when
    a cache file was published; disabled settings, empty payloads, oversized
    files, and storage errors return ``False`` without raising.
    """
    if not payload:
        return False
    ttl = int(_setting('DRIVE_PREVIEW_CACHE_TTL_SECONDS', 7 * 24 * 60 * 60))
    if ttl <= 0:
        return False
    max_total = int(_setting('DRIVE_PREVIEW_CACHE_MAX_BYTES', 3 * 1024 * 1024 * 1024))
    if max_total <= 0:
        return False
    max_file = int(_setting('DRIVE_PREVIEW_CACHE_MAX_FILE_BYTES', 25 * 1024 * 1024))
    if max_file <= 0 or len(payload) > max_file:
        return False

    target = _preview_cache_path(google_file_id)
    tmp_path = target.with_name(f'{target.name}.{uuid.uuid4().hex}.tmp')
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp_path, 'wb') as handle:
            handle.write(payload)
        os.replace(tmp_path, target)
    except OSError:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        return False
    try:
        prune_preview_cache()
    except OSError:
        pass
    return True


def stream_cached_drive_bytes(google_file_id: str, chunks):
    """Yield Drive chunks while writing a bounded disk cache copy.

    A cache failure never interrupts the client stream; the partial temp file
    is removed and only a complete response is atomically published.
    """
    max_file = int(_setting('DRIVE_PREVIEW_CACHE_MAX_FILE_BYTES', 25 * 1024 * 1024))
    target = _preview_cache_path(google_file_id)
    tmp_path = target.with_name(f'{target.name}.{uuid.uuid4().hex}.tmp')
    handle = None
    if max_file > 0:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            handle = open(tmp_path, 'wb')
        except OSError:
            handle = None

    total = 0
    completed = False
    try:
        for chunk in chunks:
            if handle is not None:
                total += len(chunk)
                if total > max_file:
                    handle.close()
                    handle = None
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass
                else:
                    try:
                        handle.write(chunk)
                    except OSError:
                        handle.close()
                        handle = None
                        try:
                            tmp_path.unlink()
                        except OSError:
                            pass
            yield chunk
        if handle is not None:
            handle.close()
            handle = None
            try:
                os.replace(tmp_path, target)
                completed = True
            except OSError:
                pass
    finally:
        if handle is not None:
            handle.close()
        if not completed:
            try:
                tmp_path.unlink()
            except OSError:
                pass
    if completed:
        prune_preview_cache()


def _int_or_none(value):
    """Parse Google's stringified integers, returning ``None`` when absent."""
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_drive_time(value):
    """Parse an RFC 3339 Drive timestamp into an aware datetime, or ``None``."""
    if not value:
        return None
    if isinstance(value, datetime):
        return _ensure_aware(value)
    try:
        text = str(value).replace('Z', '+00:00')
        parsed = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return _ensure_aware(parsed)


def google_client_config() -> dict:
    """OAuth client config for ``Flow.from_client_config``.

    Fails fast with a clean 503 when the client id/secret are missing,
    because every OAuth entry point would otherwise die later with an
    opaque error from the Google libraries.
    """
    client_id = _setting('GOOGLE_CLIENT_ID', '') or ''
    client_secret = _setting('GOOGLE_CLIENT_SECRET', '') or ''
    if not client_id or not client_secret:
        # A clean 503 the frontend can show verbatim, rather than a 500
        # stack page, until the operator fills in the OAuth client.
        raise GoogleAPIError(
            'GOOGLE_NOT_CONFIGURED',
            503,
            'Google sign-in is not configured on the server yet.',
        )
    redirect_uri = effective_redirect_uri(
        _setting('GOOGLE_REDIRECT_URI', _DEFAULT_REDIRECT_URI)
    )
    return {
        'web': {
            'client_id': client_id,
            'client_secret': client_secret,
            'redirect_uris': [redirect_uri],
            'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
            'token_uri': _TOKEN_URI,
        }
    }


def build_flow(redirect_uri=None, code_verifier=None) -> Flow:
    """Build an OAuth flow for the configured client and scopes."""
    config = google_client_config()
    scopes = _oauth_scopes()
    flow_redirect_uri = (
        effective_redirect_uri(redirect_uri)
        if redirect_uri is not None
        else effective_redirect_uri(_setting('GOOGLE_REDIRECT_URI', _DEFAULT_REDIRECT_URI))
    )
    flow_kwargs = {'redirect_uri': flow_redirect_uri}
    if code_verifier:
        # Pass the persisted verifier through the library's constructor so it
        # is restored as part of the OAuth session used by fetch_token().
        flow_kwargs['code_verifier'] = code_verifier
    return Flow.from_client_config(config, scopes=scopes, **flow_kwargs)


def _browser_nonce_hash(browser_nonce) -> str:
    if not browser_nonce:
        return ''
    return hashlib.sha256(str(browser_nonce).encode('utf-8')).hexdigest()


def _browser_nonce_matches(row, browser_nonce) -> bool:
    expected = getattr(row, 'browser_nonce_hash', '') or ''
    if not expected or not browser_nonce:
        return False
    return hmac.compare_digest(expected, _browser_nonce_hash(browser_nonce))


def _revoke_token(token) -> None:
    """Best-effort revocation of one token at Google; never raises."""
    if not token:
        return
    try:
        data = urllib.parse.urlencode(
            {'token': token, 'token_type_hint': 'refresh_token'}
        ).encode('utf-8')
        urllib.request.urlopen(_REVOKE_URL, data=data)
    except Exception:
        pass


def authorization_url_for_user(user) -> tuple[str, str, str]:
    """Start an OAuth flow for `user`; return ``(url, state, browser_nonce)``.

    The state row binds the eventual callback to this user, the PKCE verifier
    is stored alongside it, and only the SHA-256 hash of a fresh per-flow
    browser nonce is persisted. The caller hands the plaintext nonce to the
    initiating browser in a signed HttpOnly cookie, so a leaked state alone
    cannot complete the flow from a different browser.
    """
    OAuthState.purge_expired()
    flow = build_flow()
    # Passing no state lets the flow generate one and return it with the URL.
    url, state = flow.authorization_url(access_type='offline', prompt='consent')
    verifier = getattr(flow, 'code_verifier', '') or ''
    browser_nonce = secrets.token_urlsafe(32)
    OAuthState.objects.create(
        state=state,
        user=user,
        code_verifier=verifier or '',
        browser_nonce_hash=_browser_nonce_hash(browser_nonce),
    )
    return url, state, browser_nonce


def discard_oauth_state(state: str, browser_nonce=None) -> None:
    """Consume a pending state without exchanging a code.

    Used when the callback closes the flow with an outcome other than a code
    (consent declined, provider error): the attempt is over, so its state must
    not stay replayable by a later callback until the expiry sweep catches it.
    The row is deleted only when `browser_nonce` matches the initiating
    browser, so another browser cannot burn someone else's pending state.
    """
    if not state:
        return
    row = OAuthState.objects.filter(state=state).first()
    if row is not None and _browser_nonce_matches(row, browser_nonce):
        row.delete()


def exchange_code(code, state, browser_nonce=None) -> GoogleDriveConnection:
    """Complete an OAuth flow: validate state, exchange, connect the account.

    The user is resolved from the state row, not from the request session,
    but the state alone is no longer the credential: the browser completing
    the flow must also present the per-flow nonce minted at login (delivered
    as a signed HttpOnly cookie). Its SHA-256 hash is compared against the
    row before any token exchange; a missing or mismatched nonce consumes
    the state and fails without touching any connection.

    The state row is deleted *before* the token exchange so it is strictly
    single-use even if the exchange fails. Folder initialization happens
    after the connection (and its tokens) are safely persisted, so a Drive
    hiccup there cannot lose a valid connection.
    """
    OAuthState.purge_expired()
    row = OAuthState.objects.filter(state=state).first()
    if row is None or (timezone.now() - row.created_at) > timedelta(minutes=30):
        raise InvalidOAuthState()

    user = row.user
    code_verifier = row.code_verifier or None
    nonce_matches = _browser_nonce_matches(row, browser_nonce)
    row.delete()
    if not nonce_matches:
        raise InvalidOAuthState()

    flow = build_flow(code_verifier=code_verifier)
    try:
        flow.fetch_token(code=code)
    except Exception as exc:
        if getattr(exc, 'error', None) == 'invalid_grant':
            raise GoogleAPIError(
                code='GOOGLE_AUTH_CODE_INVALID',
                http_status=400,
                message='Google authorization could not be verified. Start sign-in again.',
            ) from exc
        logger.exception('Google OAuth token exchange failed.')
        raise GoogleAPIError(
            code='GOOGLE_TOKEN_EXCHANGE_FAILED',
            http_status=502,
            message='Google sign-in failed. Please try again.',
        ) from exc

    creds = flow.credentials
    try:
        info = id_token.verify_oauth2_token(
            creds.id_token,
            GoogleRequest(),
            audience=_setting('GOOGLE_CLIENT_ID', '') or '',
        )
    except ValueError as exc:
        # A malformed, expired or wrong-audience ID token is a failed
        # sign-in, not a server fault: map it to the same typed error as a
        # rejected code exchange so callers (and the browser callback) can
        # report it instead of crashing with a 500.
        logger.exception('Google ID token verification failed.')
        raise GoogleAPIError(
            code='GOOGLE_ID_TOKEN_INVALID',
            http_status=400,
            message='Google authorization could not be verified. Start sign-in again.',
        ) from exc
    sub = info['sub']
    email = info.get('email', '') or ''

    access_token = getattr(creds, 'token', None)
    refresh_token = getattr(creds, 'refresh_token', None)
    # Captured inside the transaction below; acted on only after it commits.
    is_cross_account = False
    old_file_ids: list[str] = []
    old_refresh_token = ''

    with transaction.atomic():
        existing_by_account = GoogleDriveConnection.objects.filter(
            google_account_id=sub
        ).first()
        if existing_by_account is not None and existing_by_account.user_id != user.id:
            raise PermissionDenied(
                'This Google account is already connected to another user.'
            )

        # Both uniques must hold (per-user and per-Google-account). Reusing
        # the user's own row when they reconnect keeps one row per user while
        # still enforcing that no account can belong to two users (above).
        connection = GoogleDriveConnection.objects.filter(user=user).first()
        if connection is None:
            connection = existing_by_account
        if connection is None:
            connection = GoogleDriveConnection(user=user, google_account_id=sub)
        else:
            is_cross_account = bool(
                connection.google_account_id
                and connection.google_account_id != sub
            )
            if not is_cross_account:
                connection.google_account_id = sub

        if is_cross_account:
            # A still-connected connection must be explicitly disconnected
            # before a different Google account can take its place; silently
            # re-keying it would strand the old account's artifacts (screenshots,
            # covers, cached previews, storage references) on the new grant.
            if connection.is_connected:
                raise PermissionDenied(
                    'Disconnect your current Google account before connecting '
                    'a different Google account.'
                )
            # Explicitly disconnected: detach every old-account artifact so
            # nothing can serve the previous account's files after rebind.
            try:
                old_refresh_token = connection.get_refresh_token()
            except Exception:
                old_refresh_token = ''
            old_file_ids = list(
                Screenshot.objects.filter(connection=connection)
                .values_list('google_file_id', flat=True)
            )
            Screenshot.objects.filter(connection=connection).update(
                status=Screenshot.DISCONNECTED
            )
            if old_file_ids:
                from archive.models import Collection

                Collection.objects.filter(
                    cover_drive_file_id__in=old_file_ids
                ).update(cover_drive_file_id='')
            UploadRecord.objects.filter(connection=connection).update(
                connection=None
            )
            from storage.models import ImageLocation, StorageAccount

            drive_accounts = StorageAccount.objects.filter(
                provider=StorageAccount.GDRIVE,
                credentials_reference=f'gdrive-connection:{connection.pk}',
            )
            ImageLocation.objects.filter(storage_account__in=drive_accounts).delete()
            if old_file_ids:
                ImageLocation.objects.filter(
                    storage_account__provider=StorageAccount.GDRIVE,
                    object_key__in=old_file_ids,
                ).delete()
            connection.drive_folder_id = ''
            connection.last_synced_at = None
            connection.google_account_id = sub

        connection.google_email = email
        if access_token:
            connection.set_access_token(access_token)
        elif is_cross_account:
            # Never serve/reuse the previous account's access token.
            connection.set_access_token(None)
        if refresh_token:
            # Google only sends a refresh token on first consent; a missing
            # one must never overwrite the stored credential with nothing —
            # unless the account changed, in which case carrying the old
            # grant across would act on the wrong Google account.
            connection.set_refresh_token(refresh_token)
        elif is_cross_account:
            connection.set_refresh_token(None)
        connection.token_expiry = _ensure_aware(getattr(creds, 'expiry', None))
        connection.is_connected = True
        connection.reauth_required = bool(is_cross_account and not refresh_token)
        connection.save()

    if is_cross_account:
        # Defensively revoke any residual old-account grant (normally already
        # revoked by disconnect) and drop its cached previews. Both are
        # best-effort and run before the new folder is resolved.
        _revoke_token(old_refresh_token)
        for google_file_id in old_file_ids:
            delete_cached_drive_file(google_file_id)

    # Membership first: it must persist even if Drive folder setup fails.
    GalleryMember.ensure_member(user)
    ensure_screenshot_library_folder(connection)
    return connection


def disconnect_connection(connection) -> None:
    """Revoke the connection's tokens at Google and clear them locally.

    Revocation is best-effort (the token may already be dead, which is often
    exactly why the user is disconnecting), but local clearing always runs.
    The Drive folder id and historical screenshots are intentionally kept so
    a later reconnect reuses the same library instead of orphaning it.
    """
    try:
        token = connection.get_refresh_token() or connection.get_access_token()
    except Exception:
        token = None
    _revoke_token(token)

    connection.set_access_token(None)
    connection.set_refresh_token(None)
    connection.is_connected = False
    connection.reauth_required = False
    connection.save(
        update_fields=[
            'access_token',
            'refresh_token',
            'is_connected',
            'reauth_required',
            'updated_at',
        ]
    )


def _mark_reauth_required(connection) -> None:
    connection.reauth_required = True
    connection.save()


def get_credentials(connection) -> Credentials:
    """Build (and, when expired, refresh) Google credentials for a connection.

    A failed refresh means the stored grant is gone — expired, revoked, or
    the password changed — so the connection is flagged ``reauth_required``
    and the caller gets ``GoogleReauthRequired``, which the front end turns
    into a reconnect prompt instead of a generic error.
    """
    # Imported here so the module-level Google imports stay exactly the
    # patched surface; RefreshError is a GoogleAuthError subclass, but both
    # are named explicitly to document the failure family being handled.
    from google.auth.exceptions import GoogleAuthError

    access_token = connection.get_access_token()
    refresh_token = connection.get_refresh_token()

    class _ConnectionCredentials(Credentials):
        """Mark the connection when a lazy token refresh fails mid-request."""

        def refresh(self, request):
            try:
                return super().refresh(request)
            except (RefreshError, GoogleAuthError) as exc:
                _mark_reauth_required(connection)
                raise GoogleReauthRequired() from exc

    creds = _ConnectionCredentials(
        token=access_token or None,
        refresh_token=refresh_token or None,
        token_uri=_TOKEN_URI,
        client_id=_setting('GOOGLE_CLIENT_ID', '') or '',
        client_secret=_setting('GOOGLE_CLIENT_SECRET', '') or '',
        expiry=_naive_utc(connection.token_expiry),
    )

    if _is_token_expired(connection.token_expiry):
        if not refresh_token:
            _mark_reauth_required(connection)
            raise GoogleReauthRequired()
        try:
            creds.refresh(GoogleRequest())
        except GoogleReauthRequired:
            raise
        except (RefreshError, GoogleAuthError) as exc:
            _mark_reauth_required(connection)
            raise GoogleReauthRequired() from exc
        new_access_token = getattr(creds, 'token', None)
        if new_access_token:
            connection.set_access_token(new_access_token)
        new_refresh_token = getattr(creds, 'refresh_token', None)
        if new_refresh_token:
            connection.set_refresh_token(new_refresh_token)
        connection.token_expiry = _ensure_aware(getattr(creds, 'expiry', None))
        connection.reauth_required = False
        connection.save()

    return creds


def get_drive_service(connection):
    """Return an authenticated Drive v3 service for `connection`."""
    return build(
        'drive',
        'v3',
        credentials=get_credentials(connection),
        cache_discovery=False,
    )


def _http_error_status(exc) -> int | None:
    resp = getattr(exc, 'resp', None)
    status = getattr(resp, 'status', None) if not isinstance(resp, dict) else resp.get('status')
    if status is None:
        return None
    try:
        return int(status)
    except (TypeError, ValueError):
        return None


def ensure_screenshot_library_folder(connection, service=None) -> str:
    """Find or create the ``ScreenshotLibrary`` folder; return its Drive id.

    The id is persisted on the connection so later uploads/syncs skip the
    search. A stored id that Drive reports as gone (404) falls through to
    search/create rather than failing forever on a deleted folder.
    """
    service = service or get_drive_service(connection)

    folder_id = connection.drive_folder_id
    if folder_id:
        try:
            service.files().get(fileId=folder_id, fields='id').execute()
            return folder_id
        except HttpError as exc:
            if _http_error_status(exc) != 404:
                raise map_http_error(exc) from exc
            # Stale pointer: fall through and (re)discover the folder.

    try:
        query = (
            "name = 'ScreenshotLibrary' and "
            "mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        )
        response = service.files().list(
            q=query, fields='files(id,name)', pageSize=1
        ).execute()
        files = response.get('files', []) if isinstance(response, dict) else []
        if files:
            folder_id = files[0]['id']
        else:
            folder_id = service.files().create(
                body={'name': _FOLDER_NAME, 'mimeType': _FOLDER_MIME_TYPE},
                fields='id',
            ).execute()['id']
    except HttpError as exc:
        raise map_http_error(exc) from exc

    connection.drive_folder_id = folder_id
    connection.save()
    return folder_id


def _escape_drive_query(value: str) -> str:
    """Escape a literal for use inside a single-quoted Drive query string."""
    return value.replace('\\', '\\\\').replace("'", "\\'")


def ensure_series_folder(
    connection, series_name, library_folder_id=None, service=None
) -> str:
    """Find or create ``ScreenshotLibrary/<series_name>``; return its Drive id.

    Falls back to the library folder itself when there is no series name, so
    callers always get a usable parent.
    """
    service = service or get_drive_service(connection)
    library_id = library_folder_id or ensure_screenshot_library_folder(
        connection, service=service
    )
    name = (series_name or '').strip()
    if not name:
        return library_id

    # Two uploads for a brand-new series can race: both searches miss, then
    # both create a folder and the series ends up split across two. Lock the
    # connection row so the find-or-create runs one upload at a time.
    with transaction.atomic():
        GoogleDriveConnection.objects.select_for_update().get(pk=connection.pk)
        try:
            query = (
                f"name = '{_escape_drive_query(name)}' and "
                f"'{library_id}' in parents and "
                f"mimeType = '{_FOLDER_MIME_TYPE}' and trashed = false"
            )
            response = service.files().list(
                q=query, fields='files(id,name)', pageSize=1
            ).execute()
            files = response.get('files', []) if isinstance(response, dict) else []
            if files:
                return files[0]['id']
            return service.files().create(
                body={
                    'name': name,
                    'mimeType': _FOLDER_MIME_TYPE,
                    'parents': [library_id],
                },
                fields='id',
            ).execute()['id']
        except HttpError as exc:
            raise map_http_error(exc) from exc


def _library_folder_id_for_cleanup(connection, service) -> str:
    """Library folder id for housekeeping, without creating a missing folder."""
    if connection.drive_folder_id:
        return connection.drive_folder_id
    try:
        response = service.files().list(
            q=(
                f"name = '{_FOLDER_NAME}' and "
                f"mimeType = '{_FOLDER_MIME_TYPE}' and trashed = false"
            ),
            fields='files(id,name)', pageSize=1,
        ).execute()
    except HttpError as exc:
        raise map_http_error(exc) from exc
    files = response.get('files', []) if isinstance(response, dict) else []
    return files[0].get('id', '') if files else ''


def _folder_children(service, folder_id) -> list:
    response = service.files().list(
        q=f"'{folder_id}' in parents and trashed = false",
        fields='files(id)', pageSize=1,
    ).execute()
    return response.get('files', []) if isinstance(response, dict) else []


def cleanup_empty_series_folder(connection, series_name, service=None) -> bool:
    """Delete ``ScreenshotLibrary/<series_name>`` once it has no children.

    Best-effort housekeeping after a file delete or cover removal: any Drive
    failure is logged and swallowed so the archive operation still succeeds.
    Only empty folders are deleted; the library root itself stays in place.
    """
    name = (series_name or '').strip()
    if not name:
        return False
    try:
        service = service or get_drive_service(connection)
        library_id = _library_folder_id_for_cleanup(connection, service)
        if not library_id:
            return False
        response = service.files().list(
            q=(
                f"name = '{_escape_drive_query(name)}' and "
                f"'{library_id}' in parents and "
                f"mimeType = '{_FOLDER_MIME_TYPE}' and trashed = false"
            ),
            fields='files(id,name)', pageSize=10,
        ).execute()
        folders = response.get('files', []) if isinstance(response, dict) else []
        deleted = False
        for folder in folders:
            folder_id = folder.get('id') if isinstance(folder, dict) else None
            if not folder_id:
                continue
            if _folder_children(service, folder_id):
                continue
            try:
                service.files().delete(fileId=folder_id).execute()
                deleted = True
            except HttpError as exc:
                if _http_error_status(exc) != 404:
                    raise
        return deleted
    except Exception:
        logger.warning(
            'Could not clean up empty Drive folder for %r.', name, exc_info=True
        )
        return False


def prune_empty_series_folders(connection, service=None, *, dry_run=False) -> list[str]:
    """Delete every empty subfolder under the member's ScreenshotLibrary."""
    service = service or get_drive_service(connection)
    library_id = _library_folder_id_for_cleanup(connection, service)
    if not library_id:
        return []

    folders = []
    page_token = None
    while True:
        kwargs = {
            'q': (
                f"'{library_id}' in parents and "
                f"mimeType = '{_FOLDER_MIME_TYPE}' and trashed = false"
            ),
            'fields': 'nextPageToken,files(id,name)',
            'pageSize': 100,
        }
        if page_token:
            kwargs['pageToken'] = page_token
        try:
            response = service.files().list(**kwargs).execute()
        except HttpError as exc:
            raise map_http_error(exc) from exc
        if not isinstance(response, dict):
            response = {}
        folders.extend(
            entry for entry in (response.get('files') or [])
            if isinstance(entry, dict) and entry.get('id')
        )
        page_token = response.get('nextPageToken')
        if not page_token:
            break

    removed = []
    for folder in folders:
        folder_id = folder['id']
        try:
            children = _folder_children(service, folder_id)
        except HttpError as exc:
            raise map_http_error(exc) from exc
        if children:
            continue
        if not dry_run:
            try:
                service.files().delete(fileId=folder_id).execute()
            except HttpError as exc:
                if _http_error_status(exc) != 404:
                    raise map_http_error(exc) from exc
        removed.append(folder.get('name') or folder_id)
    return removed


def get_storage_quota(connection, service=None) -> dict:
    """Read Drive quota for `connection`, snapshot it, and return it as a dict.

    Google omits ``limit`` for unlimited accounts; that is reported as
    ``is_unlimited`` with a ``None`` limit/remaining rather than a fake zero.
    """
    service = service or get_drive_service(connection)
    try:
        data = service.about().get(fields='storageQuota').execute().get('storageQuota', {})
    except HttpError as exc:
        raise map_http_error(exc) from exc
    if not isinstance(data, dict):
        data = {}

    limit = _int_or_none(data.get('limit'))
    usage = _int_or_none(data.get('usage'))
    usage_in_drive = _int_or_none(data.get('usageInDrive'))
    usage_value = usage or 0
    usage_in_drive_value = usage_in_drive or 0
    is_unlimited = limit is None
    remaining = max(0, limit - usage_value) if limit is not None else None

    DriveStorageSnapshot.objects.create(
        connection=connection,
        limit_bytes=limit,
        usage_bytes=usage_value,
        usage_in_drive_bytes=usage_in_drive_value,
        remaining_bytes=remaining,
        is_unlimited=is_unlimited,
    )
    # Keep the storage-account row in sync so the storage card still has the
    # Drive limit even if snapshots are later pruned.
    from storage.models import StorageAccount

    StorageAccount.objects.filter(
        provider=StorageAccount.GDRIVE,
        credentials_reference=f'gdrive-connection:{connection.pk}',
    ).update(quota_bytes=limit)

    return {
        'connection_id': connection.id,
        'google_account_id': connection.google_account_id,
        'limit': limit,
        'usage': usage_value,
        'usageInDrive': usage_in_drive_value,
        'remaining_bytes': remaining,
        'is_unlimited': is_unlimited,
    }


def check_upload_fits(connection, size_bytes, service=None) -> dict:
    """Return the quota dict, raising ``StorageQuotaExceeded`` if it won't fit."""
    quota = get_storage_quota(connection, service=service)
    if (
        quota['limit'] is not None
        and quota['remaining_bytes'] is not None
        and quota['remaining_bytes'] < size_bytes
    ):
        raise StorageQuotaExceeded()
    return quota


def _detect_file_size(file_obj):
    """Best-effort byte length of an upload stream, restoring its position."""
    size = getattr(file_obj, 'size', None)
    if size is not None:
        try:
            return int(size)
        except (TypeError, ValueError):
            size = None
    try:
        position = file_obj.tell()
    except Exception:
        return None
    try:
        file_obj.seek(0, 2)
        size = file_obj.tell()
    except Exception:
        return None
    finally:
        try:
            file_obj.seek(position)
        except Exception:
            pass
    return size


def _probe_image_dimensions(file_obj):
    """Best-effort ``(width, height)`` via PIL, restoring the stream position."""
    width = height = None
    try:
        from PIL import Image
    except Exception:
        return None, None
    try:
        position = file_obj.tell()
    except Exception:
        position = None
    try:
        file_obj.seek(0)
        image = Image.open(file_obj)
        width, height = image.size
        # Deliberately no image.close(): closing a PIL image opened from a
        # caller-owned stream closes that stream too, which would destroy
        # the upload file before it is sent. Dropping the reference is safe.
    except Exception:
        width = height = None
    finally:
        try:
            file_obj.seek(position if position is not None else 0)
        except Exception:
            pass
    return width, height


def _fail_upload_record(record, code, message) -> None:
    record.status = 'failed'
    record.error_code = code
    record.error_message = message
    record.completed_at = timezone.now()
    record.save()


def upload_screenshot(
    connection, user, file_obj, filename, mime_type, description='', tags='',
    series_name='',
) -> Screenshot:
    """Upload one file into ``ScreenshotLibrary/<series_name>``.

    An ``UploadRecord`` is created up front and resolved to completed/failed,
    so both successes and failures are auditable. Image dimensions are
    probed (best-effort) before the stream is handed to the resumable
    uploader, since the stream cannot be rewound reliably mid-upload.
    """
    size = _detect_file_size(file_obj)
    record = UploadRecord.objects.create(
        user=user,
        connection=connection,
        original_filename=filename,
        file_size=size,
        mime_type=mime_type,
        status='uploading',
    )

    try:
        # Create the audit row before resolving the folder. Folder discovery
        # can call Drive and fail independently of the actual file upload.
        # The library lookup verifies a saved id and re-discovers the folder
        # if it was deleted in Drive, so the shortcut is never taken on trust.
        library_id = ensure_screenshot_library_folder(connection)
        folder_id = ensure_series_folder(
            connection, series_name, library_folder_id=library_id
        )
        check_upload_fits(connection, size or 0)
        width, height = _probe_image_dimensions(file_obj)
        try:
            file_obj.seek(0)
        except Exception:
            pass
        media = MediaIoBaseUpload(file_obj, mimetype=mime_type, resumable=True)
        body = {'name': filename, 'parents': [folder_id]}
        if description:
            body['description'] = description
        created = (
            get_drive_service(connection)
            .files()
            .create(
                body=body,
                media_body=media,
                fields='id,name,mimeType,size,createdTime,thumbnailLink,description',
            )
            .execute()
        )

        created_size = _int_or_none(created.get('size')) if isinstance(created, dict) else None
        now = timezone.now()
        with transaction.atomic():
            shot = Screenshot.objects.create(
                connection=connection,
                uploaded_by=user,
                google_file_id=created['id'],
                filename=created.get('name', filename),
                mime_type=created.get('mimeType', mime_type),
                file_size=created_size if created_size is not None else size,
                width=width,
                height=height,
                thumbnail_url=created.get('thumbnailLink', '') or '',
                drive_created_at=_parse_drive_time(created.get('createdTime')),
                description=description,
                tags=tags,
                last_synced_at=now,
            )
            record.screenshot = shot
            record.google_file_id = shot.google_file_id
            record.status = 'completed'
            record.completed_at = now
            record.save()
    except HttpError as exc:
        mapped = map_http_error(exc)
        _fail_upload_record(record, mapped.code, mapped.message)
        raise mapped from exc
    except GoogleReauthRequired as exc:
        _fail_upload_record(record, 'GOOGLE_REAUTH_REQUIRED', exc.message)
        raise
    except GoogleAPIError as exc:
        _fail_upload_record(record, exc.code, exc.message)
        raise
    except Exception as exc:
        # Transport errors, malformed Drive responses, and unexpected stream
        # failures are still user-facing upload failures. Do not leave the
        # audit row stuck in ``uploading`` or expose a Django 500 page.
        logger.exception('Google Drive upload failed unexpectedly.')
        mapped = GoogleAPIError(
            code='GOOGLE_UPLOAD_FAILED',
            http_status=502,
            message='Google Drive could not complete the upload. Please try again.',
        )
        _fail_upload_record(record, mapped.code, mapped.message)
        raise mapped from exc

    # Refreshing the quota snapshot after a successful upload is useful but
    # must never turn a landed file into a reported failure, so it is
    # strictly best-effort.
    try:
        get_storage_quota(connection)
    except Exception:
        pass

    return shot


def delete_drive_file(screenshot, *, folder_name='') -> None:
    """Delete a screenshot's file from Drive.

    A file Drive already reports as gone (404) is treated as deleted — the
    goal state holds either way. The local row is left alone so callers can
    drop it in the same transaction as their own bookkeeping. When
    ``folder_name`` is supplied, its now-empty ``ScreenshotLibrary``
    subfolder is removed afterwards (best-effort).
    """
    service = get_drive_service(screenshot.connection)
    try:
        service.files().delete(fileId=screenshot.google_file_id).execute()
    except HttpError as exc:
        if _http_error_status(exc) != 404:
            raise map_http_error(exc) from exc
    delete_cached_drive_file(screenshot.google_file_id)
    if folder_name:
        cleanup_empty_series_folder(
            screenshot.connection, folder_name, service=service
        )


def delete_screenshot(screenshot, *, folder_name='') -> None:
    """Delete a screenshot's Drive file, then its local Screenshot row."""
    delete_drive_file(screenshot, folder_name=folder_name)
    screenshot.delete()


def download_screenshot(screenshot):
    """Yield the screenshot's bytes from Drive in 1 MiB chunks.

    Implemented as a generator over a ``BytesIO`` sink: each ``next_chunk``
    appends to the sink and the newly arrived slice is yielded, keeping
    memory bounded by the chunk size rather than the whole file. ``HttpError``
    propagates to the caller (the view/handler maps it).
    """
    service = get_drive_service(screenshot.connection)
    request = service.files().get_media(fileId=screenshot.google_file_id)
    sink = io.BytesIO()
    downloader = MediaIoBaseDownload(sink, request, chunksize=1024 * 1024)
    offset = 0
    while True:
        try:
            _status, done = downloader.next_chunk()
        except (RefreshError, GoogleAuthError) as exc:
            _mark_reauth_required(screenshot.connection)
            raise GoogleReauthRequired() from exc
        buffered = sink.getvalue()
        data = buffered[offset:]
        offset = len(buffered)
        if data:
            yield data
        if done:
            break


def sync_connection(connection, sync_type='full') -> DriveSyncRecord:
    """Reconcile the connection's folder contents with ``Screenshot`` rows.

    Every listed file is upserted (new files are attributed to the
    connection's user; existing files keep their original uploader). On a
    full sync, rows no longer present in Drive are marked ``missing``;
    incremental syncs never retire rows they did not see.
    """
    record = DriveSyncRecord.objects.create(
        connection=connection, sync_type=sync_type, status='running'
    )
    seen: set[str] = set()
    files_processed = 0
    files_updated = 0

    try:
        service = get_drive_service(connection)
        folder_id = ensure_screenshot_library_folder(connection, service=service)
        now = timezone.now()
        # Walk the whole library tree: screenshots live in per-series
        # subfolders (ScreenshotLibrary/<series>/...), so listing only the
        # library root would miss every real file and a full sync would
        # wrongly mark them all missing (breaking preview/original URLs).
        pending_folders = [folder_id]
        visited_folders: set[str] = set()
        while pending_folders:
            current_folder = pending_folders.pop()
            if current_folder in visited_folders:
                continue
            visited_folders.add(current_folder)
            page_token = None
            while True:
                kwargs = {
                    'q': f"'{current_folder}' in parents and trashed = false",
                    'fields': (
                        'nextPageToken,files(id,name,mimeType,size,createdTime,'
                        'thumbnailLink,modifiedTime,description)'
                    ),
                    'pageSize': 100,
                }
                if page_token:
                    kwargs['pageToken'] = page_token
                response = service.files().list(**kwargs).execute()
                if not isinstance(response, dict):
                    response = {}
                files = response.get('files', []) or []

                for drive_file in files:
                    if not isinstance(drive_file, dict):
                        continue
                    if drive_file.get('mimeType') == _FOLDER_MIME_TYPE:
                        subfolder_id = drive_file.get('id')
                        if subfolder_id:
                            pending_folders.append(subfolder_id)
                        continue
                    google_file_id = drive_file.get('id')
                    if not google_file_id:
                        continue
                    seen.add(google_file_id)
                    files_processed += 1

                    defaults = {
                        'filename': drive_file.get('name', ''),
                        'mime_type': drive_file.get('mimeType', ''),
                        'file_size': _int_or_none(drive_file.get('size')),
                        'thumbnail_url': drive_file.get('thumbnailLink', '') or '',
                        'drive_created_at': _parse_drive_time(drive_file.get('createdTime')),
                        'description': drive_file.get('description', '') or '',
                        'last_synced_at': now,
                        'status': Screenshot.AVAILABLE,
                    }
                    shot = Screenshot.objects.filter(
                        connection=connection, google_file_id=google_file_id
                    ).first()
                    if shot is None:
                        Screenshot.objects.create(
                            connection=connection,
                            uploaded_by=connection.user,
                            google_file_id=google_file_id,
                            tags='',
                            **defaults,
                        )
                    else:
                        for field, value in defaults.items():
                            setattr(shot, field, value)
                        shot.save()
                    # "Updated" counts every row written by the sync (created or
                    # refreshed), mirroring files_processed for this pass.
                    files_updated += 1

                page_token = response.get('nextPageToken')
                record.last_page_token = page_token or ''
                record.files_processed = files_processed
                record.files_updated = files_updated
                record.save()

                if not page_token:
                    break

        if sync_type == 'full':
            Screenshot.objects.filter(connection=connection).exclude(
                google_file_id__in=seen
            ).update(status=Screenshot.MISSING)

        record.status = DriveSyncRecord.COMPLETED
        record.completed_at = timezone.now()
        record.files_processed = files_processed
        record.files_updated = files_updated
        record.save()

        connection.last_synced_at = timezone.now()
        connection.save()
        return record
    except HttpError as exc:
        mapped = map_http_error(exc)
        record.status = DriveSyncRecord.FAILED
        record.completed_at = timezone.now()
        record.files_processed = files_processed
        record.files_updated = files_updated
        record.error_details = mapped.code
        record.save()
        raise mapped from exc
    except GoogleReauthRequired as exc:
        record.status = DriveSyncRecord.FAILED
        record.completed_at = timezone.now()
        record.files_processed = files_processed
        record.files_updated = files_updated
        record.error_details = 'GOOGLE_REAUTH_REQUIRED'
        record.save()
        raise
    except GoogleAPIError as exc:
        record.status = DriveSyncRecord.FAILED
        record.completed_at = timezone.now()
        record.files_processed = files_processed
        record.files_updated = files_updated
        record.error_details = exc.code
        record.save()
        raise


def gallery_screenshots_for(user):
    """Available screenshots from every member of the shared gallery.

    Non-members get an empty queryset (not an error): the gallery is simply
    invisible to them, which also prevents probing other members' files.
    """
    shared = Gallery.get_shared()
    is_member = GalleryMember.objects.filter(gallery=shared, user=user).exists()
    if not is_member:
        return Screenshot.objects.none()
    member_user_ids = GalleryMember.objects.filter(gallery=shared).values('user')
    return (
        Screenshot.objects.filter(
            status='available',
            connection__in=GoogleDriveConnection.objects.filter(user__in=member_user_ids),
        )
        .select_related('connection', 'connection__user', 'uploaded_by')
        .order_by('-drive_created_at', '-created_at')
    )


def get_user_connection(user) -> GoogleDriveConnection | None:
    """Return `user`'s own Drive connection, if any."""
    return GoogleDriveConnection.objects.filter(user=user).first()


def require_user_connection(user) -> GoogleDriveConnection:
    """Return `user`'s connection or raise ``GoogleNotConnected``."""
    connection = get_user_connection(user)
    if connection is None:
        raise GoogleNotConnected()
    return connection
