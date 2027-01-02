"""API routes. One route per `ApiClient` method, nothing else."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from archive.admin_console import (
    AdminBackupRequeueView,
    AdminBackfillThumbnailsView,
    AdminDriveSyncView,
    AdminMemberDetailView,
    AdminMemberListView,
)
from archive.overview import AdminActivityView, AdminOverviewView, SystemStatusView
from archive.views import (
    AnimeViewSet,
    ArchiveExportView,
    ArchiveImportView,
    BundleDownloadView,
    BundleProgressView,
    CollectionViewSet,
    CurrentProfileView,
    EpisodeViewSet,
    ImageViewSet,
    MemberListView,
    SearchView,
    StorageInfoView,
    TagViewSet,
)

router = DefaultRouter()
router.include_root_view = False
router.register('screenshots', ImageViewSet, basename='screenshot')
router.register('anime', AnimeViewSet, basename='anime')
router.register('episodes', EpisodeViewSet, basename='episode')
router.register('collections', CollectionViewSet, basename='collection')
router.register('tags', TagViewSet, basename='tag')

urlpatterns = [
    path('', include(router.urls)),
    path('search/', SearchView.as_view(), name='search'),
    path('members/', MemberListView.as_view(), name='members'),
    path('auth/profile/', CurrentProfileView.as_view(), name='current-profile'),
    path('storage/', StorageInfoView.as_view(), name='storage-info'),
    path('admin/overview/', AdminOverviewView.as_view(), name='admin-overview'),
    path('admin/activity/', AdminActivityView.as_view(), name='admin-activity'),
    path('status/', SystemStatusView.as_view(), name='system-status'),
    path('admin/members/', AdminMemberListView.as_view(), name='admin-members'),
    path(
        'admin/members/<str:public_id>/',
        AdminMemberDetailView.as_view(),
        name='admin-member-detail',
    ),
    path(
        'admin/backups/requeue/',
        AdminBackupRequeueView.as_view(),
        name='admin-backups-requeue',
    ),
    path('admin/drive/sync/', AdminDriveSyncView.as_view(), name='admin-drive-sync'),
    path('admin/thumbnails/backfill/', AdminBackfillThumbnailsView.as_view(), name='admin-backfill-thumbnails'),
    path('export/', ArchiveExportView.as_view(), name='archive-export'),
    path('export/bundle-progress/', BundleProgressView.as_view(), name='archive-bundle-progress'),
    path('export/bundle-download/<str:token>/', BundleDownloadView.as_view(), name='archive-bundle-download'),
    path('import/', ArchiveImportView.as_view(), name='archive-import'),
]
