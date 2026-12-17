"""DRF authentication for personal API tokens.

Accepts ``Authorization: Bearer <token>`` or ``X-API-Key: <token>``. A request
with neither header returns ``None`` so the next configured authenticator
(session auth) can handle it. A present but malformed, unknown or revoked
credential always fails with 401.
"""

from datetime import timedelta

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from api_access.models import ApiToken

INVALID_TOKEN_MESSAGE = 'Invalid or revoked API token.'
LAST_USED_THROTTLE = timedelta(seconds=60)


class ApiTokenAuthentication(BaseAuthentication):
    keyword = 'Bearer'

    def authenticate(self, request):
        raw = self._extract_token(request)
        if raw is None:
            return None

        token = ApiToken.find_active(raw)
        if token is None:
            raise AuthenticationFailed(INVALID_TOKEN_MESSAGE)

        self._touch(token)
        return (token.user, token)

    def authenticate_header(self, request):
        # Advertise Bearer only when the request actually carried a token
        # credential. Anonymous session-only endpoints keep DRF's session
        # behaviour (403); invalid/revoked bearer tokens get 401.
        if request is not None and (
            request.META.get('HTTP_AUTHORIZATION')
            or request.META.get('HTTP_X_API_KEY')
        ):
            return self.keyword
        return None

    def _extract_token(self, request):
        header = get_authorization_header(request)
        if header:
            parts = header.split()
            if len(parts) != 2 or parts[0].lower() != b'bearer':
                raise AuthenticationFailed(INVALID_TOKEN_MESSAGE)
            try:
                raw = parts[1].decode('ascii')
            except UnicodeDecodeError:
                raise AuthenticationFailed(INVALID_TOKEN_MESSAGE)
            if not raw:
                raise AuthenticationFailed(INVALID_TOKEN_MESSAGE)
            return raw

        if 'HTTP_X_API_KEY' in request.META:
            raw = request.META.get('HTTP_X_API_KEY') or ''
            raw = raw.strip()
            if not raw:
                raise AuthenticationFailed(INVALID_TOKEN_MESSAGE)
            return raw
        return None

    def _touch(self, token):
        now = timezone.now()
        if token.last_used_at is not None and now - token.last_used_at < LAST_USED_THROTTLE:
            return
        ApiToken.objects.filter(pk=token.pk).update(last_used_at=now)
        token.last_used_at = now


class ApiTokenChallengeAuthentication(ApiTokenAuthentication):
    """Token auth that always answers anonymous requests with 401 + Bearer.

    Used by token-managed and MCP endpoints, which are API-only and should not
    fall back to the session endpoints' 403 response.
    """

    def authenticate_header(self, request):
        return self.keyword
