"""Root URL configuration for the AnimeArchive API."""

from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from archive.media_access import serve_media

urlpatterns = [
    # The API has no landing page; the browser's natural destination is admin.
    path('', RedirectView.as_view(pattern_name='admin:index', permanent=False)),
    path('admin/', admin.site.urls),
    path('api/', include('archive.urls')),
    path('api/', include('gdrive.urls')),
    path('api/', include('api_access.urls')),
]

# Local media lives under MEDIA_ROOT and the SPA loads it straight from the API
# origin, so it must be served in every mode (the DEBUG-only static() helper
# would 404 under gunicorn). Access is capability-based: only URLs carrying a
# valid, unexpired exp/sig pair minted by the API are served, with private
# cache headers.
urlpatterns += [
    path('media/<path:path>', serve_media, name='signed-media'),
]
