"""Symmetric encryption for stored Google OAuth tokens.

Access and refresh tokens are long-lived credentials for a user's Drive
account, so they must never sit in the database as plaintext. Tokens are
encrypted with Fernet (AES-128-CBC + HMAC) before storage and decrypted only
in memory at the moment a Google API call is made.

``GOOGLE_TOKEN_ENCRYPTION_KEY`` may hold several comma-separated Fernet keys
to support rotation: encryption always uses the first key, while decryption
tries every key, so tokens minted under an old key keep working until they
are rewritten during a refresh.
"""

import os

from cryptography.fernet import Fernet, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _configured_keys() -> list[str]:
    """Return the configured Fernet keys, from settings or the environment.

    Settings win so tests (``override_settings``) and deployments that inject
    settings directly behave predictably; the environment variable is the
    fallback for processes that only export secrets that way.
    """
    raw = getattr(settings, 'GOOGLE_TOKEN_ENCRYPTION_KEY', '') or ''
    if not raw:
        raw = os.environ.get('GOOGLE_TOKEN_ENCRYPTION_KEY', '') or ''

    if isinstance(raw, (list, tuple)):
        parts: list[str] = []
        for item in raw:
            parts.extend(str(item).split(','))
    elif isinstance(raw, bytes):
        parts = raw.decode('utf-8', errors='ignore').split(',')
    else:
        parts = str(raw).split(',')

    return [part.strip() for part in parts if part and part.strip()]


def get_fernet() -> MultiFernet:
    """Build the token cipher from the configured key(s).

    Built fresh on every call (rather than cached at import time) so key
    rotation via settings takes effect without a restart and so tests can
    override the setting. Raises ``ImproperlyConfigured`` with an actionable
    message when no usable key is configured, because silently storing
    plaintext tokens would be far worse than failing loudly at startup/use.
    """
    keys = _configured_keys()
    if not keys:
        raise ImproperlyConfigured(
            'GOOGLE_TOKEN_ENCRYPTION_KEY is not configured. Set it to a '
            'comma-separated list of Fernet keys (generate one with '
            'cryptography.fernet.Fernet.generate_key()) so Google Drive '
            'tokens can be encrypted at rest.'
        )

    fernets = []
    for key in keys:
        try:
            fernets.append(Fernet(key.encode('utf-8') if isinstance(key, str) else key))
        except (TypeError, ValueError) as exc:
            raise ImproperlyConfigured(
                'GOOGLE_TOKEN_ENCRYPTION_KEY contains an invalid Fernet key. '
                'Each key must be a url-safe base64-encoded 32-byte key, e.g. '
                'the output of Fernet.generate_key().'
            ) from exc
    return MultiFernet(fernets)


def encrypt_token(plain: str | None) -> str | None:
    """Encrypt a token for storage. Empty values pass through as ``None``."""
    if not plain:
        return None
    return get_fernet().encrypt(str(plain).encode('utf-8')).decode('utf-8')


def decrypt_token(encrypted: str | None) -> str | None:
    """Decrypt a stored token. Empty values pass through as ``None``."""
    if not encrypted:
        return None
    if isinstance(encrypted, bytes):
        encrypted = encrypted.decode('utf-8', errors='ignore')
    return get_fernet().decrypt(str(encrypted).encode('utf-8')).decode('utf-8')
