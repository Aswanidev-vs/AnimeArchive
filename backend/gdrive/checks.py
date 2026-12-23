"""Django system checks for the Google Drive integration."""

from django.conf import settings
from django.core.checks import Warning, register

from .hosts import effective_redirect_uri, loopback_hostname


@register()
def check_loopback_oauth_hosts(app_configs, **kwargs):
    """Warn when local OAuth/frontend URLs mix ``localhost`` and ``127.0.0.1``."""
    redirect_uri = effective_redirect_uri(
        getattr(settings, 'GOOGLE_REDIRECT_URI', '')
    )
    frontend_url = getattr(settings, 'FRONTEND_URL', '') or ''
    redirect_host = loopback_hostname(redirect_uri)
    frontend_host = loopback_hostname(frontend_url)
    if not redirect_host or not frontend_host or redirect_host == frontend_host:
        return []

    return [
        Warning(
            f'GOOGLE_REDIRECT_URI uses {redirect_host} while FRONTEND_URL uses '
            f'{frontend_host}; browsers treat localhost and 127.0.0.1 as different '
            'sites, so the OAuth nonce cookie or the signed-in session will be '
            'missing across the Google Drive callback.',
            hint=(
                'Use the same loopback hostname for both URLs, register the redirect '
                'URI in Google Cloud Console, and open the app at that hostname.'
            ),
            id='gdrive.W001',
        )
    ]
