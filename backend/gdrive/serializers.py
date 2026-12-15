"""Serializers for the Google Drive API surface.

Nothing here ever exposes token material: the connection's access and
refresh tokens stay inside `gdrive.models` / `gdrive.services`, and these
serializers only describe connection status, storage quota, and gallery
screenshots.
"""

from rest_framework import serializers

from gdrive.models import Screenshot


class GoogleStatusSerializer(serializers.Serializer):
    """Status of the requesting user's own Google Drive connection."""

    connected = serializers.BooleanField()
    google_account_id = serializers.CharField(allow_null=True)
    google_email = serializers.CharField(allow_blank=True)
    status = serializers.CharField()
    reauth_required = serializers.BooleanField()
    has_refresh_token = serializers.BooleanField()


class StorageQuotaSerializer(serializers.Serializer):
    """Storage quota for one connection, as returned by the Drive API."""

    connection_id = serializers.IntegerField()
    google_account_id = serializers.CharField()
    google_email = serializers.CharField()
    limit = serializers.IntegerField(allow_null=True)
    usage = serializers.IntegerField()
    usageInDrive = serializers.IntegerField()
    remaining_bytes = serializers.IntegerField(allow_null=True)
    is_unlimited = serializers.BooleanField()


class ScreenshotSerializer(serializers.ModelSerializer):
    """A screenshot living in the shared gallery's Google Drive folder.

    Read-only: rows are created by the upload service, never written through
    this serializer. The ``source_*`` / ``uploader_*`` fields are flattened
    onto the screenshot so the front end does not need to dereference the
    connection or the uploading user itself.
    """

    source_connection_id = serializers.SerializerMethodField()
    source_google_account_id = serializers.SerializerMethodField()
    source_google_email = serializers.SerializerMethodField()
    uploader_id = serializers.SerializerMethodField()
    uploader_username = serializers.SerializerMethodField()

    class Meta:
        model = Screenshot
        fields = [
            'id',
            'google_file_id',
            'filename',
            'mime_type',
            'file_size',
            'width',
            'height',
            'thumbnail_url',
            'drive_created_at',
            'created_at',
            'description',
            'tags',
            'status',
            'source_connection_id',
            'source_google_account_id',
            'source_google_email',
            'uploader_id',
            'uploader_username',
        ]
        read_only_fields = [
            'id',
            'google_file_id',
            'filename',
            'mime_type',
            'file_size',
            'width',
            'height',
            'thumbnail_url',
            'drive_created_at',
            'created_at',
            'description',
            'tags',
            'status',
        ]

    def get_source_connection_id(self, obj):
        connection_id = getattr(obj, 'connection_id', None)
        if connection_id is not None:
            return connection_id
        connection = getattr(obj, 'connection', None)
        return connection.pk if connection is not None else None

    def get_source_google_account_id(self, obj):
        connection = getattr(obj, 'connection', None)
        return connection.google_account_id if connection is not None else None

    def get_source_google_email(self, obj):
        connection = getattr(obj, 'connection', None)
        return connection.google_email if connection is not None else None

    def get_uploader_id(self, obj):
        uploader_id = getattr(obj, 'uploaded_by_id', None)
        if uploader_id is not None:
            return uploader_id
        uploaded_by = getattr(obj, 'uploaded_by', None)
        return uploaded_by.pk if uploaded_by is not None else None

    def get_uploader_username(self, obj):
        uploaded_by = getattr(obj, 'uploaded_by', None)
        return uploaded_by.username if uploaded_by is not None else None


# The detail view returns exactly the same representation as the list/upload
# responses, so there is no separate field set to keep in sync.
ScreenshotDetailSerializer = ScreenshotSerializer
