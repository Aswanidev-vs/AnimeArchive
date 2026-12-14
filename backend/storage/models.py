"""Where the bytes actually are.

Nothing in this app is an identity: `ImageLocation` rows point at providers and
`BackupJob` rows record durability work. Phase 1 uses the local filesystem, but
the shape is already the B2/Drive one.
"""

from django.contrib.auth.models import User
from django.db import models


class StorageAccount(models.Model):
    B2 = 'b2'
    GDRIVE = 'gdrive'
    LOCAL = 'local'
    PROVIDER_CHOICES = [(LOCAL, 'Local disk'), (B2, 'Backblaze B2'), (GDRIVE, 'Google Drive')]

    CONNECTED = 'connected'
    DISCONNECTED = 'disconnected'
    ERROR = 'error'
    STATUS_CHOICES = [
        (CONNECTED, 'Connected'),
        (DISCONNECTED, 'Disconnected'),
        (ERROR, 'Error'),
    ]

    owner = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='storage_accounts'
    )
    provider = models.CharField(max_length=20, choices=PROVIDER_CHOICES, default=LOCAL)
    account_label = models.CharField(max_length=255)
    connection_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=CONNECTED)
    # A pointer into a secret store. Never a credential.
    credentials_reference = models.CharField(max_length=255, blank=True)
    quota_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    connected_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['provider', 'account_label']

    def __str__(self) -> str:
        return f'{self.get_provider_display()} · {self.account_label}'


class ImageLocation(models.Model):
    ORIGINAL = 'original'
    THUMBNAIL = 'thumbnail'
    BACKUP = 'backup'
    IMPORTED = 'imported'
    LOCATION_TYPE_CHOICES = [
        (ORIGINAL, 'Original'),
        (THUMBNAIL, 'Thumbnail'),
        (BACKUP, 'Backup'),
        (IMPORTED, 'Imported'),
    ]

    UNVERIFIED = 'unverified'
    VERIFIED = 'verified'
    FAILED = 'failed'
    VERIFICATION_CHOICES = [
        (UNVERIFIED, 'Unverified'),
        (VERIFIED, 'Verified'),
        (FAILED, 'Failed'),
    ]

    image = models.ForeignKey('archive.Image', on_delete=models.CASCADE, related_name='locations')
    storage_account = models.ForeignKey(
        StorageAccount, on_delete=models.CASCADE, related_name='locations'
    )
    object_key = models.CharField(max_length=512)
    location_type = models.CharField(
        max_length=20, choices=LOCATION_TYPE_CHOICES, default=ORIGINAL
    )
    verification_status = models.CharField(
        max_length=20, choices=VERIFICATION_CHOICES, default=UNVERIFIED
    )
    last_verified_at = models.DateTimeField(null=True, blank=True)
    size_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['image', 'storage_account', 'object_key'],
                name='unique_location_per_account',
            )
        ]

    def __str__(self) -> str:
        return f'{self.object_key} @ {self.storage_account}'


class BackupJob(models.Model):
    """The unit of durability work. Upload success does not imply a backup."""

    QUEUED = 'queued'
    RUNNING = 'running'
    VERIFIED = 'verified'
    FAILED = 'failed'
    STATUS_CHOICES = [
        (QUEUED, 'Queued'),
        (RUNNING, 'Running'),
        (VERIFIED, 'Verified'),
        (FAILED, 'Failed'),
    ]

    image = models.ForeignKey('archive.Image', on_delete=models.CASCADE, related_name='backup_jobs')
    source_location = models.ForeignKey(
        ImageLocation, on_delete=models.CASCADE, related_name='backup_jobs_as_source'
    )
    destination_account = models.ForeignKey(
        StorageAccount, on_delete=models.CASCADE, related_name='backup_jobs'
    )
    checksum_sha256 = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=QUEUED)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['status', 'created_at'])]

    def __str__(self) -> str:
        return f'Backup #{self.pk} · {self.status}'
