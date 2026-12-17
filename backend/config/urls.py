"""Root URL configuration for the AnimeArchive API."""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.decorators.cache import cache_control
from django.views.generic import RedirectView
from django.views.static import serve

urlpatterns = [
    # The API has no landing page; the browser's natural destination is admin.
    path('', RedirectView.as_view(pattern_name='admin:index', permanent=False)),
    path('admin/', admin.site.urls),
    path('api/', include('archive.urls')),
    path('api/', include('gdrive.urls')),
    path('api/', include('api_access.urls')),
]

# Uploaded frames live under MEDIA_ROOT and the SPA loads them straight
# from the API origin, so media must be served in every mode — the
# DEBUG-only static() helper would 404 them under gunicorn. Private
# two-person app; serve() normalizes paths against MEDIA_ROOT. UUID-named
# media objects never change, so browsers/proxies may cache them forever.
_media_serve = cache_control(public=True, max_age=31536000, immutable=True)(serve)

urlpatterns += [
    path('media/<path:path>', _media_serve, {'document_root': settings.MEDIA_ROOT}),
]
