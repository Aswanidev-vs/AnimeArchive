"""Admin is the archive's management surface for its two members."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.utils.html import format_html

from archive.models import (
    Anime,
    Collection,
    CollectionImage,
    Episode,
    Image,
    ImageTag,
    Profile,
    Tag,
)
from archive.serializers import existing_file_url


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    extra = 0
    fk_name = 'user'


class UserAdmin(BaseUserAdmin):
    inlines = [ProfileInline]
    list_display = ['username', 'public_id', 'role', 'is_staff']

    @admin.display(description='Archive id')
    def public_id(self, obj):
        profile = getattr(obj, 'profile', None)
        return profile.public_id if profile else '—'

    @admin.display(description='Role')
    def role(self, obj):
        profile = getattr(obj, 'profile', None)
        return profile.role if profile else '—'


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ['public_id', 'display_name', 'role', 'user']
    list_filter = ['role']
    search_fields = ['public_id', 'user__username', 'user__first_name']
    autocomplete_fields = ['user']


class EpisodeInline(admin.TabularInline):
    model = Episode
    extra = 0
    fields = ['season', 'number', 'title', 'air_date']


@admin.register(Anime)
class AnimeAdmin(admin.ModelAdmin):
    list_display = ['title', 'alt_title', 'frames', 'reels', 'favourite', 'updated_at']
    list_filter = ['favourite']
    search_fields = ['title', 'alt_title']
    inlines = [EpisodeInline]
    autocomplete_fields = ['cover_image']

    @admin.display(description='Frames')
    def frames(self, obj):
        return obj.images.count()

    @admin.display(description='Episodes')
    def reels(self, obj):
        return obj.episodes.count()


@admin.register(Episode)
class EpisodeAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'anime', 'season', 'number', 'title', 'frames']
    list_filter = ['season', 'anime']
    search_fields = ['title', 'anime__title']
    autocomplete_fields = ['anime']

    @admin.display(description='Frames')
    def frames(self, obj):
        return obj.images.count()


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ['name', 'usage']
    search_fields = ['name']

    @admin.display(description='Frames')
    def usage(self, obj):
        return obj.images.count()


class ImageTagInline(admin.TabularInline):
    model = ImageTag
    extra = 0
    autocomplete_fields = ['tag']


class CollectionImageInline(admin.TabularInline):
    model = CollectionImage
    extra = 0
    autocomplete_fields = ['image']


@admin.register(Image)
class ImageAdmin(admin.ModelAdmin):
    list_display = [
        'preview', 'title', 'kind', 'anime', 'episode', 'favourite',
        'upload_status', 'dimensions', 'uploaded_by', 'created_at',
    ]
    list_display_links = ['title']
    list_filter = ['kind', 'favourite', 'upload_status', 'anime', 'mime_type']
    list_select_related = ['anime', 'episode', 'uploaded_by']
    search_fields = ['title', 'scene_title', 'notes', 'description', 'characters']
    autocomplete_fields = ['anime', 'episode', 'uploaded_by']
    inlines = [ImageTagInline]
    date_hierarchy = 'created_at'
    readonly_fields = [
        'thumbnail_preview', 'width', 'height', 'mime_type', 'file_size',
        'checksum_sha256', 'created_at',
    ]
    fieldsets = [
        ('Filing', {'fields': ['kind', 'anime', 'episode', 'title', 'scene_title']}),
        ('Description', {'fields': ['characters', 'notes', 'description', 'timecode', 'favourite']}),
        ('Bytes', {'fields': ['original', 'thumbnail', 'thumbnail_preview', 'width',
                              'height', 'mime_type', 'file_size', 'checksum_sha256',
                              'upload_status']}),
        ('Provenance', {'fields': ['uploaded_by', 'created_at', 'viewed_at']}),
    ]

    @admin.display(description='')
    def preview(self, obj):
        url = obj.thumb_url or existing_file_url(obj.thumbnail)
        if not url:
            return '—'
        return format_html(
            '<img src="{}" style="height:44px;width:44px;object-fit:cover;border-radius:6px" />',
            url,
        )

    @admin.display(description='Preview')
    def thumbnail_preview(self, obj):
        return self.preview(obj)

    @admin.display(description='Size')
    def dimensions(self, obj):
        if obj.width and obj.height:
            return f'{obj.width}×{obj.height}'
        return '—'


@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ['name', 'owner', 'visibility', 'frame_count', 'updated_at']
    list_filter = ['visibility']
    search_fields = ['name', 'description']
    autocomplete_fields = ['owner', 'cover_image']
    inlines = [CollectionImageInline]

    @admin.display(description='Frames')
    def frame_count(self, obj):
        return obj.entries.count()


admin.site.unregister(User)
admin.site.register(User, UserAdmin)

admin.site.site_header = 'AnimeArchive'
admin.site.site_title = 'AnimeArchive'
admin.site.index_title = 'Archive management'
