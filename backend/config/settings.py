"""
Django settings for the AnimeArchive API.

Configuration comes from the environment (optionally via `backend/.env`) so the
same code runs against SQLite locally and Neon in production.
"""

import os
import sys
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

from .security import require_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / '.env')
# The repo-root .env (where DATABASE_URL for Neon lives) is loaded as a
# fallback so `manage.py` works from a plain checkout without exporting vars.
load_dotenv(BASE_DIR.parent / '.env')


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {'1', 'true', 'yes', 'on'}


def env_list(name: str, default: str = '') -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(',') if item.strip()]


# Fail closed: sessions, CSRF and the signed Drive-preview / local-media
# capability URLs all derive from SECRET_KEY, so there is no committed
# fallback. Set DJANGO_SECRET_KEY (unique per deployment) in the environment.
# The one exception is `collectstatic` at image-build time (e.g. Wasmer
# remote builds, where runtime secrets are deliberately not present): it only
# copies static files and signs nothing, so an ephemeral key discarded with
# the process is safe there and nowhere else.
if 'collectstatic' in sys.argv[1:]:
    SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY') or 'collectstatic-ephemeral-key'
else:
    SECRET_KEY = require_secret_key(os.environ.get('DJANGO_SECRET_KEY'))

DEBUG = env_bool('DJANGO_DEBUG', True)

ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'corsheaders',
    'rest_framework',
    'archive',
    'api_access',
    'storage',
    'gdrive',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # Serves collected static files (admin CSS/JS) in production, where
    # Django itself no longer does. Harmless in dev.
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # Records the device category / last-seen time for signed-in sessions
    # shown in Settings → Active sessions.
    'api_access.middleware.SessionActivityMiddleware',
    # DRF views are CSRF-exempt and anonymous writes have no session CSRF
    # check, so cross-origin browser mutations are rejected here.
    'api_access.middleware.ApiOriginGuardMiddleware',
    'api_access.middleware.HideServerHeaderMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

# Neon in production is one env var away: set DATABASE_URL to the Neon connection
# string and the SQLite fallback is skipped. Neon requires `?sslmode=require`.
DATABASES = {
    'default': dj_database_url.parse(
        os.environ.get('DATABASE_URL', f'sqlite:///{BASE_DIR / "db.sqlite3"}'),
        conn_max_age=600,
    )
}

# SQLite lets only one writer through at a time, and by default a second
# writer raises "database is locked" instead of waiting. Parallel uploads
# (several requests in flight at once) therefore need a busy timeout plus
# immediate transactions, which begin with the write lock and honour that
# wait. Neon/PostgreSQL needs none of this.
if DATABASES['default']['ENGINE'] == 'django.db.backends.sqlite3':
    DATABASES['default'].setdefault('OPTIONS', {})
    DATABASES['default']['OPTIONS'].update({'timeout': 20, 'transaction_mode': 'IMMEDIATE'})

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {
        # Tolerates ENOSYS from flock on Wasmer Edge volumes (see config.storage).
        'BACKEND': 'config.storage.VolumeFileSystemStorage',
    },
    'staticfiles': {
        # Non-manifest variant: admin templates must never 500 over a
        # missing collected entry when collectstatic hasn't run (tests).
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}

# Local disk for phase 1. Image bytes stay behind object keys in the database so
# the B2/Drive adapters can take over without touching any call site. Media is
# only served through signed, expiring URLs (see archive.media_access).
MEDIA_URL = 'media/'
MEDIA_ROOT = Path(os.environ.get('DJANGO_MEDIA_ROOT', BASE_DIR / 'media'))
# Signed local-media URLs stay stable within this window (seconds) so browsers
# can cache them; each token is valid for 1x–2x the window.
MEDIA_URL_TTL_SECONDS = int(
    os.environ.get('MEDIA_URL_TTL_SECONDS', str(6 * 60 * 60))
)

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}

# The public deployment is read-only: anyone may look through the archive
# (cuts, series, shared collections, search) but every mutation needs a
# signed-in member, and staff-only surfaces (admin console, archive-wide
# destructive actions) add `IsAdminUser` on top. Set API_REQUIRE_AUTH=true to
# close reads behind sign-in as well.
API_REQUIRE_AUTH = env_bool('API_REQUIRE_AUTH', False)

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'api_access.authentication.ApiTokenAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated' if API_REQUIRE_AUTH
        else 'rest_framework.permissions.IsAuthenticatedOrReadOnly',
    ],
    'DEFAULT_PARSER_CLASSES': [
        'rest_framework.parsers.JSONParser',
        'rest_framework.parsers.MultiPartParser',
        'rest_framework.parsers.FormParser',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',
    ],
    'DEFAULT_THROTTLE_CLASSES': [
        'api_access.throttling.AdminExemptUserRateThrottle',
        'api_access.throttling.AdminExemptAnonRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'user': os.environ.get('THROTTLE_USER_RATE', '1000/hour'),
        'anon': os.environ.get('THROTTLE_ANON_RATE', '200/hour'),
        'login': os.environ.get('THROTTLE_LOGIN_RATE', '30/minute'),
        'login_user': os.environ.get('THROTTLE_LOGIN_USER_RATE', '10/minute'),
    },
    # The front end consumes whole lists and does its own filtering; pagination
    # would change every ApiClient return type.
    'DEFAULT_PAGINATION_CLASS': None,
    'PAGE_SIZE': None,
    'UNAUTHENTICATED_USER': None,
    # gdrive maps Google failures to the API's {code, message} shape and
    # delegates everything else to DRF's default handler.
    'EXCEPTION_HANDLER': 'gdrive.exceptions.google_exception_handler',
}

# Shared cache backend so DRF throttles are effective across worker processes.
# LocMemCache is per-process and would let each Gunicorn worker apply its own
# independent limit.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache',
        'LOCATION': os.environ.get(
            'CACHE_DIR',
            os.path.join(BASE_DIR, '.cache'),
        ),
        'TIMEOUT': None,
    }
}

CORS_ALLOWED_ORIGINS = env_list(
    'CORS_ALLOWED_ORIGINS',
    'http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001',
)

CSRF_TRUSTED_ORIGINS = env_list('CSRF_TRUSTED_ORIGINS', 'http://localhost:3000,http://127.0.0.1:3000')

# Session/CSRF cookies: Lax by default (same-site local dev). Hosted front end
# and API live on different *.wasmer.app subdomains, which browsers treat as
# cross-site (shared public suffix), so Lax cookies are dropped on fetch and
# every authenticated call 401s. Wasmer deploys set SameSite=None via env
# (backend/app.yaml); None requires Secure, hence the coupling below.
SESSION_COOKIE_SAMESITE = os.environ.get('SESSION_COOKIE_SAMESITE', 'Lax')
CSRF_COOKIE_SAMESITE = os.environ.get('CSRF_COOKIE_SAMESITE', SESSION_COOKIE_SAMESITE)
SESSION_COOKIE_SECURE = env_bool(
    'SESSION_COOKIE_SECURE', SESSION_COOKIE_SAMESITE.strip().lower() == 'none'
)
CSRF_COOKIE_SECURE = env_bool(
    'CSRF_COOKIE_SECURE', CSRF_COOKIE_SAMESITE.strip().lower() == 'none'
)

# Where the browser is sent after the Google consent flow finishes (the callback
# is a top-level navigation Google redirects to, so it must return the user to
# the app rather than leave them on a JSON response).
FRONTEND_URL = os.environ.get('FRONTEND_URL', 'http://localhost:3000').rstrip('/')

# --- Google Drive integration (gdrive app) ---------------------------------
# Scopes are deliberately the narrow drive.file set plus identity basics:
# the app only ever touches files it created itself.
GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '')
GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '')
# Local default uses `localhost` to match the dev SPA and FRONTEND_URL: browsers
# treat localhost and 127.0.0.1 as separate sites, so mixing them drops the
# signed OAuth nonce cookie before the callback (gdrive.W001 guards this). An
# empty/whitespace value falls back to the default, matching gdrive.services.
GOOGLE_REDIRECT_URI = (
    os.environ.get('GOOGLE_REDIRECT_URI', '').strip()
    or 'http://localhost:8000/api/auth/google/callback/'
)
# Fernet key(s) for encrypting OAuth tokens at rest; comma-separate to rotate.
GOOGLE_TOKEN_ENCRYPTION_KEY = os.environ.get('GOOGLE_TOKEN_ENCRYPTION_KEY', '')
GOOGLE_OAUTH_SCOPES = env_list(
    'GOOGLE_OAUTH_SCOPES',
    'openid,https://www.googleapis.com/auth/userinfo.email,https://www.googleapis.com/auth/userinfo.profile,https://www.googleapis.com/auth/drive.file',
)
# 'production' once the OAuth consent screen is published; in Google's
# Testing mode, Drive-scope refresh tokens expire after seven days.
GOOGLE_OAUTH_ENVIRONMENT = os.environ.get('GOOGLE_OAUTH_ENVIRONMENT', 'production')
MAX_UPLOAD_SIZE_MB = int(os.environ.get('MAX_UPLOAD_SIZE_MB', '50'))
GOOGLE_DRIVE_MAX_UPLOAD_MB = int(
    os.environ.get('GOOGLE_DRIVE_MAX_UPLOAD_MB', str(MAX_UPLOAD_SIZE_MB))
)
# Full-archive bundle (.zip) transfers: an archive of many cuts legitimately
# exceeds the single-image cap, so bundles get their own (larger) ceiling.
# Imports are synchronous; the cap documents the supported bundle size.
ARCHIVE_BUNDLE_MAX_UPLOAD_MB = int(
    os.environ.get('ARCHIVE_BUNDLE_MAX_UPLOAD_MB', '512')
)
ARCHIVE_BUNDLE_MAX_FILE_MB = int(
    os.environ.get('ARCHIVE_BUNDLE_MAX_FILE_MB', str(MAX_UPLOAD_SIZE_MB))
)
# Signed Drive preview URLs stay stable within this window (seconds) so
# browsers can cache them; each token is valid for 1x–2x the window.
DRIVE_PREVIEW_URL_TTL_SECONDS = int(
    os.environ.get('DRIVE_PREVIEW_URL_TTL_SECONDS', str(6 * 60 * 60))
)
# Derived disk cache for Drive preview/download bytes. Kept outside MEDIA_ROOT
# so cached Drive bytes can never be fetched through the signed-media route;
# override with DRIVE_PREVIEW_CACHE_DIR for a dedicated volume. Kept bounded so
# two members share repeated downloads.
DRIVE_PREVIEW_CACHE_DIR = (
    os.environ.get('DRIVE_PREVIEW_CACHE_DIR', '') or str(BASE_DIR / 'drive-cache')
)
DRIVE_PREVIEW_CACHE_MAX_BYTES = int(
    os.environ.get('DRIVE_PREVIEW_CACHE_MAX_BYTES', str(3 * 1024 * 1024 * 1024))
)
DRIVE_PREVIEW_CACHE_TTL_SECONDS = int(
    os.environ.get('DRIVE_PREVIEW_CACHE_TTL_SECONDS', str(7 * 24 * 60 * 60))
)
DRIVE_PREVIEW_CACHE_MAX_FILE_BYTES = int(
    os.environ.get('DRIVE_PREVIEW_CACHE_MAX_FILE_BYTES', str(25 * 1024 * 1024))
)
# A stalled Drive download must fail fast instead of holding a worker and the
# browser's <img> indefinitely (the viewer cannot fall back to its thumbnail
# until the original request actually errors).
DRIVE_PREVIEW_FIRST_CHUNK_TIMEOUT_SECONDS = float(
    os.environ.get('DRIVE_PREVIEW_FIRST_CHUNK_TIMEOUT_SECONDS', '10')
)

# The SPA needs credentialed requests for the OAuth session flow; origins are
# already an explicit allowlist above, so this stays opt-in per environment.
CORS_ALLOW_CREDENTIALS = env_bool('CORS_ALLOW_CREDENTIALS', False)

FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
# Whole-request limit must clear the largest accepted upload plus form fields.
DATA_UPLOAD_MAX_MEMORY_SIZE = (
    max(MAX_UPLOAD_SIZE_MB, GOOGLE_DRIVE_MAX_UPLOAD_MB, ARCHIVE_BUNDLE_MAX_UPLOAD_MB) + 5
) * 1024 * 1024
