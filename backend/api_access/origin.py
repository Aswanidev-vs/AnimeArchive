"""Origin / CSRF checks shared by the login view and the API origin guard.

DRF views are exempt from Django's CSRF middleware, and DRF's session CSRF
check only runs for an already-authenticated user. Browser-originated unsafe
requests are therefore validated explicitly:

- when the request carries ``Origin`` (or ``Referer``), its origin must be one
  of the configured frontends or this host;
- when the browser holds a ``csrftoken`` cookie, the ``X-CSRFToken`` header
  must echo it (double submit — a cross-site form cannot set headers).

Requests with neither signal (curl, API tokens, server-to-server clients) are
not cross-site browser attempts and pass through.
"""

import hmac
from urllib.parse import urlparse

from django.conf import settings
from django.middleware.csrf import CSRF_TOKEN_LENGTH, _unmask_cipher_token

UNSAFE_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}
CSRF_FAILED_BODY = {'code': 'CSRF_FAILED', 'message': 'CSRF verification failed.'}


def normalized_origin(value):
    """Reduce a URL or Origin value to ``scheme://host[:port]``, or None.

    Default ports are dropped so ``http://example.com`` and
    ``http://example.com:80`` — the same origin to a browser — compare
    equal. Anything without an http(s) scheme and host (including the
    literal ``null`` a sandboxed document sends) is not a trusted origin.
    """
    if not value:
        return None
    parsed = urlparse(value.strip())
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    host = parsed.hostname.lower()
    if ':' in host:  # An IPv6 literal needs its brackets back.
        host = f'[{host}]'
    if port is None or (scheme, port) in {('http', 80), ('https', 443)}:
        return f'{scheme}://{host}'
    return f'{scheme}://{host}:{port}'


def trusted_origins(request):
    """Origins allowed to make browser requests: configured frontends + this host."""
    candidates = [
        *settings.CORS_ALLOWED_ORIGINS,
        *settings.CSRF_TRUSTED_ORIGINS,
        settings.FRONTEND_URL,
        # Same-origin requests (SPA and API served together) carry this
        # host/scheme via the validated Host header.
        f'{request.scheme}://{request.get_host()}',
    ]
    trusted = set()
    for candidate in candidates:
        normalized = normalized_origin(candidate)
        if normalized is not None:
            trusted.add(normalized)
    return trusted


def origin_is_trusted(origin, trusted):
    if origin in trusted:
        return True
    parsed = urlparse(origin)
    for candidate in trusted:
        trusted_parsed = urlparse(candidate)
        host_pattern = trusted_parsed.hostname or ''
        # Django's CSRF_TRUSTED_ORIGINS wildcard, e.g. https://*.example.com
        # (subdomains only — the apex does not end with ".example.com").
        if (
            host_pattern.startswith('*.')
            and trusted_parsed.scheme == parsed.scheme
            and trusted_parsed.port == parsed.port
            and (parsed.hostname or '').endswith(host_pattern[1:])
        ):
            return True
    return False


def fails_csrf_protection(request) -> bool:
    """True when `request` looks like an untrusted or forged browser attempt."""
    origin = request.headers.get('Origin')
    referer = request.headers.get('Referer')
    if origin or referer:
        # Browsers set Origin on POSTs; Referer is the fallback signal.
        normalized = normalized_origin(origin or referer)
        if normalized is None or not origin_is_trusted(normalized, trusted_origins(request)):
            return True

    # Double-submit: once a client holds a csrftoken cookie (the SPA gets one
    # from AppSessionView on every visit) it must echo it as a header, which a
    # cross-site form cannot do. Clients without the cookie are not browsers
    # being ridden cross-site, so they keep working.
    cookie_token = request.COOKIES.get('csrftoken')
    if cookie_token is not None:
        supplied_token = request.headers.get('X-CSRFToken') or ''
        cookie_bytes = cookie_token.encode()
        if hmac.compare_digest(cookie_bytes, supplied_token.encode()):
            return False
        # The cookie carries the raw secret, while `get_token()` (and the
        # SPA's session/login body) uses Django's masked 64-char token form.
        # Unmask so both forms validate against the cookie.
        if len(supplied_token) == CSRF_TOKEN_LENGTH:
            try:
                supplied_token = _unmask_cipher_token(supplied_token)
            except (TypeError, ValueError):
                supplied_token = ''
        if not hmac.compare_digest(cookie_bytes, supplied_token.encode()):
            return True
    return False
