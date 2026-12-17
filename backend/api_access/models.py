"""Personal API tokens for the REST API and hosted MCP endpoint.

Only a SHA-256 hash of each token is persisted. The raw token is generated
once, returned once by the issuing call, and never stored or logged.
"""

import hashlib
import secrets

from django.conf import settings
from django.db import models

TOKEN_MARKER = 'aa_'
TOKEN_ENTROPY_BYTES = 32
TOKEN_PREFIX_LENGTH = 12
TOKEN_HASH_LENGTH = 64


def hash_token(raw: str) -> str:
    """Return the hex SHA-256 digest persisted in ``token_hash``."""
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


class ApiToken(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='api_tokens',
    )
    name = models.CharField(max_length=100)
    prefix = models.CharField(max_length=16, db_index=True)
    token_hash = models.CharField(max_length=TOKEN_HASH_LENGTH, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self) -> str:
        return f'{self.name} ({self.prefix})'

    @classmethod
    def issue(cls, user, name: str):
        """Create a token for ``user`` and return ``(token, raw_token)``."""
        clean_name = (name or '').strip()
        if not clean_name:
            raise ValueError('A token name is required.')
        if len(clean_name) > 100:
            raise ValueError('A token name must be at most 100 characters.')

        raw = f'{TOKEN_MARKER}{secrets.token_urlsafe(TOKEN_ENTROPY_BYTES)}'
        token = cls.objects.create(
            user=user,
            name=clean_name,
            prefix=raw[:TOKEN_PREFIX_LENGTH],
            token_hash=hash_token(raw),
        )
        return token, raw

    @classmethod
    def find_active(cls, raw: str):
        """Return the active token matching ``raw`` or ``None``.

        Rejects malformed values before touching the database, and treats
        revoked tokens and inactive owners as unknown.
        """
        if not isinstance(raw, str):
            return None
        candidate = raw.strip()
        if not candidate or not candidate.startswith(TOKEN_MARKER):
            return None
        token = (
            cls.objects.select_related('user')
            .filter(token_hash=hash_token(candidate), revoked_at__isnull=True)
            .first()
        )
        if token is None or not token.user.is_active:
            return None
        return token
