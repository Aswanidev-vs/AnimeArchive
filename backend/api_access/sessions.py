"""Per-session device metadata for the Settings active-sessions card.

Django's database session backend stores only the signed session payload in
``django_session``; it has no user-agent column. To label sessions as
phone/mobile or desktop we stamp a small, privacy-safe category (never the raw
User-Agent string) into each authenticated session, together with when it
started and was last seen. The middleware refreshes those stamps at most once
every few minutes so ordinary API traffic does not cause a session write on
every request.

The module also owns session hygiene: listing verifies that a row can still
authenticate (``_auth_user_hash`` / backend), expired rows are pruned, and a
member can revoke their other sessions — so cookie-loss sign-ins and password
changes stop accumulating dead rows.
"""

import hashlib
import re
import time
from datetime import datetime, timezone as dt_timezone

from django.conf import settings
from django.contrib.sessions.models import Session
from django.utils import timezone
from django.utils.crypto import constant_time_compare

DEVICE_SESSION_KEY = 'aa_device'
STARTED_SESSION_KEY = 'aa_started_at'
LAST_SEEN_SESSION_KEY = 'aa_last_seen_at'

DEVICE_MOBILE = 'mobile'
DEVICE_DESKTOP = 'desktop'

# Phone/tablet user agents. Desktop browsers never match these tokens.
_MOBILE_UA_RE = re.compile(
    r'mobi|iphone|ipod|ipad|android|windows phone|blackberry|opera mini|iemobile|webos',
    re.IGNORECASE,
)

# ``last_seen_at`` is refreshed at most this often per session to avoid a
# database write on every API request.
LAST_SEEN_REFRESH_SECONDS = 5 * 60


def classify_device(user_agent):
    """Reduce a User-Agent header to 'mobile' or 'desktop'."""
    if user_agent and _MOBILE_UA_RE.search(user_agent):
        return DEVICE_MOBILE
    return DEVICE_DESKTOP


def _now_epoch():
    return int(time.time())


def remember_session_metadata(request, *, force=False):
    """Stamp device category and activity times onto the signed-in session.

    Returns True when the session was modified. Existing sessions created
    before this feature get backfilled on their next authenticated request.
    """
    session = getattr(request, 'session', None)
    user = getattr(request, 'user', None)
    if session is None or not _user_is_authenticated(user):
        return False

    now = _now_epoch()
    category = classify_device(request.META.get('HTTP_USER_AGENT', ''))
    changed = False

    if force or session.get(DEVICE_SESSION_KEY) != category:
        session[DEVICE_SESSION_KEY] = category
        changed = True
    if force or not isinstance(session.get(STARTED_SESSION_KEY), int):
        session[STARTED_SESSION_KEY] = now
        changed = True
    last_seen = session.get(LAST_SEEN_SESSION_KEY)
    if (
        force
        or not isinstance(last_seen, int)
        or now - last_seen >= LAST_SEEN_REFRESH_SECONDS
    ):
        session[LAST_SEEN_SESSION_KEY] = now
        changed = True
    return changed


def _user_is_authenticated(user):
    return bool(user is not None and getattr(user, 'is_authenticated', False))


def _iso_from_epoch(value):
    if not isinstance(value, (int, float)):
        return None
    try:
        moment = datetime.fromtimestamp(value, tz=dt_timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return moment.isoformat().replace('+00:00', 'Z')


def _session_id(session_key):
    """Stable opaque id for rendering; the real session key stays server-side."""
    return hashlib.sha256(session_key.encode()).hexdigest()[:16]


def _session_device(decoded):
    device = decoded.get(DEVICE_SESSION_KEY)
    if device in (DEVICE_MOBILE, DEVICE_DESKTOP):
        return device
    # Legacy sessions without metadata default to desktop until their next
    # authenticated request backfills the real category.
    return DEVICE_DESKTOP


def prune_expired_sessions():
    """Delete session rows whose expiry has passed (Django's clearsessions)."""
    deleted, _breaks = Session.objects.filter(expire_date__lte=timezone.now()).delete()
    return deleted


def _session_auth_valid(decoded, user):
    """Whether Django's auth backend would still accept this session payload.

    ``update_session_auth_hash`` (password change) only refreshes the caller's
    session, so every other session of that user keeps the old hash; those rows
    stay unexpired but can never authenticate again. A missing/unknown backend
    is equally dead.
    """
    backend_path = decoded.get('_auth_user_backend')
    if not isinstance(backend_path, str) or backend_path not in settings.AUTHENTICATION_BACKENDS:
        return False
    stored_hash = decoded.get('_auth_user_hash')
    if not isinstance(stored_hash, str) or not stored_hash:
        return False
    return constant_time_compare(stored_hash, user.get_session_auth_hash())


def _other_user_sessions(user, current_key):
    """Yield ``(record, decoded)`` for the user's unexpired non-current rows.

    Unreadable payloads are deleted as they are met: no auth backend can turn
    them into a user, so they are dead rows taking up space.
    """
    user_id = str(user.pk)
    rows = Session.objects.filter(expire_date__gt=timezone.now()).order_by(
        '-expire_date', 'session_key'
    )
    for record in rows.iterator():
        if current_key and record.session_key == current_key:
            continue
        try:
            decoded = record.get_decoded()
        except Exception:
            record.delete()
            continue
        if not isinstance(decoded, dict):
            record.delete()
            continue
        if str(decoded.get('_auth_user_id')) != user_id:
            continue
        yield record, decoded


def list_active_sessions(request):
    """Return the signed-in user's usable sessions, current first.

    Expired rows are pruned, and any session that can no longer authenticate
    (stale password hash after a password change, unknown backend, unreadable
    payload) is deleted instead of being listed. Never includes raw session
    keys, session payloads, User-Agent strings or other members' sessions.
    """
    user = request.user
    if not _user_is_authenticated(user):
        return []
    prune_expired_sessions()
    current_key = getattr(getattr(request, 'session', None), 'session_key', None)
    rows = []
    if current_key:
        # The middleware may have just backfilled this request's session; its
        # values are not persisted until the response is sent, so read the live
        # session object for the current row.
        rows.append({
            'id': _session_id(current_key),
            'device': _session_device({
                DEVICE_SESSION_KEY: request.session.get(DEVICE_SESSION_KEY),
            }),
            'current': True,
            'startedAt': _iso_from_epoch(request.session.get(STARTED_SESSION_KEY)),
            'lastSeenAt': _iso_from_epoch(request.session.get(LAST_SEEN_SESSION_KEY)),
        })
    for record, decoded in _other_user_sessions(user, current_key):
        if not _session_auth_valid(decoded, user):
            record.delete()
            continue
        if (
            not decoded.get(DEVICE_SESSION_KEY)
            or not isinstance(decoded.get(LAST_SEEN_SESSION_KEY), int)
        ):
            # Pre-tracking session rows (often orphaned by the old cross-site
            # cookie drops, or admin logins never used again) have no device
            # metadata. Hide them instead of guessing "Desktop" until their
            # next authenticated request backfills the real category.
            continue
        rows.append({
            'id': _session_id(record.session_key),
            'device': _session_device(decoded),
            'current': False,
            'startedAt': _iso_from_epoch(decoded.get(STARTED_SESSION_KEY)),
            'lastSeenAt': _iso_from_epoch(decoded.get(LAST_SEEN_SESSION_KEY)),
        })
    rows.sort(
        key=lambda row: (row['current'], row['lastSeenAt'] or '', row['id']),
        reverse=True,
    )
    return rows


def revoke_other_sessions(request):
    """Delete every session of the signed-in user except the current one.

    Covers hidden legacy rows too: they are still valid credentials until
    deleted, so signing out other sessions must end them as well.
    """
    user = request.user
    if not _user_is_authenticated(user):
        return 0
    current_key = getattr(getattr(request, 'session', None), 'session_key', None)
    revoked = 0
    for record, _decoded in _other_user_sessions(user, current_key):
        record.delete()
        revoked += 1
    prune_expired_sessions()
    return revoked


SESSION_REVOKED = 'revoked'
SESSION_IS_CURRENT = 'current'
SESSION_NOT_FOUND = 'missing'


def revoke_session(request, session_id):
    """Delete one non-current session by its opaque list id.

    Returns ``SESSION_REVOKED``, ``SESSION_IS_CURRENT`` (the caller's own row —
    use sign out for that) or ``SESSION_NOT_FOUND`` (unknown, another member's,
    or already gone). The real session key never leaves the server.
    """
    user = request.user
    if not _user_is_authenticated(user):
        return SESSION_NOT_FOUND
    current_key = getattr(getattr(request, 'session', None), 'session_key', None)
    if current_key and _session_id(current_key) == session_id:
        return SESSION_IS_CURRENT
    for record, _decoded in _other_user_sessions(user, current_key):
        if _session_id(record.session_key) == session_id:
            record.delete()
            return SESSION_REVOKED
    return SESSION_NOT_FOUND

