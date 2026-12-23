"""Loopback host alignment for local Google OAuth development.

Browsers treat ``localhost`` and ``127.0.0.1`` as different sites, so cookies
set on one (the session and the OAuth browser-nonce cookie) are not sent to the
other. Production uses one public API origin and never hits this; locally the
redirect URI, frontend URL and the page the app is opened on must all use the
same loopback hostname.
"""

from urllib.parse import urlsplit, urlunsplit

LOOPBACK_HOSTNAMES = frozenset({'localhost', '127.0.0.1'})


def loopback_hostname(value: str) -> str:
    """Return the loopback hostname of a URL or Host header, or ``''``."""
    text = (value or '').strip()
    if not text:
        return ''
    parsed = urlsplit(text if '://' in text else f'//{text}')
    hostname = (parsed.hostname or '').lower()
    return hostname if hostname in LOOPBACK_HOSTNAMES else ''


def _with_hostname(url: str, hostname: str) -> str:
    """Return ``url`` with its hostname swapped, keeping scheme/port/path."""
    parsed = urlsplit(url)
    if not parsed.hostname:
        return url
    netloc = f'{hostname}:{parsed.port}' if parsed.port else hostname
    return urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))


def loopback_host_mismatch(request_host: str, redirect_uri: str, frontend_url: str) -> str:
    """Return an actionable message when local loopback hosts disagree, else ``''``.

    Only local requests (loopback ``Host``) are guarded; public API origins are
    unaffected. A mismatch means the OAuth nonce cookie is set on a different
    site than the Google callback (or the callback redirects the browser to a
    different site than the SPA/API pair), so the flow cannot complete.
    """
    expected = loopback_hostname(request_host)
    if not expected:
        return ''
    redirect_uri = redirect_uri or ''
    frontend_url = frontend_url or ''
    redirect_host = loopback_hostname(redirect_uri)
    frontend_host = loopback_hostname(frontend_url)
    if (not redirect_host or redirect_host == expected) and (
        not frontend_host or frontend_host == expected
    ):
        return ''

    problems = []
    fixes = []
    if redirect_host and redirect_host != expected:
        problems.append(
            f'GOOGLE_REDIRECT_URI uses {redirect_host} while the app is opened at {expected}'
        )
        fixes.append(f'GOOGLE_REDIRECT_URI={_with_hostname(redirect_uri, expected)}')
    if frontend_host and frontend_host != expected:
        problems.append(
            f'FRONTEND_URL uses {frontend_host} while the app is opened at {expected}'
        )
        fixes.append(f'FRONTEND_URL={_with_hostname(frontend_url, expected)}')

    return (
        'Google Drive sign-in needs one loopback hostname from start to finish '
        f'(localhost and 127.0.0.1 are different sites to the browser): '
        f"{'; '.join(problems)}. Use {' and '.join(fixes)} "
        '(register the redirect URI in Google Cloud Console) and open the app at '
        f'{expected}, or open the app at the hostname those settings already use.'
    )
