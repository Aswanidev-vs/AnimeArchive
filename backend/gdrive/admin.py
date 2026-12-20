"""Read-only admin for the Google Drive bookkeeping models.

These rows are written by the OAuth flow, uploads and sync jobs, never by hand,
so the admin only reads them. Token fields (OAuth access/refresh tokens, PKCE
verifiers, state values and pagination tokens) are excluded outright — the
admin must never render credentials.
"""

from django.contrib import admin

from gdrive.models import (
    DriveStorageSnapshot,
    DriveSyncRecord,
    Gallery,
    GalleryMember,
    GoogleDriveConnection,
    OAuthState,
    Screenshot,
    UploadRecord,
)


class ReadOnlyAdmin(admin.ModelAdmin):
    """List and detail views only: no add, no edit, no delete."""

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        excluded = set(self.get_exclude(request, obj) or ())
        return [field.name for field in self.model._meta.fields if field.name not in excluded]


@admin.register(GoogleDriveConnection)
class GoogleDriveConnectionAdmin(ReadOnlyAdmin):
    list_display = [
        'user', 'google_account_id', 'is_connected', 'reauth_required',
        'drive_folder_id', 'last_synced_at', 'updated_at',
    ]
    list_filter = ['is_connected', 'reauth_required']
    list_select_related = ['user']
    search_fields = ['google_account_id', 'user__username']
    exclude = ['access_token', 'refresh_token']
    date_hierarchy = 'created_at'


@admin.register(OAuthState)
class OAuthStateAdmin(ReadOnlyAdmin):
    list_display = ['user', 'created_at']
    list_select_related = ['user']
    exclude = ['state', 'code_verifier']


@admin.register(Gallery)
class GalleryAdmin(ReadOnlyAdmin):
    list_display = ['name', 'created_by', 'created_at']
    list_select_related = ['created_by']
    search_fields = ['name']


@admin.register(GalleryMember)
class GalleryMemberAdmin(ReadOnlyAdmin):
    list_display = ['gallery', 'user', 'role', 'joined_at']
    list_filter = ['role']
    list_select_related = ['gallery', 'user']
    search_fields = ['gallery__name', 'user__username']


@admin.register(Screenshot)
class ScreenshotAdmin(ReadOnlyAdmin):
    list_display = [
        'filename', 'uploaded_by', 'connection', 'status', 'mime_type',
        'dimensions', 'created_at',
    ]
    list_filter = ['status', 'mime_type']
    list_select_related = ['uploaded_by', 'connection']
    search_fields = ['filename', 'google_file_id', 'uploaded_by__username']
    date_hierarchy = 'created_at'

    @admin.display(description='Size')
    def dimensions(self, obj):
        if obj.width and obj.height:
            return f'{obj.width}×{obj.height}'
        return '—'


@admin.register(UploadRecord)
class UploadRecordAdmin(ReadOnlyAdmin):
    list_display = [
        'original_filename', 'user', 'status', 'error_code', 'started_at', 'completed_at',
    ]
    list_filter = ['status']
    list_select_related = ['user', 'connection']
    search_fields = ['original_filename', 'user__username']
    date_hierarchy = 'started_at'


@admin.register(DriveStorageSnapshot)
class DriveStorageSnapshotAdmin(ReadOnlyAdmin):
    list_display = [
        'connection', 'usage_bytes', 'limit_bytes', 'remaining_bytes',
        'is_unlimited', 'captured_at',
    ]
    list_filter = ['is_unlimited']
    list_select_related = ['connection']
    date_hierarchy = 'captured_at'


@admin.register(DriveSyncRecord)
class DriveSyncRecordAdmin(ReadOnlyAdmin):
    list_display = [
        'connection', 'sync_type', 'status', 'files_processed', 'files_updated',
        'error_count', 'started_at', 'completed_at',
    ]
    list_filter = ['sync_type', 'status']
    list_select_related = ['connection']
    exclude = ['last_page_token']
    date_hierarchy = 'started_at'
