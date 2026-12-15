"""Root URL configuration for the AnimeArchive API."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    # The API has no landing page; the browser's natural destination is admin.
    path('', RedirectView.as_view(pattern_name='admin:index', permanent=False)),
    path('admin/', admin.site.urls),
    path('api/', include('archive.urls')),
    path('api/', include('gdrive.urls')),
]

if settings.DEBUG:
    # Dev only: the reverse proxy serves media in production.
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
