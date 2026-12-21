"""Startup configuration guards.

The archive signs sessions, CSRF tokens and capability URLs (Drive previews
and local media) with ``SECRET_KEY``. A source-known key would let anyone
forge those signatures, so settings refuse to start with a public default.
"""

from django.core.exceptions import ImproperlyConfigured

# Values that shipped in earlier docker-compose.yml / .env.example / settings
# fallbacks; they are public knowledge and must never sign anything.
PLACEHOLDER_SECRET_KEYS = {
    'change-me',
    'change-me-in-production',
    'changeme',
    'secret',
    'django-insecure-(n+wg#-k_jak%ku#5mwkj#zrt^yg)_gw7b)q9^*j18mduv*_hp',
}
PLACEHOLDER_PREFIXES = ('django-insecure-', 'change-me')

SECRET_KEY_HELP = (
    'Generate a unique key with: python -c "from django.core.management.utils '
    'import get_random_secret_key; print(get_random_secret_key())" '
    'and set DJANGO_SECRET_KEY in the environment or .env file.'
)


def require_secret_key(value: str | None) -> str:
    """Return `value` when it is a usable secret, else refuse to start."""
    key = (value or '').strip()
    if not key:
        raise ImproperlyConfigured(f'DJANGO_SECRET_KEY is required. {SECRET_KEY_HELP}')
    lowered = key.lower()
    if lowered in PLACEHOLDER_SECRET_KEYS or lowered.startswith(PLACEHOLDER_PREFIXES):
        raise ImproperlyConfigured(
            'DJANGO_SECRET_KEY is set to a public placeholder/default value. '
            f'{SECRET_KEY_HELP}'
        )
    return key
