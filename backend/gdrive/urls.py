"""Google Drive API routes: OAuth connect/disconnect plus the shared gallery."""

from django.urls import path

from gdrive.views import (
    AppChangePasswordView,
    AppLoginView,
    AppLogoutView,
    AppSessionRevokeView,
    AppSessionView,
    AppSessionsView,
    DriveFileDetailView,
    DriveFileDownloadView,
    DriveFileListView,
    DriveFilePreviewView,
    DriveStorageView,
    DriveUploadView,
    GoogleCallbackView,
    GoogleDisconnectView,
    GoogleLoginView,
    GoogleStatusView,
)

app_name = 'gdrive'

urlpatterns = [
    path('auth/app-login/', AppLoginView.as_view(), name='app-login'),
    path('auth/app-session/', AppSessionView.as_view(), name='app-session'),
    path('auth/app-sessions/', AppSessionsView.as_view(), name='app-sessions'),
    path(
        'auth/app-sessions/<str:session_id>/',
        AppSessionRevokeView.as_view(),
        name='app-session-revoke',
    ),
    path('auth/app-logout/', AppLogoutView.as_view(), name='app-logout'),
    path(
        'auth/app-change-password/',
        AppChangePasswordView.as_view(),
        name='app-change-password',
    ),
    path('auth/google/login/', GoogleLoginView.as_view(), name='google-login'),
    path('auth/google/callback/', GoogleCallbackView.as_view(), name='google-callback'),
    path('auth/google/status/', GoogleStatusView.as_view(), name='google-status'),
    path('auth/google/disconnect/', GoogleDisconnectView.as_view(), name='google-disconnect'),
    path('drive/storage/', DriveStorageView.as_view(), name='drive-storage'),
    path('drive/upload/', DriveUploadView.as_view(), name='drive-upload'),
    path('drive/files/', DriveFileListView.as_view(), name='drive-file-list'),
    # `str` (not `int`/`slug`/`uuid`): Drive file ids contain '-' and '_'.
    path('drive/files/<str:file_id>/', DriveFileDetailView.as_view(), name='drive-file-detail'),
    path(
        'drive/files/<str:file_id>/preview/',
        DriveFilePreviewView.as_view(),
        name='drive-file-preview',
    ),
    path(
        'drive/files/<str:file_id>/download/',
        DriveFileDownloadView.as_view(),
        name='drive-file-download',
    ),
]
