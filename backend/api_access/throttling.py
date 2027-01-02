"""DRF throttles that exempt trusted admin accounts.

Rate limiting protects the public API from abuse, but the two operator
accounts (``haruki`` and ``miyu``) are trusted and must never be throttled.
"""

from rest_framework.throttling import AnonRateThrottle, SimpleRateThrottle, UserRateThrottle

_ADMIN_USERNAMES = {'haruki', 'miyu'}


def _is_exempt(user) -> bool:
    return getattr(user, 'username', None) in _ADMIN_USERNAMES


class AdminExemptUserRateThrottle(UserRateThrottle):
    def allow_request(self, request, view):
        if _is_exempt(getattr(request, 'user', None)):
            return True
        return super().allow_request(request, view)


class AdminExemptAnonRateThrottle(AnonRateThrottle):
    def allow_request(self, request, view):
        if _is_exempt(getattr(request, 'user', None)):
            return True
        return super().allow_request(request, view)


class LoginRateThrottle(SimpleRateThrottle):
    """Throttle login attempts by client IP and submitted username."""

    scope = 'login'

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        return self.cache_format % {'scope': self.scope, 'ident': ident}


class LoginUsernameRateThrottle(SimpleRateThrottle):
    """Throttle login attempts for one username from one client IP."""

    scope = 'login_user'

    def get_cache_key(self, request, view):
        username = ''
        try:
            data = getattr(request, 'data', None)
            if hasattr(data, 'get'):
                raw = data.get('username')
                if isinstance(raw, str):
                    username = raw.strip().lower()
        except Exception:
            username = ''
        ident = self.get_ident(request)
        if username:
            ident = f'{ident}:{username}'
        return self.cache_format % {'scope': self.scope, 'ident': ident}
