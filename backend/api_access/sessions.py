"""Per-session device metadata for the Settings active-sessions card.

Django's database session backend stores only the signed session payload in
``django_session``; it has no user-agent column. To label sessions as
phone/mobile or desktop we stamp a small, privacy-safe category (never the raw
User-Agent string) into each authenticated session, together with when it
started and was last seen. The middleware refreshes those stamps at most once
every few minutes so ordinary API traffic does not cause a session write on
every request.
"""

import hashlib
import re
import time
from datetime import datetime, timezone as dt_timezone

from django.contrib.sessions.models import Session
from django.utils import timezone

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


def list_active_sessions(request):
    """Return the signed-in user's unexpired sessions, current first.

    Never includes raw session keys, session payloads, User-Agent strings or
    other members' sessions.
    """
    user = request.user
    if not _user_is_authenticated(user):
        return []
    current_key = getattr(getattr(request, 'session', None), 'session_key', None)
    user_id = str(user.pk)
    rows = []
    active = Session.objects.filter(expire_date__gt=timezone.now()).order_by(
        '-expire_date', 'session_key'
    )
    for record in active.iterator():
        if record.session_key == current_key:
            # The middleware may have just backfilled this request's session;
            # its values are not persisted until the response is sent, so
            # read the live session object for the current row.
            decoded = {
                '_auth_user_id': user_id,
                DEVICE_SESSION_KEY: request.session.get(DEVICE_SESSION_KEY),
                STARTED_SESSION_KEY: request.session.get(STARTED_SESSION_KEY),
                LAST_SEEN_SESSION_KEY: request.session.get(LAST_SEEN_SESSION_KEY),
            }
        else:
            try:
                decoded = record.get_decoded()
            except Exception:
                continue
        if not isinstance(decoded, dict):
            continue
        if str(decoded.get('_auth_user_id')) != user_id:
            continue
        if record.session_key != current_key and (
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
            'current': record.session_key == current_key,
            'startedAt': _iso_from_epoch(decoded.get(STARTED_SESSION_KEY)),
            'lastSeenAt': _iso_from_epoch(decoded.get(LAST_SEEN_SESSION_KEY)),
        })
    rows.sort(
        key=lambda row: (row['current'], row['lastSeenAt'] or '', row['id']),
        reverse=True,
    )
    return rows
