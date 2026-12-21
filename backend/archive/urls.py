"""API routes. One route per `ApiClient` method, nothing else."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from archive.admin_console import (
    AdminBackupRequeueView,
    AdminDriveSyncView,
    AdminMemberDetailView,
    AdminMemberListView,
)
from archive.overview import AdminOverviewView
from archive.views import (
    AnimeViewSet,
    ArchiveExportView,
    ArchiveImportView,
    CollectionViewSet,
    EpisodeViewSet,
    ImageViewSet,
    SearchView,
    StorageInfoView,
    TagViewSet,
)

router = DefaultRouter()
router.register('screenshots', ImageViewSet, basename='screenshot')
router.register('anime', AnimeViewSet, basename='anime')
router.register('episodes', EpisodeViewSet, basename='episode')
router.register('collections', CollectionViewSet, basename='collection')
router.register('tags', TagViewSet, basename='tag')

urlpatterns = [
    path('', include(router.urls)),
    path('search/', SearchView.as_view(), name='search'),
    path('storage/', StorageInfoView.as_view(), name='storage-info'),
    path('admin/overview/', AdminOverviewView.as_view(), name='admin-overview'),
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
    path('export/', ArchiveExportView.as_view(), name='archive-export'),
    path('import/', ArchiveImportView.as_view(), name='archive-import'),
]
