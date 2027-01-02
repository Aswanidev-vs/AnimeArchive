"""Origin/CSRF guard for anonymous unsafe API requests.

Django's CSRF middleware does not cover DRF views, and DRF's session CSRF
check only applies to an already-authenticated user. With the archive API open
by default (API_REQUIRE_AUTH=false), an anonymous cross-site form POST would
otherwise reach mutating endpoints. This middleware rejects such requests
before any view runs, but only when the request looks like a browser request
from an untrusted origin (or carries a ``csrftoken`` cookie without the
matching ``X-CSRFToken`` header), so curl, API tokens and the SPA keep
working. Session-authenticated requests are left to DRF's own CSRF check.
"""

from django.http import JsonResponse

from api_access.origin import CSRF_FAILED_BODY, UNSAFE_METHODS, fails_csrf_protection
from api_access.sessions import remember_session_metadata


def _is_authenticated(request) -> bool:
    user = getattr(request, 'user', None)
    return bool(user is not None and getattr(user, 'is_authenticated', False))


class ApiOriginGuardMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.method in UNSAFE_METHODS
            and (request.path or '').startswith('/api/')
            and not _is_authenticated(request)
            and fails_csrf_protection(request)
        ):
            return JsonResponse(CSRF_FAILED_BODY, status=403)
        return self.get_response(request)


class SessionActivityMiddleware:
    """Keep signed-in sessions stamped with device category and activity time.

    Runs after AuthenticationMiddleware so ``request.user`` is resolved from
    the session. Throttled inside ``remember_session_metadata`` so it does not
    write the session row on every request.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if _is_authenticated(request) and hasattr(request, 'session'):
            remember_session_metadata(request)
        return self.get_response(request)


class HideServerHeaderMiddleware:
    """Remove the framework/server identity header from API responses.

    The ASGI server's default ``Server`` header aids reconnaissance; strip it
    from every response so the stack is not advertised.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            del response['Server']
        except KeyError:
            pass
        try:
            del response['server']
        except KeyError:
            pass
        return response
