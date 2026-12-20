"""Persistence for the Google Drive gallery.

A ``GoogleDriveConnection`` is one user's link to one Google account; its
OAuth tokens are stored Fernet-encrypted (see ``gdrive.crypto``) and only
ever decrypted by the service layer. ``Screenshot`` rows mirror files in the
shared Drive folder, ``Gallery``/``GalleryMember`` decide which users may
see each other's files, and the ``UploadRecord`` / ``DriveStorageSnapshot``
/ ``DriveSyncRecord`` rows keep an audit trail of every mutation, quota
reading, and sync so failures are diagnosable without consulting Google.
"""

import uuid
from datetime import timedelta

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

from .crypto import decrypt_token, encrypt_token


class GoogleDriveConnection(models.Model):
    """One user's connection to one Google Drive account.

    The ``user`` unique constraint plus the unique ``google_account_id``
    guarantee a Google account belongs to at most one local user (and vice
    versa), so uploads can never silently land in the wrong account.
    """

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='google_drive_connections'
    )
    google_account_id = models.CharField(max_length=128, unique=True)
    google_email = models.EmailField(blank=True, default='')
    # Stored ciphertext (see crypto.py); never assign plaintext directly.
    access_token = models.TextField(blank=True, default='')
    refresh_token = models.TextField(blank=True, default='')
    token_expiry = models.DateTimeField(null=True, blank=True)
    drive_folder_id = models.CharField(max_length=128, blank=True, default='')
    is_connected = models.BooleanField(default=False)
    reauth_required = models.BooleanField(default=False)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'gdrive'
        constraints = [
            models.UniqueConstraint(
                fields=['user'], name='uniq_drive_connection_per_user'
            )
        ]

    def __str__(self) -> str:
        return self.google_email or self.google_account_id

    def set_access_token(self, value) -> None:
        """Encrypt and store an access token; empties clear the field."""
        self.access_token = encrypt_token(value) or '' if value else ''

    def get_access_token(self) -> str:
        return decrypt_token(self.access_token) or ''

    def set_refresh_token(self, value) -> None:
        """Encrypt and store a refresh token; empties clear the field."""
        self.refresh_token = encrypt_token(value) or '' if value else ''

    def get_refresh_token(self) -> str:
        return decrypt_token(self.refresh_token) or ''

    @property
    def has_refresh_token(self) -> bool:
        return bool(self.get_refresh_token())


class OAuthState(models.Model):
    """One in-flight OAuth authorization, keyed by its anti-CSRF ``state``.

    Rows are single-use and short-lived: ``exchange_code`` deletes the row
    before exchanging the code, and ``purge_expired`` sweeps anything older
    than thirty minutes so abandoned flows cannot be replayed. The window
    is generous because consent (password, 2FA) can take a while; Google
    codes themselves expire sooner, which bounds the real risk.
    """

    state = models.CharField(max_length=128, unique=True, db_index=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='oauth_states')
    code_verifier = models.CharField(max_length=128, blank=True, default='')
    # SHA-256 of the per-flow browser nonce handed to the initiating browser
    # as a signed HttpOnly cookie; the plaintext nonce never touches the DB.
    browser_nonce_hash = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'gdrive'

    def __str__(self) -> str:
        return f'OAuthState(user={self.user_id}, state={self.state[:8]}…)'

    @classmethod
    def purge_expired(cls):
        """Delete states older than thirty minutes; return the number deleted."""
        cutoff = timezone.now() - timedelta(minutes=30)
        deleted, _details = cls.objects.filter(created_at__lt=cutoff).delete()
        return deleted


class Gallery(models.Model):
    """The single shared gallery every connected member can browse."""

    name = models.CharField(max_length=100, default='Shared Library')
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='created_galleries',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'gdrive'
        verbose_name_plural = 'galleries'

    def __str__(self) -> str:
        return self.name

    @classmethod
    def get_shared(cls):
        """Return the one shared gallery, creating it on first use."""
        gallery, _created = cls.objects.get_or_create(
            name='Shared Library', defaults={'created_by': None}
        )
        return gallery


class GalleryMember(models.Model):
    """Membership of the shared gallery; the first member becomes owner."""

    OWNER = 'owner'
    MEMBER = 'member'
    ROLE_CHOICES = [(OWNER, 'Owner'), (MEMBER, 'Member')]

    gallery = models.ForeignKey(
        Gallery, on_delete=models.CASCADE, related_name='memberships'
    )
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='gallery_memberships'
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'gdrive'
        constraints = [
            models.UniqueConstraint(
                fields=['gallery', 'user'], name='uniq_gallery_member'
            )
        ]

    def __str__(self) -> str:
        return f'{self.user} in {self.gallery} ({self.role})'

    @classmethod
    def ensure_member(cls, user):
        """Return ``(member, created)`` for `user` in the shared gallery.

        The very first member overall is promoted to ``owner`` so the gallery
        always has an accountable steward without any manual seeding step.
        """
        gallery = Gallery.get_shared()
        existing = cls.objects.filter(gallery=gallery, user=user).first()
        if existing is not None:
            return existing, False
        is_first = not cls.objects.filter(gallery=gallery).exists()
        member = cls.objects.create(
            gallery=gallery,
            user=user,
            role=cls.OWNER if is_first else cls.MEMBER,
        )
        return member, True


class Screenshot(models.Model):
    """A file mirrored from a member's Drive ``ScreenshotLibrary`` folder."""

    AVAILABLE = 'available'
    MISSING = 'missing'
    DISCONNECTED = 'disconnected'
    STATUS_CHOICES = [
        (AVAILABLE, 'Available'),
        (MISSING, 'Missing'),
        (DISCONNECTED, 'Disconnected'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(
        GoogleDriveConnection, on_delete=models.CASCADE, related_name='screenshots'
    )
    uploaded_by = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='drive_screenshots'
    )
    google_file_id = models.CharField(max_length=128)
    filename = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100)
    file_size = models.BigIntegerField(null=True, blank=True)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    thumbnail_url = models.URLField(max_length=1024, blank=True, default='')
    drive_created_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=AVAILABLE, db_index=True
    )
    description = models.TextField(blank=True, default='')
    tags = models.CharField(max_length=255, blank=True, default='')
    last_synced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'gdrive'
        ordering = ['-drive_created_at', '-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['connection', 'google_file_id'],
                name='uniq_screenshot_per_connection_file',
            )
        ]
        indexes = [
            models.Index(
                fields=['connection', '-drive_created_at'],
                name='gdrive_shot_conn_created_idx',
            ),
            models.Index(fields=['google_file_id'], name='gdrive_shot_file_idx'),
        ]

    def __str__(self) -> str:
        return self.filename or f'Screenshot {self.google_file_id}'


class UploadRecord(models.Model):
    """Audit row for one upload attempt, successful or not.

    The row is written before bytes are sent to Drive and completed/failed
    afterwards, so a crash mid-upload still leaves evidence of the attempt.
    """

    PENDING = 'pending'
    UPLOADING = 'uploading'
    COMPLETED = 'completed'
    FAILED = 'failed'
    CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (PENDING, 'Pending'),
        (UPLOADING, 'Uploading'),
        (COMPLETED, 'Completed'),
        (FAILED, 'Failed'),
        (CANCELLED, 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='drive_upload_records'
    )
    connection = models.ForeignKey(
        GoogleDriveConnection,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='upload_records',
    )
    screenshot = models.ForeignKey(
        Screenshot,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='upload_records',
    )
    original_filename = models.CharField(max_length=255)
    file_size = models.BigIntegerField(null=True, blank=True)
    mime_type = models.CharField(max_length=100, blank=True, default='')
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=PENDING, db_index=True
    )
    google_file_id = models.CharField(max_length=128, blank=True, default='')
    error_code = models.CharField(max_length=80, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'gdrive'

    def __str__(self) -> str:
        return f'UploadRecord({self.original_filename}, {self.status})'


class DriveStorageSnapshot(models.Model):
    """One point-in-time reading of a connection's Drive quota."""

    connection = models.ForeignKey(
        GoogleDriveConnection, on_delete=models.CASCADE, related_name='storage_snapshots'
    )
    limit_bytes = models.BigIntegerField(null=True, blank=True)
    usage_bytes = models.BigIntegerField(default=0)
    usage_in_drive_bytes = models.BigIntegerField(default=0)
    remaining_bytes = models.BigIntegerField(null=True, blank=True)
    is_unlimited = models.BooleanField(default=False)
    captured_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        app_label = 'gdrive'
        ordering = ['-captured_at']

    def __str__(self) -> str:
        return f'DriveStorageSnapshot(connection={self.connection_id}, usage={self.usage_bytes})'


class DriveSyncRecord(models.Model):
    """One full/incremental reconciliation pass over a Drive folder."""

    FULL = 'full'
    INCREMENTAL = 'incremental'
    SYNC_TYPE_CHOICES = [(FULL, 'Full'), (INCREMENTAL, 'Incremental')]

    RUNNING = 'running'
    COMPLETED = 'completed'
    FAILED = 'failed'
    STATUS_CHOICES = [
        (RUNNING, 'Running'),
        (COMPLETED, 'Completed'),
        (FAILED, 'Failed'),
    ]

    connection = models.ForeignKey(
        GoogleDriveConnection, on_delete=models.CASCADE, related_name='sync_records'
    )
    sync_type = models.CharField(
        max_length=20, choices=SYNC_TYPE_CHOICES, default=FULL
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=RUNNING, db_index=True
    )
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    last_page_token = models.TextField(blank=True, default='')
    files_processed = models.PositiveIntegerField(default=0)
    files_updated = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    error_details = models.TextField(blank=True, default='')

    class Meta:
        app_label = 'gdrive'

    def __str__(self) -> str:
        return f'DriveSyncRecord(connection={self.connection_id}, {self.sync_type}, {self.status})'
