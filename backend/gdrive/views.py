"""DRF endpoints for connecting Google Drive and browsing the shared gallery.

Errors are raised, not hand-built: every view lets `gdrive.exceptions`
exceptions (and raw Google `HttpError`s, mapped via `map_http_error`) bubble
up to the project's exception handler, which renders them as
``{'code', 'message'}`` JSON. That keeps each failure mode in exactly one
place.

Every endpoint requires authentication explicitly, regardless of the global
default permission class, because Drive operations act on a real Google
account. Gallery reads additionally require shared-gallery membership, and
uploads always use the requesting user's *own* connection — never another
member's — so a screenshot can never be written into someone else's Drive
account by mistake.
"""

import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core import signing
from django.http import FileResponse, HttpResponseRedirect, StreamingHttpResponse
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api_access.origin import (
    CSRF_FAILED_BODY,
    fails_csrf_protection,
    normalized_origin as _normalized_origin,
    origin_is_trusted as _origin_is_trusted,
    trusted_origins as _trusted_login_origins,
)
from api_access.throttling import LoginRateThrottle, LoginUsernameRateThrottle
from api_access.sessions import (
    SESSION_IS_CURRENT,
    SESSION_REVOKED,
    list_active_sessions,
    prune_expired_sessions,
    remember_session_metadata,
    revoke_other_sessions,
    revoke_session,
)
from gdrive import services
from gdrive.exceptions import (
    FileTooLarge,
    GalleryFileNotFound,
    GoogleAPIError,
    GoogleNotConnected,
    GoogleReauthRequired,
    InvalidFile,
    InvalidOAuthState,
    PermissionDenied,
    UnsupportedFileType,
    map_http_error,
)
from gdrive.hosts import loopback_host_mismatch
from gdrive.models import Screenshot
from gdrive.serializers import (
    GoogleStatusSerializer,
    ScreenshotSerializer,
    StorageQuotaSerializer,
)

from gdrive.permissions import IsGalleryMember, require_gallery_member
from googleapiclient.errors import HttpError


ALLOWED_IMAGE_MIME_TYPES = {'image/png', 'image/jpeg', 'image/webp', 'image/gif'}

OAUTH_BROWSER_NONCE_COOKIE = 'aa_google_oauth_nonce'
_OAUTH_BROWSER_NONCE_SALT = 'gdrive.oauth-browser'
_OAUTH_BROWSER_NONCE_MAX_AGE = 1800


def _browser_nonce_from_request(request):
    """Unsign the browser-nonce cookie; missing/tampered/expired yields None."""
    raw = request.COOKIES.get(OAUTH_BROWSER_NONCE_COOKIE) or ''
    if not raw:
        return None
    try:
        value = signing.loads(
            raw, salt=_OAUTH_BROWSER_NONCE_SALT, max_age=_OAUTH_BROWSER_NONCE_MAX_AGE
        )
    except signing.BadSignature:
        return None
    return value if isinstance(value, str) and value else None


def _get_gallery_screenshot(user, file_id):
    """Return the gallery screenshot for `file_id`, or raise the 404 error.

    Scoping goes through `services.gallery_screenshots_for`, so a file that
    exists but is outside the shared gallery looks exactly like a missing
    file rather than leaking its existence.
    """
    shot = services.gallery_screenshots_for(user).filter(google_file_id=file_id).first()
    if shot is None:
        raise GalleryFileNotFound()
    return shot


def _content_disposition(download: bool, filename: str) -> str:
    disposition = 'attachment' if download else 'inline'
    # The filename goes inside a quoted header value, so strip characters
    # that would break out of the quotes (or the header itself).
    safe_filename = (
        (filename or '')
        .replace('"', '_')
        .replace('\r', '_')
        .replace('\n', '_')
    )
    return f'{disposition}; filename="{safe_filename}"'


# Bounded pool so a burst of stalled previews cannot spawn unbounded
# worker threads; each stalled download keeps its thread until the underlying
# socket gives up, but the pool caps how many can accumulate.
_PREVIEW_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix='drive-preview')


def _screenshot_stream_response(request, file_id, *, download: bool, shot=None, max_age=None):
    """Stream a gallery screenshot's bytes inline (preview) or as a file."""
    if shot is None:
        shot = _get_gallery_screenshot(request.user, file_id)

    content_type = shot.mime_type or 'application/octet-stream'
    disposition = _content_disposition(download, shot.filename)
    cached_path = services.get_cached_drive_path(shot.google_file_id)
    if cached_path is not None:
        try:
            handle = open(cached_path, 'rb')
        except OSError:
            handle = None
        if handle is not None:
            response = FileResponse(handle, content_type=content_type)
            response['Content-Disposition'] = disposition
            try:
                response['Content-Length'] = str(cached_path.stat().st_size)
            except OSError:
                pass
            if max_age is not None:
                response['Cache-Control'] = f'public, max-age={max(0, int(max_age))}'
            else:
                response['Cache-Control'] = 'private, no-store'
            return response

    # The bytes live in the source member's Drive account; if that member has
    # since disconnected, there is nothing to stream. That is a different
    # failure from the requesting user not being connected, hence the
    # dedicated error rather than a downstream Google API failure.
    connection = getattr(shot, 'connection', None)
    if connection is None or not connection.is_connected:
        raise GoogleNotConnected()

    try:
        chunks = services.download_screenshot(shot)
        # Fetch the first chunk before sending headers: a revoked token or
        # Drive failure then maps to a typed 401/error response instead of an
        # exception crashing an already-started stream (the 500 HTML page).
        # Bounded so a stalled download errors (504) and the viewer can fall
        # back to its thumbnail instead of hanging indefinitely.
        timeout = float(
            getattr(settings, 'DRIVE_PREVIEW_FIRST_CHUNK_TIMEOUT_SECONDS', 10) or 0
        )
        if timeout > 0:
            future = _PREVIEW_EXECUTOR.submit(next, chunks, None)
            try:
                first_chunk = future.result(timeout=timeout)
            except FuturesTimeoutError:
                raise GoogleAPIError(
                    code='GOOGLE_PREVIEW_TIMEOUT',
                    http_status=504,
                    message='Google Drive took too long to respond.',
                )
            except GoogleReauthRequired:
                services._mark_reauth_required(connection)
                raise
        else:
            try:
                first_chunk = next(chunks, None)
            except GoogleReauthRequired:
                services._mark_reauth_required(connection)
                raise
    except HttpError as exc:
        raise map_http_error(exc)

    def _ordered_chunks():
        if first_chunk is not None:
            yield first_chunk
        try:
            yield from chunks
        except (HttpError, GoogleAPIError, GoogleReauthRequired):
            return

    stream = services.stream_cached_drive_bytes(
        shot.google_file_id, _ordered_chunks()
    )
    response = StreamingHttpResponse(stream, content_type=content_type)
    response['Content-Disposition'] = disposition
    if shot.file_size:
        response['Content-Length'] = str(shot.file_size)
    if max_age is not None:
        response['Cache-Control'] = f'public, max-age={max(0, int(max_age))}'
    else:
        response['Cache-Control'] = 'private, no-store'
    return response


@method_decorator(ensure_csrf_cookie, name='dispatch')
class AppSessionView(APIView):
    """Who is signed in — and the CSRF token the SPA needs for its POSTs.

    The token travels in the body as well as the cookie: when the SPA and
    API live on different subdomains (Wasmer), JavaScript cannot read the
    API-host cookie, so `http.ts` caches this value and echoes it as the
    `X-CSRFToken` header instead.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        user = request.user
        if user is not None and user.is_authenticated:
            return Response({
                'id': user.id,
                'username': user.username,
                'isStaff': bool(user.is_staff),
                'csrfToken': get_token(request),
            })
        return Response(
            {
                'code': 'NOT_AUTHENTICATED',
                'message': 'Not signed in.',
                'csrfToken': get_token(request),
            },
            status=status.HTTP_401_UNAUTHORIZED,
        )


def _login_csrf_rejection(request):
    """Return a 403 response if this login POST fails CSRF checks, else None.

    DRF views are exempt from Django's CSRF middleware by design, and
    session CSRF enforcement only runs for an already-authenticated user —
    exactly the gap a cross-site login form exploited. The shared origin /
    double-submit checks in `api_access.origin` run before any credential
    check or ``login()``.
    """
    if fails_csrf_protection(request):
        return Response(CSRF_FAILED_BODY, status=status.HTTP_403_FORBIDDEN)
    return None


@method_decorator(ensure_csrf_cookie, name='dispatch')
class AppLoginView(APIView):
    """Password sign-in for the two app members (Django session cookie).

    ``ensure_csrf_cookie`` still mints the token the SPA echoes back, but
    the view is no longer CSRF-exempt: ``_login_csrf_rejection`` enforces
    the origin/referer and double-submit checks before credentials are
    looked at, and the JSON-only parser turns a classic cross-site form
    POST away with 415. ``login()`` cycles the session key for an
    anonymous session (and flushes for a different user), so a pre-login
    session id can never be fixated into an authenticated one.
    """

    permission_classes = [AllowAny]
    parser_classes = [JSONParser]
    throttle_classes = [LoginRateThrottle, LoginUsernameRateThrottle]

    def post(self, request):
        rejection = _login_csrf_rejection(request)
        if rejection is not None:
            return rejection
        data = request.data if hasattr(request.data, 'get') else {}
        username_value = data.get('username')
        username = username_value.strip() if isinstance(username_value, str) else ''
        password_value = data.get('password')
        password = password_value if isinstance(password_value, str) else ''
        user = authenticate(request, username=username, password=password)
        if user is None:
            return Response(
                {'code': 'INVALID_CREDENTIALS', 'message': 'Invalid username or password.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        login(request, user)
        remember_session_metadata(request, force=True)
        # Each sign-in adds a session row; drop the ones that already expired
        # so a browser that lost its cookie cannot grow the table forever.
        prune_expired_sessions()
        # login() rotates the CSRF token; hand the SPA the fresh value in
        # the body for the same cross-subdomain reason as AppSessionView.
        return Response({
            'id': user.id,
            'username': user.username,
            'isStaff': bool(user.is_staff),
            'csrfToken': get_token(request),
        })


class AppSessionsView(APIView):
    """`GET/DELETE auth/app-sessions/`.

    GET lists the signed-in user's usable sessions for Settings: device
    category (phone/mobile or desktop), a current-session marker and activity
    timestamps. Rows that can no longer authenticate and expired rows are
    pruned on the way. DELETE signs out every other session of the member and
    answers with the remaining list. Session keys, payloads and raw User-Agent
    strings never leave the server.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(list_active_sessions(request))

    def delete(self, request):
        revoked = revoke_other_sessions(request)
        return Response({'revoked': revoked, 'sessions': list_active_sessions(request)})


class AppSessionRevokeView(APIView):
    """`DELETE auth/app-sessions/<id>/` — sign out one other session.

    The id is the opaque hash from the session list, never the real session
    key. The caller's own session is rejected (sign out ends it) and unknown
    ids, including another member's, answer 404.
    """

    permission_classes = [IsAuthenticated]

    def delete(self, request, session_id):
        outcome = revoke_session(request, session_id)
        if outcome == SESSION_IS_CURRENT:
            return Response(
                {
                    'code': 'CURRENT_SESSION',
                    'message': 'That is this session — use Sign out to end it.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if outcome != SESSION_REVOKED:
            return Response(
                {
                    'code': 'SESSION_NOT_FOUND',
                    'message': 'That session is no longer active.',
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({'revoked': 1, 'sessions': list_active_sessions(request)})


class AppLogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response({'ok': True})


# `PasswordChangeForm` speaks Django field names; the SPA speaks camelCase.
PASSWORD_CHANGE_FIELD_KEYS = {
    'old_password': 'currentPassword',
    'new_password1': 'newPassword',
    'new_password2': 'confirmPassword',
    '__all__': 'nonFieldErrors',
}


def _password_change_field(data, key):
    """Read one password field as text; non-string values count as empty.

    Coercing a list with ``str()`` would let it satisfy both the confirmation
    match and the validators while storing its repr as the password.
    """
    value = data.get(key)
    return value if isinstance(value, str) else ''


def _password_change_errors(form):
    """Flatten `form.errors` into camelCase keys plus a headline message.

    Django attaches both the mismatch and the password-validator failures to
    ``new_password2``, so front-end callers read those under ``confirmPassword``.
    """
    errors = {}
    headline = ''
    for field_name, messages in form.errors.items():
        texts = [str(message) for message in messages]
        errors[PASSWORD_CHANGE_FIELD_KEYS.get(field_name, field_name)] = texts
        if not headline:
            headline = next((text for text in texts if text), '')
    return errors, headline or 'Could not change the password.'


class AppChangePasswordView(APIView):
    """`POST auth/app-change-password/` — change the signed-in member's password.

    Validation runs through Django's own `PasswordChangeForm`, so the current
    password, the confirmation, and `AUTH_PASSWORD_VALIDATORS` behave exactly
    as they do in the admin. The session hash is refreshed afterwards so the
    caller stays signed in with their new credentials.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = request.data if hasattr(request.data, 'get') else {}
        form = PasswordChangeForm(
            user=request.user,
            data={
                'old_password': _password_change_field(data, 'currentPassword'),
                'new_password1': _password_change_field(data, 'newPassword'),
                'new_password2': _password_change_field(data, 'confirmPassword'),
            },
        )
        if not form.is_valid():
            errors, headline = _password_change_errors(form)
            return Response(
                {
                    'code': 'PASSWORD_CHANGE_FAILED',
                    'message': headline,
                    'errors': errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = form.save()
        update_session_auth_hash(request, user)
        # Other browsers still hold sessions signed with the old password; the
        # new auth hash already makes them unusable, so delete the rows rather
        # than leave them listed until expiry.
        revoke_other_sessions(request)
        return Response({'ok': True})


class GoogleLoginView(APIView):
    """`GET auth/google/login/` — start the OAuth consent flow."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        mismatch = loopback_host_mismatch(
            request.get_host(),
            getattr(settings, 'GOOGLE_REDIRECT_URI', '') or '',
            getattr(settings, 'FRONTEND_URL', '') or '',
        )
        if mismatch:
            raise GoogleAPIError(
                code='GOOGLE_LOOPBACK_HOST_MISMATCH',
                http_status=400,
                message=mismatch,
            )
        try:
            url, _state, browser_nonce = services.authorization_url_for_user(request.user)
        except HttpError as exc:
            raise map_http_error(exc)
        response = Response({'authorization_url': url})
        # Bind the flow to this browser: only its hash is stored server-side,
        # and the callback must present this signed cookie to complete.
        # The SPA calls this endpoint cross-site (web/API subdomains on
        # Wasmer), so the nonce cookie must follow the same cross-site policy
        # as session/CSRF cookies; a hardcoded Lax cookie is rejected by the
        # browser and the callback then fails the nonce check as invalid state.
        samesite = getattr(settings, 'SESSION_COOKIE_SAMESITE', 'Lax')
        secure = bool(getattr(settings, 'SESSION_COOKIE_SECURE', False)) or request.is_secure()
        response.set_cookie(
            OAUTH_BROWSER_NONCE_COOKIE,
            signing.dumps(browser_nonce, salt=_OAUTH_BROWSER_NONCE_SALT),
            max_age=_OAUTH_BROWSER_NONCE_MAX_AGE,
            path='/api/auth/google/',
            httponly=True,
            samesite=samesite,
            secure=secure,
        )
        return response


class GoogleCallbackView(APIView):
    """`GET auth/google/callback/` — finish the OAuth consent flow.

    Deliberately unauthenticated: Google redirects the browser to the
    registered redirect URI, which may be a different host than the one
    the session cookie was issued for. The single-use state token (minted
    only for signed-in users, thirty-minute expiry) identifies the user,
    and the signed browser-nonce cookie set at login must also be present
    and match that state row — a leaked state alone completes nothing.

    The flow started as a full-page navigation (`window.location.href = url`),
    so a browser arriving here must be sent onward to the app — landing on a
    JSON body would leave the member stranded on the API origin. Clients that
    do not ask for HTML (tests, scripts) still get the connection summary.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        browser = 'text/html' in (request.headers.get('Accept') or '')

        browser_nonce = _browser_nonce_from_request(request)

        # A declined or failed consent comes back as ?error=… with no code.
        # The flow is over either way, so consume its state here — otherwise
        # the cancelled attempt stays replayable by a later callback.
        error = request.query_params.get('error')
        if error:
            services.discard_oauth_state(
                request.query_params.get('state') or '',
                browser_nonce=browser_nonce,
            )
            if error == 'access_denied':
                return self._failed(browser, GoogleAPIError(
                    code='GOOGLE_ACCESS_DENIED',
                    http_status=400,
                    message='Google sign-in was cancelled.',
                ))
            return self._failed(browser, GoogleAPIError(
                code='GOOGLE_OAUTH_ERROR',
                http_status=400,
                message='Google sign-in failed. Please try again.',
            ))

        code = request.query_params.get('code')
        state = request.query_params.get('state')
        if not code or not state:
            return self._failed(browser, InvalidOAuthState())

        try:
            connection = services.exchange_code(
                code, state, browser_nonce=browser_nonce
            )
        except HttpError as exc:
            mapped = map_http_error(exc)
            return self._failed(browser, mapped)
        except GoogleAPIError as exc:
            return self._failed(browser, exc)

        if browser:
            return self._to_frontend('connected')

        # Token material and account emails deliberately stay out of the response.
        return Response({
            'connected': True,
            'google_account_id': connection.google_account_id,
        })

    def _to_frontend(self, outcome, message=''):
        params = {'google': outcome}
        if message:
            params['message'] = message
        url = f'{settings.FRONTEND_URL}/settings?{urlencode(params)}'
        return HttpResponseRedirect(url)

    def _failed(self, browser, error):
        # JSON clients still get the typed {code, message} error; browsers go
        # back to settings with the reason so the flow never dead-ends.
        if not browser:
            raise error
        return self._to_frontend('error', error.message)


class GoogleStatusView(APIView):
    """`GET auth/google/status/` — the requesting user's connection state."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        conn = services.get_user_connection(request.user)

        if conn is None:
            conn_status = 'not_connected'
        elif conn.reauth_required:
            conn_status = 'reauth_required'
        elif conn.is_connected:
            conn_status = 'connected'
        else:
            conn_status = 'disconnected'

        data = {
            'connected': bool(conn and conn.is_connected),
            'google_account_id': conn.google_account_id if conn else None,
            'status': conn_status,
            'reauth_required': bool(conn and conn.reauth_required),
            'has_refresh_token': bool(conn and conn.has_refresh_token),
        }
        return Response(GoogleStatusSerializer(data).data)


class GoogleDisconnectView(APIView):
    """`POST auth/google/disconnect/` — tear down the user's connection."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        conn = services.require_user_connection(request.user)
        try:
            services.disconnect_connection(conn)
        except HttpError as exc:
            raise map_http_error(exc)
        return Response({'connected': False})


class DriveStorageView(APIView):
    """`GET drive/storage/` — quota for the requesting user's connection."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        conn = services.require_user_connection(request.user)
        try:
            quota = services.get_storage_quota(conn)
        except HttpError as exc:
            raise map_http_error(exc)
        return Response(StorageQuotaSerializer(quota).data)


class DriveUploadView(APIView):
    """`POST drive/upload/` — upload one screenshot to the shared folder."""

    permission_classes = [IsAuthenticated, IsGalleryMember]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        file_obj = request.FILES.get('file')
        if file_obj is None or not file_obj.name:
            raise InvalidFile()

        filename = request.data.get('filename') or file_obj.name
        mime_type = (file_obj.content_type or '').lower()
        if mime_type not in ALLOWED_IMAGE_MIME_TYPES:
            raise UnsupportedFileType()

        max_upload_bytes = getattr(settings, 'GOOGLE_DRIVE_MAX_UPLOAD_MB', 50) * 1024 * 1024
        file_size = getattr(file_obj, 'size', None)
        if file_size is not None and file_size > max_upload_bytes:
            raise FileTooLarge()

        # The declared content type is client-supplied, so verify the bytes
        # really are an image before anything is sent to Drive.
        try:
            from PIL import Image

            image = Image.open(file_obj)
            image.verify()
            file_obj.seek(0)
        except Exception:
            raise InvalidFile()

        description = request.data.get('description', '') or ''
        tags = request.data.get('tags', '') or ''

        # Always the requesting user's OWN connection: gallery membership
        # grants read access to the shared folder, but an upload must land
        # in the uploader's account, never fall back to another member's.
        conn = services.require_user_connection(request.user)

        try:
            shot = services.upload_screenshot(
                conn,
                request.user,
                file_obj,
                filename,
                mime_type,
                description=str(description),
                tags=str(tags),
            )
        except HttpError as exc:
            raise map_http_error(exc)

        return Response(
            ScreenshotSerializer(shot).data,
            status=status.HTTP_201_CREATED,
        )


class ScreenshotPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 200


class DriveFileListView(APIView):
    """`GET drive/files/` — the shared gallery's screenshots, paginated."""

    permission_classes = [IsAuthenticated, IsGalleryMember]

    ordering_map = {
        'created_at': 'drive_created_at',
        '-created_at': '-drive_created_at',
        'size': 'file_size',
        '-size': '-file_size',
    }

    def get(self, request):
        qs = services.gallery_screenshots_for(request.user)

        connection_id = request.query_params.get('connection') or request.query_params.get(
            'connection_id'
        )
        # A non-numeric filter value is ignored rather than passed to an
        # integer field, where it would raise a ValueError.
        if connection_id and connection_id.isdigit():
            qs = qs.filter(connection_id=int(connection_id))

        google_account_id = request.query_params.get('google_account_id')
        if google_account_id:
            qs = qs.filter(connection__google_account_id=google_account_id)

        mime_type = request.query_params.get('mime_type')
        if mime_type:
            qs = qs.filter(mime_type=mime_type)

        ordering = request.query_params.get('ordering')
        qs = qs.order_by(self.ordering_map.get(ordering, '-drive_created_at'))

        paginator = ScreenshotPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        data = ScreenshotSerializer(page, many=True).data
        return paginator.get_paginated_response(data)


class DriveFileDetailView(APIView):
    """`GET drive/files/<file_id>/` — one gallery screenshot's metadata."""

    permission_classes = [IsAuthenticated, IsGalleryMember]

    def get(self, request, file_id):
        shot = _get_gallery_screenshot(request.user, file_id)
        return Response(ScreenshotSerializer(shot).data)


class DriveFilePreviewView(APIView):
    """`GET drive/files/<file_id>/preview/` — stream the image inline.

    Two ways in: a signed URL minted by the archive serializer (gallery
    ``<img>`` tags send no cookies cross-origin), or a signed-in gallery
    member's session. A signed request needs both an explicit, unexpired
    ``exp`` and a ``sig`` bound to this file id and expiry; dropping ``exp``
    from a minted URL rejects it.
    """

    permission_classes = [AllowAny]

    def get(self, request, file_id):
        token = request.query_params.get('sig', '')
        expires_param = request.query_params.get('exp')
        if (
            token
            and expires_param is not None
            and services.verify_drive_preview(file_id, token, expires_at=expires_param)
        ):
            try:
                max_age = max(0, int(expires_param) - int(time.time()))
            except (TypeError, ValueError):
                max_age = 0
            shot = (
                Screenshot.objects.filter(google_file_id=file_id, status='available')
                .select_related('connection')
                .first()
            )
            if shot is None:
                raise GalleryFileNotFound()
            return _screenshot_stream_response(
                request, file_id, download=False, shot=shot, max_age=max_age
            )

        user = request.user
        if user is None or not user.is_authenticated:
            raise PermissionDenied()
        require_gallery_member(user)
        return _screenshot_stream_response(request, file_id, download=False)


class DriveFileDownloadView(APIView):
    """`GET drive/files/<file_id>/download/` — stream the image as a file."""

    permission_classes = [IsAuthenticated, IsGalleryMember]

    def get(self, request, file_id):
        return _screenshot_stream_response(request, file_id, download=True)
