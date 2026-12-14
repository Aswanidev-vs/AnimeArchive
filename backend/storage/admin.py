"""Admin for storage accounts, physical locations and backup jobs."""

from django.contrib import admin
from django.utils import timezone

from storage.models import BackupJob, ImageLocation, StorageAccount


class ImageLocationInline(admin.TabularInline):
    model = ImageLocation
    extra = 0
    fields = ['object_key', 'location_type', 'verification_status', 'size_bytes']
    readonly_fields = ['object_key']


@admin.register(StorageAccount)
class StorageAccountAdmin(admin.ModelAdmin):
    list_display = ['account_label', 'provider', 'connection_status', 'owner', 'stored_bytes']
    list_filter = ['provider', 'connection_status']
    search_fields = ['account_label']
    autocomplete_fields = ['owner']
    inlines = [ImageLocationInline]

    @admin.display(description='Stored')
    def stored_bytes(self, obj):
        total = sum(location.size_bytes or 0 for location in obj.locations.all())
        return f'{total / (1024 * 1024):.1f} MB'


@admin.register(ImageLocation)
class ImageLocationAdmin(admin.ModelAdmin):
    list_display = ['object_key', 'image', 'storage_account', 'location_type', 'verification_status']
    list_filter = ['location_type', 'verification_status', 'storage_account']
    search_fields = ['object_key', 'image__title']
    autocomplete_fields = ['image', 'storage_account']


@admin.register(BackupJob)
class BackupJobAdmin(admin.ModelAdmin):
    list_display = ['id', 'image', 'destination_account', 'status', 'attempts', 'created_at']
    list_filter = ['status', 'destination_account']
    search_fields = ['image__title', 'checksum_sha256']
    readonly_fields = ['created_at', 'completed_at', 'attempts', 'last_error']
    autocomplete_fields = ['image', 'source_location', 'destination_account']
    actions = ['requeue']

    @admin.action(description='Re-queue failed jobs')
    def requeue(self, request, queryset):
        updated = queryset.filter(status=BackupJob.FAILED).update(
            status=BackupJob.QUEUED, last_error='', completed_at=None
        )
        self.message_user(request, f'{updated} job(s) re-queued at {timezone.now():%H:%M}.')
