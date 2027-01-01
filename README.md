# AnimeArchive

![AnimeArchive logo](./logo.png)

A private, two-person anime screenshot archive. Preserve the moments,
organise the memories, revisit the frames — with every member's screenshots
stored in **their own Google Drive** and browsed through one shared gallery.

Developer manual: [docs/index.html](docs/index.html) — a standalone landing and
instruction site for the REST API and MCP access (also served from the
repository's `docs/` folder on GitHub Pages).

## Stack

- **Front end:** Nuxt 4 (Vue 3, TypeScript) in SPA mode, TanStack Vue Query
  for server-state caching/invalidation, Tailwind CSS, Lucide icons. All data
  loads client-side; there is no SSR.
- **Back end:** Django 6 + Django REST Framework (`backend/`). Pillow
  converts uploads to AVIF (WebP fallback), preserves animated frames, builds
  thumbnails and derives dimensions/checksums.
- **Database:** Neon PostgreSQL in `aws-eu-central-1` (Frankfurt, next to the
  Wasmer `fr-roub1` app region so server-side round-trips stay in the EU) via
  `DATABASE_URL` (SQLite fallback for tests/local experiments). Neon stores
  metadata, connections, gallery membership and upload records — never image
  bytes.
- **Storage:** Google Drive per member (`drive.file` scope only) via
  `google-api-python-client`; OAuth tokens Fernet-encrypted at rest.
  Originals go to `ScreenshotLibrary/<Series Name>/` in the uploader's own
  Drive; members without a connected Drive upload to local disk. Derived
  thumbnails and a bounded preview cache live on the origin disk.
- **Auth:** Django session sign-in (two app accounts), then per-member
  Google OAuth 2.0 connection. See [docs/GOOGLE_SETUP.md](docs/GOOGLE_SETUP.md).

## Architecture in 30 seconds

```mermaid
flowchart TD
    Browser["Browser — two members"]
    subgraph Edge["Wasmer Edge hosting"]
        Web["Static frontend<br/>animearchive-web.wasmer.app<br/>Nuxt SPA · CDN cache · frame-denial headers"]
        API["API — animearchive-api.wasmer.app<br/>Django 6 + DRF under WASIX/Uvicorn<br/>region fr-roub1 · /data volume"]
    end
    subgraph Data["State and bytes"]
        Neon[("Neon PostgreSQL aws-eu-central-1<br/>metadata only — never image bytes")]
        Volume[("Wasmer volume /data<br/>local originals · thumbnails · Drive preview cache")]
        DriveA["Haruki Google Drive<br/>ScreenshotLibrary/series"]
        DriveB["Miyu Google Drive<br/>ScreenshotLibrary/series"]
    end
    Browser -->|"page + hashed assets<br/>CDN/browser cached"| Web
    Browser -->|"REST/JSON · session cookie · CSRF"| API
    API -->|"SQL queries"| Neon
    API -->|"signed media + preview cache"| Volume
    API -->|"drive.file scope · own credentials only"| DriveA
    API -->|"drive.file scope · own credentials only"| DriveB
    API -.->|"OAuth connect + token refresh"| Browser
```

Local development/Docker Compose mirrors the same two services on
`localhost:3000` (web) and `localhost:8000` (API); only the hosting
addresses and disk locations differ.

**Upload path**

1. Files are accepted in the upload modal (Title, Series, Type, Season,
   Episode, Tags, optional Timestamp/Notes) and re-encoded once as AVIF, with
   WebP as fallback if AVIF encoding is unavailable. Animated GIF/APNG/WebP
   frames are preserved.
2. If the **signed-in** uploader has a connected Drive, the converted original
   goes to `ScreenshotLibrary/<Series Name>/` in **their own** Drive. A small
   derived thumbnail is saved locally so gallery cards never download full
   originals.
3. If the uploader has no Drive connection — or the request is anonymous —
   the original is stored on local disk instead. Anonymous writes never inherit
   a member's identity or Drive: they stay local-only and ownerless. A
   connection that needs re-authentication is an error, not a silent fallback.
   Uploads are **never** redirected to the other member's Drive; a full Drive
   returns a 507 error.

**Read path**

1. The SPA loads metadata through TanStack Query (`/api/screenshots/`,
   `/api/anime/`, `/api/collections/`, …) and shares cached results across
   pages; mutations invalidate the affected keys.
2. Gallery cards use locally cached thumbnails. The viewer streams originals:
   local files via signed `/media/<path>?exp=...&sig=...` URLs (a valid,
   unexpired signature is always required) and Drive files via short-lived
   signed preview URLs (`?exp=...&sig=...`), which anonymous `<img>` loads
   need; a signed-in gallery member can also stream Drive previews through
   their session without a signature.
3. Signed URLs stay stable within a time window so browsers can cache them
   (local media responses carry `Cache-Control: private`). The origin keeps a
   bounded disk cache of Drive preview bytes outside `MEDIA_ROOT` (default
   `backend/drive-cache`, Compose `/app/data/drive-cache`), so a file downloaded
   once from Google is reused across views by both members (and removed when
   the cut is deleted).
4. Deleting a cut removes its Drive file (when Drive-backed), local files,
   preview cache, and archive rows — plus its now-empty
   `ScreenshotLibrary/<Series Name>/` folder when it was the last file in it.
   Removing or replacing a collection cover likewise removes the
   `Collection Covers` folder once it is empty; audio custom covers use the
   same cleanup for `Audio Covers`.

## Quick start (Docker)

```bash
cp backend/.env.example .env   # fill in DJANGO_SECRET_KEY (required) + DATABASE_URL + GOOGLE_*
docker compose up --build
```

`DJANGO_SECRET_KEY` is required — there is no fallback, and Compose refuses to
start without it. Generate a unique value with
`python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"`.
Settings fail closed when the key is missing, blank, `change-me*` or starts
with `django-insecure-`.

- App: http://localhost:3000
- API: http://localhost:8000/api/
- Django admin: http://localhost:8000/admin/

The API container runs migrations, collects static files and seeds the two
member accounts (`haruki` and `miyu`) on boot. Set their passwords with
`docker compose exec api python manage.py changepassword haruki` (and `miyu`),
or via the admin.

Docker Compose sets `ANIMEARCHIVE_SEED_DEMO=false`, so only the two member
accounts and the local storage account are seeded. Set
`ANIMEARCHIVE_SEED_DEMO=true` in `.env` if you want the demo series/frames.
Set `CORS_ALLOW_CREDENTIALS=true` in `.env` for session sign-in when running
the backend outside Compose (Compose already defaults it to `true`).

> First time? Do the Google setup below before connecting Drive in the app.

## Hosting on Wasmer Edge

Both pieces also run on Wasmer Edge with no code rewrite — Wasmer auto-detects
and packages the Django project (`backend/app.yaml`, remote build) and serves
the Nuxt SPA as a static site (`Staticfile` + `wasmer.toml` + `settings/config.toml`
at the repo root, output from `nuxt generate`).

- Frontend: https://animearchive-web.wasmer.app (static build, CDN cache on,
  frame-denial headers via `settings/config.toml`)
- API: https://animearchive-api.wasmer.app (Django via Uvicorn/ASGI under WASIX,
  pinned to `fr-roub1`, media on a `/data` volume, Neon via `DATABASE_URL` —
  the Neon project lives in `aws-eu-central-1` (Frankfurt), next to the app
  region, so server-side DB round-trips stay in the EU)

Merging to `main` redeploys through GitHub Actions automatically (see
[Deployment pipeline](#deployment-pipeline-cicd) below). The manual commands
remain as a fallback:

```bash
# API (secrets live in Wasmer app secrets, never in git — create once with
# `wasmer app secrets create --from-file=<local env file> --app aizen/animearchive-api`,
# then redeploy so they take effect)
cd backend && wasmer app deploy --build-remote --dir . --non-interactive --no-persist-id
cd ..

# Frontend (the API base is baked in at generate time)
NUXT_PUBLIC_API_BASE=https://animearchive-api.wasmer.app/api bun run generate
wasmer app deploy --dir . --non-interactive --no-persist-id --bump
```

Notes:

- Register `https://animearchive-api.wasmer.app/api/auth/google/callback/` as an
  authorized redirect URI in the Google OAuth client, or Drive connect will fail.
  The backend must send that same URL as `redirect_uri`: it is set in
  `backend/app.yaml` (`GOOGLE_REDIRECT_URI`), so a fresh deploy works as long as
  the Google client registration above exists (a Wasmer secret with the same
  value, if present, takes over — keep the two in sync).
- WASIX dependency ceiling: Pillow and psycopg-binary are pinned to the versions
  available for `wasix_wasm32` (see `backend/pyproject.toml`); AVIF encoding falls
  back to WebP if a WASIX Pillow build lacks it.
- `collectstatic` runs at remote-build time without runtime secrets, so settings
  use an ephemeral key for that one command only (it signs nothing).
- GitHub Actions deploys automatically on merge to `main`
  (`.github/workflows/deploy-api.yml` for `backend/**`, `deploy-web.yml` for
  frontend paths; both also support manual `workflow_dispatch`). They require a
  `WASMER_TOKEN` repository secret — set it once with
  `gh secret set WASMER_TOKEN` using a Wasmer account token.
- `.github/workflows/keep-warm.yml` pings the API every 5 minutes so Wasmer
  doesn’t recycle the idle instance between visits (cold WASIX starts cost
  seconds).

### Deployment pipeline (CI/CD)

```mermaid
flowchart LR
    Dev["Developer<br/>feature branch"]
    PR["Pull request<br/>feature → main"]
    Merge["Merge to main"]
    subgraph Actions["GitHub Actions"]
        APIF{"backend/** changed?"}
        WebF{"frontend paths changed?"}
        DeployAPI["Deploy API<br/>wasmer app deploy --build-remote<br/>backend/app.yaml"]
        DeployWeb["Deploy Web<br/>bun install + nuxt generate<br/>wasmer app deploy --bump"]
        Warm["Keep-warm ping<br/>schedule */5 * * * *<br/>GET /api/anime/"]
    end
    subgraph Wasmer["Wasmer Edge"]
        LiveAPI["animearchive-api<br/>WASIX Django · fr-roub1"]
        LiveWeb["animearchive-web<br/>static Nuxt SPA"]
    end
    Dev --> PR --> Merge
    Merge --> APIF
    Merge --> WebF
    APIF -->|"yes"| DeployAPI --> LiveAPI
    WebF -->|"yes"| DeployWeb --> LiveWeb
    Warm --> LiveAPI
```

- **API deploys** (`.github/workflows/deploy-api.yml`): pushes to `main`
  touching `backend/**` remote-build the Django app; Wasmer runs migrations
  as a post-deploy job against Neon. Runtime secrets are Wasmer app secrets.
- **Web deploys** (`.github/workflows/deploy-web.yml`): pushes touching
  `app/**`, `public/**`, `settings/**`, Nuxt/package config, or the Wasmer
  packaging files regenerate the static build (API base baked in via
  `NUXT_PUBLIC_API_BASE`) and publish a new web version.
- **Keep-warm** (`.github/workflows/keep-warm.yml`): scheduled ping every
  5 minutes (default-branch only) so the WASIX instance stays warm.
- All workflows authenticate with the `WASMER_TOKEN` repository secret and
  support manual `workflow_dispatch` runs. Per-app concurrency groups keep
  deploys from overlapping.

## Local development

Front end (Bun 1.5 is the single package manager, script and test runner for local dev, Docker and CI):

```bash
bun install
bun run dev        # http://localhost:3000
```

Back end (uv; or a plain venv + pip with the same dependencies):

```bash
cd backend
uv sync
cp .env.example .env   # set DJANGO_SECRET_KEY (required) or put shared values in the repo-root .env
uv run python manage.py migrate
ANIMEARCHIVE_SEED_DEMO=false uv run python manage.py seed_archive
uv run python manage.py runserver      # http://localhost:8000
```

> `seed_archive` defaults to seeding demo content when
> `ANIMEARCHIVE_SEED_DEMO` is unset; pass `false` on a real archive.

Settings load `backend/.env` first, then the repo-root `.env` as fallback,
so a root `.env` with `DATABASE_URL` works for both `manage.py` and Compose.

Front-end API base (`app/services/api/http.ts`):

- `NUXT_PUBLIC_API_BASE` — browser-reachable API origin
  (default `http://localhost:8000/api`; loopback hosts are aligned to the
  page hostname at runtime so session cookies stay same-site)
- `NUXT_API_BASE` — server-side only (unused in SPA mode, kept for parity)

For local Google Drive sign-in, keep one loopback hostname end to end: open the
app at `http://localhost:3000`, set
`GOOGLE_REDIRECT_URI=http://localhost:8000/api/auth/google/callback/`
(registered in the Google Cloud OAuth client) and
`FRONTEND_URL=http://localhost:3000`. Browsers treat `localhost` and `127.0.0.1`
as different sites, so mixing them drops the OAuth nonce and session cookies.
`GET /api/auth/google/login/` rejects a mixed local setup early with
`GOOGLE_LOOPBACK_HOST_MISMATCH`, and `manage.py check`/`runserver` prints a
`gdrive.W001` warning when the two settings disagree. If a production
`NUXT_PUBLIC_API_BASE` (e.g. `https://animearchive-api.wasmer.app/api`) is still
exported in the shell from deploy steps, unset or override it for local dev —
otherwise the local SPA talks to and authenticates against production.

## Environment

Copy `backend/.env.example` to `.env` (or `backend/.env`) and fill in values.
Never commit a filled `.env` — it is gitignored; `.env.example` is the template.
All `.env` / `.env.*` files (root and `backend/`) are recursively excluded
from Docker build contexts via `.dockerignore` (only `.env.example`
templates are allowed in); supply secrets at runtime via Compose's
`environment:` / root `.env`, not baked into images. Rotate any credentials
previously baked into built images.
The Nuxt app sends `Content-Security-Policy: frame-ancestors 'none'` and
`X-Frame-Options: DENY` on every route; a reverse proxy in front of it must
preserve (not strip or overwrite) those headers.

| Variable | Purpose |
| --- | --- |
| `DJANGO_SECRET_KEY` | **Required.** Unique secret for sessions, CSRF and signed capability URLs. No committed fallback; missing/placeholder/`django-insecure-*` values fail startup. Rotating it invalidates sessions, CSRF tokens, OAuth nonce cookies and all previously minted preview/media URLs |
| `DATABASE_URL` | Neon Postgres URL (`?sslmode=require`); SQLite used if unset |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | OAuth client (Web application) |
| `GOOGLE_REDIRECT_URI` | Must match the Console registration exactly; locally `http://localhost:8000/api/auth/google/callback/` (same loopback hostname as `FRONTEND_URL`) |
| `GOOGLE_TOKEN_ENCRYPTION_KEY` | Fernet key for tokens at rest (comma-separate to rotate) |
| `GOOGLE_OAUTH_SCOPES` | Defaults to `openid`, canonical userinfo email/profile, and `.../auth/drive.file` |
| `GOOGLE_OAUTH_ENVIRONMENT` | `testing` vs `production` note for operators (actual expiry is controlled by the Google consent screen) |
| `FRONTEND_URL` | Where the OAuth callback redirects the browser (default `http://localhost:3000`; keep its loopback hostname aligned with `GOOGLE_REDIRECT_URI`) |
| `CORS_ALLOWED_ORIGINS` / `CSRF_TRUSTED_ORIGINS` | Front-end origins allowed to call the API (include both `localhost:3000` and `127.0.0.1:3000` locally) |
| `CORS_ALLOW_CREDENTIALS` | Must be `true` so the SPA can carry the session cookie (the example template ships `false`; Compose's fallback is `true`, but a copied `.env` with `false` overrides it) |
| `MAX_UPLOAD_SIZE_MB` | Upload ceiling (default 50) |
| `API_REQUIRE_AUTH` | Default `false`: reads are public and every mutation requires a signed-in member or bearer token (`IsAuthenticatedOrReadOnly`); `true` requires authentication on every endpoint including reads. Drive/OAuth, token management, MCP and the admin console always require auth. Compose passes this through from `.env` |
| `ANIMEARCHIVE_SEED_DEMO` | `false` seeds only accounts/storage (Compose sets `false`; CLI defaults to demo on) |
| `DRIVE_PREVIEW_URL_TTL_SECONDS` | Stable signed preview URL window (default 21600 = 6 h; tokens live 1–2× the window) |
| `DRIVE_PREVIEW_CACHE_DIR` | Drive preview cache directory; empty means `backend/drive-cache` (Compose `/app/data/drive-cache`) — always outside `MEDIA_ROOT`, never served by `/media` |
| `DRIVE_PREVIEW_CACHE_MAX_BYTES` | Total cache budget (default 3 GiB) |
| `DRIVE_PREVIEW_CACHE_TTL_SECONDS` | Cache entry TTL (default 7 days) |
| `DRIVE_PREVIEW_CACHE_MAX_FILE_BYTES` | Skip caching single files above this size (default 25 MiB) |
| `MEDIA_URL_TTL_SECONDS` | Stable signed local-media URL window (default 21600 = 6 h; links live 1–2× the window) |

Also set `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` and `NUXT_PUBLIC_API_BASE`
appropriately for any non-local deployment, and keep `CORS_ALLOWED_ORIGINS` /
`CSRF_TRUSTED_ORIGINS` limited to your own front end (the anonymous write guard
rejects browser mutations from any other origin).

## Google Drive setup

Full walkthrough in [docs/GOOGLE_SETUP.md](docs/GOOGLE_SETUP.md). Summary:

1. Enable the Drive API; consent screen user type **External**; add only
   `openid`, `email`, `profile`, `https://www.googleapis.com/auth/drive.file`.
2. Web OAuth client with redirect URI
   `http://localhost:8000/api/auth/google/callback/` registered exactly
   (keep the production URI too — one client can hold several).
3. Add both members as test users (Testing mode) or publish the app.
   **Testing mode expires Drive refresh tokens after 7 days** — affected
   users simply reconnect; publishing removes the expiry.
4. In the app: **Settings → Account** sign in as yourself, then
   **Google Drive → Connect**. OAuth uses PKCE + single-use server-side state.

Disconnecting revokes/clears the local tokens but keeps the Drive folder/files
and archive records. Drive-backed frames then need a reconnect (same account)
before they can be previewed or deleted again.

## Features

- **Home dashboard** — featured frame, tally cards, newest cuts, series boards,
  collections.
- **Gallery** — masonry/grid/compact views, series/tag/favourite filters,
  selection, viewer with keyboard navigation, zoom, favourite,
  add-to-collection, delete cut, neighbour prefetch, and an inline metadata
  editor (title, series name via AniList autocomplete, type, season, episode
  number, scene title, tags, characters, timestamp, notes). The expand button
  opens an in-app view that fills the window with the image (hiding viewer
  chrome) without triggering browser/OS fullscreen; Esc or the exit button
  returns to the normal viewer. Moving a cut to a new series/episode prunes
  empty parents and creates/updates the series with its media type and cover art.
  Infinite-scroll pagination (60 cuts/page, opt-in `?page=` envelope; the plain
  array contract is unchanged for other surfaces) keeps the first paint light
  regardless of archive size, with sentinel prefetch and viewer page-boundary
  loading. Ambient glow mode (default on, persisted) paints a layered
  8×8/16×16 CPU-downsampled colour gradient behind the viewer with a
  contrast scrim and 400–600ms cross-fade.
- **Anime library** — series detail page with episode reels, per-series counts
  and in-app series/episode management: create a series by hand, edit its
  title/alt title/type/description/cover/favourite, delete it (with its cuts
  and Drive/local files), and add, edit or delete episodes (season, number,
  title, air date; deleting an episode keeps its cuts, unfiled). Series types
  are Series / Movie / OVA / ONA. Series cover art comes
  from AniList: selecting a suggestion stores its cover URL on the series, and
  missing covers are backfilled/resolved from AniList (cards fall back to an
  on-demand AniList lookup when `coverUrl` is empty).
- **Collections** — create/edit/delete shelves, private/shared visibility
  (private shelves are visible only to their signed-in owner), custom cover
  upload/replace/remove
  (stored in the uploader's Drive when connected, local disk fallback),
  detail page with gallery and viewer, add from viewer, bulk remove from shelf.
- **Multimedia** — dedicated Multimedia tab (header + sidebar + mobile nav)
  with Videos / Audio tabs filtering the gallery by media type. Audio cards
  and the viewer use the series cover (AniList) as artwork, with a vinyl
  sleeve visualizer (4 styles, rAF rotation with inertia, pivoted tonearm,
  style pills) and a Video.js player with a determinate Drive-fetch progress
  bar and themed control bar. An audio cut can carry a member-uploaded
  custom cover, stored in the uploader's Drive under
  `ScreenshotLibrary/Audio Covers/` when connected (local disk fallback) and
  shown everywhere the cut appears; removing it falls back to the series/AniList
  artwork, which is also used when no custom cover was uploaded.
- **Themes** — dark/light/system/custom modes; custom mode stores an accent
  and base colour (`aa-theme-custom`); resolved value in `data-theme`; inline
  pre-paint script resolves all modes before first paint.
- **Upload** — drag-and-drop, modal queue with preview/thumbnail strip,
  per-file progress, Title, Series combobox, Type, Season, Episode, optional
  Episode title, tag capsules, optional Timestamp, optional Characters
  (comma-separated) and Notes. A + tile at the end of the strip queues more
  images without closing the modal. Upload modes: Screenshots (images only),
  Episode clips (images + video), Episode audio and Artwork, each gating the
  accepted file types. New series are created on first
  upload and reused by name. Queued thumbnails can be dragged to reorder the
  upload (or removed individually with their x button). Signing in is required
  to open the uploader. Video and audio are also accepted: clips and tracks are
  transcoded in the browser with Mediabunny (AV1→VP9→H.264 for video,
  Opus→AAC for audio, lossless sources pass through) with encode progress,
  client-extracted poster frames, duration caps, and an optional audio type
  (OP/ED/Theme/OST) stored as a tag. Artwork uploads live behind an
  Episode clips / Episode audio / Artwork segment switcher.
- **Fast Drive delivery** — derived local thumbnails (1200px for the viewer
  fallback, 640px for gallery cards), stable signed preview URLs, HTTP cache
  headers, bounded origin preview cache (outside `MEDIA_ROOT`), signed local
  `/media` URLs with private cache headers, and TanStack Query in the SPA.
- **Unified Drive gallery API** across both accounts (`/api/drive/files/…`)
  with source-account attribution, pagination and signed previews.
- **Per-member Drive quota** endpoint; upload quota pre-checks and 507 handling.
- **Global search** (Ctrl/Cmd+K) across cuts, series and collections.
- **Settings** — app account sign-in, Google Drive connection status/quota,
  storage usage, dark/light/system/custom theme modes (Night Desk UI), API & MCP token management
  with copyable client config, Active sessions (per-device list with sign out
  for one session or all other sessions), plus Data management: archive JSON
  export, metadata-only import, bulk delete and confirmed wipe-all tools.

### Security / privacy notes

- OAuth access/refresh tokens are Fernet-encrypted at rest and never returned
  by serializers.
- Session hygiene: pasting a session cookie into another browser is not enough
  to appear in Settings — Active sessions only lists rows whose auth hash still
  matches the account (a password change removes every other session, and their
  rows are deleted, not left listed until expiry). Members can sign out one
  session or all other sessions; expired rows are pruned on sign-in and on every
  list. On Wasmer the web and API apps live on separate `*.wasmer.app`
  subdomains, which browsers treat as cross-site, so `backend/app.yaml` sets
  `SESSION_COOKIE_SAMESITE=None` + `SESSION_COOKIE_SECURE=true`; Safari/iOS ITP
  and third-party-cookie blocking can still drop that cookie, which makes Safari
  users sign in again more often (each lost cookie leaves an orphan row that
  Active sessions can now revoke, or that expires).
- The archive API is **public read-only by default**: anyone can browse cuts,
  series, shared collections, search and signed media URLs, while every write
  (upload, metadata edit, favourite, bulk actions, collection/series/episode
  CRUD, import) requires a signed-in member (session or bearer token). The
  in-app `/admin` overview and console actions, `/api/storage/`, export/import
  and the archive-wide wipe are staff-only (`IsAuthenticated` + `IsAdminUser`);
  the SPA hides those controls for anonymous and non-staff visitors and shows a
  sign-in prompt instead. Set `API_REQUIRE_AUTH=true` to close reads behind
  sign-in as well.
- Responses never carry email addresses: members appear by display name or
  username and connected Drives as `<name>'s Drive`, so Google account emails
  are absent from the admin overview, storage summary, Drive gallery and OAuth
  status payloads.
- Anonymous browser mutations from untrusted origins are rejected before any
  state change: `Origin`/`Referer` must be a configured front end or this host,
  and a `csrftoken` cookie must be echoed in `X-CSRFToken`. Requests without
  either signal (curl, API tokens, server-to-server) keep working.
- Drive/OAuth endpoints require a signed-in member. Signed preview URLs
  (`?exp=...&sig=...`) are capability URLs that require **both** an explicit,
  unexpired `exp` and a matching `sig`; expired, tampered or `exp`-stripped
  links are rejected, and session-authenticated gallery members remain a second
  way in.
- Local `/media/` files are served only through signed, expiring URLs
  (`/media/<path>?exp=...&sig=...`) with `Cache-Control: private`; unsigned,
  tampered or expired links are refused. The derived Drive preview cache lives
  outside `MEDIA_ROOT` and the `drive-cache/` prefix is never served from
  `/media`.
- `DJANGO_SECRET_KEY` has no committed fallback: missing, blank or placeholder
  values (`change-me*`, `django-insecure-*`) stop the app at startup. Rotating
  the key invalidates sessions, CSRF tokens, in-flight OAuth nonce cookies
  (≤ 30 min) and every previously minted Drive-preview / local-media URL.
- API tokens (Settings → API & MCP or `manage.py create_api_token`) are stored
  as SHA-256 hashes and shown once at creation. Send them as
  `Authorization: Bearer <token>` (or `X-API-Key`). Token management endpoints
  and the MCP endpoint always require authentication; `API_REQUIRE_AUTH=true`
  extends that requirement to anonymous reads as well.

## Drive preview cache & backfill

- New Drive uploads save a derived thumbnail locally automatically. Uploads
  now generate two local thumbnails: a 1200px JPEG (used by the viewer's
  fallback and zoom) and a 640px JPEG (used by gallery cards), so grid
  scrolling stays light without hurting full-size quality.
- New Drive uploads also seed `drive-cache` with the converted original bytes
  already in memory, so the uploader's first preview request is served from
  local disk without calling Google Drive. Seeding is best-effort and respects
  the cache TTL/size limits below.
- Existing Drive-backed images created before this feature can be backfilled
  once (idempotent; skips records without a Drive row and reports failures).
  The command now also generates the 640px grid variant, and the admin page
  exposes a "Backfill thumbnails" button with a live progress bar:
  
```bash
docker compose exec api python manage.py backfill_drive_thumbnails
# or locally:
cd backend && uv run python manage.py backfill_drive_thumbnails
```

- Preview byte cache lives outside `MEDIA_ROOT` — `backend/drive-cache` by
  default (in Compose `/app/data/drive-cache`, on the persisted `api-data`
  volume) — so cached Drive bytes are never served by the `/media/` route.
  Delete a cut to purge its cached copy; cache entries also expire per TTL and
  are evicted oldest-first over the size cap.
- Media cuts (video/audio) are skipped by `backfill_drive_thumbnails` — their
  poster frames are generated client-side at upload time and stored as the
  1200px/640px thumbnail pair, so there is nothing to regenerate server-side.
- Metadata is shared through Neon while `MEDIA_ROOT` is local to each app
  instance. If a derived thumbnail file is missing on the instance serving the
  request, the serializer omits the missing local URL and falls back to the
  signed Drive preview (or external URL); missing local-only files return empty
  URLs instead of broken image links. Run `backfill_drive_thumbnails` on a new
  instance to generate its own local thumbnails for Drive-backed frames.
- Existing series without cover art can be populated from AniList (idempotent;
  skips series with no AniList match and reports failures):

```bash
docker compose exec api python manage.py backfill_anime_covers
# refresh existing covers with --force
```

- Deleting the last cut of an episode/series now removes the empty parent rows
  automatically. Existing orphans left by older deletions can be cleaned once
  (supports `--dry-run`):

```bash
docker compose exec api python manage.py prune_empty_anime
```

- Empty series / `Collection Covers` / `Audio Covers` folders left in
  members' Drives by older deletes can be cleaned once (supports `--dry-run`):

```bash
docker compose exec api python manage.py prune_empty_drive_folders
```

- Audio custom covers uploaded before Drive mirroring can be moved from local
  disk into each uploader's `ScreenshotLibrary/Audio Covers/` folder once
  (keeps the local derived thumbnail; supports `--dry-run`):

```bash
docker compose exec api python manage.py backfill_audio_covers
```

## API overview

**Archive**

- `GET/POST /api/screenshots/`; `GET/PATCH/DELETE /api/screenshots/<id>/`;
  `POST /api/screenshots/<id>/toggle_favourite/`;
  `POST|DELETE /api/screenshots/<id>/custom-cover/` (audio cuts only; stores the
  cover in the uploader's Drive under `ScreenshotLibrary/Audio Covers/` when
  connected, local disk fallback; returned as `customCoverUrl` and preferred
  for `thumbUrl`/`thumbGridUrl` everywhere);
  `POST /api/screenshots/bulk_delete/`, `POST /api/screenshots/bulk_favourite/`,
  `POST /api/screenshots/bulk_tag/`, `POST /api/screenshots/wipe/`
  (PATCH updates metadata: title, sceneTitle, characters, tags, notes,
  timecode, favourite, animeId/episodeId, or `seriesName` + `mediaType` +
  `season` + `episodeNumber` to move the cut to another series/episode; list
  filters: `animeId`, `episodeId`, `favourite`, `tag`, `collectionId`, `q`,
  `limit`). Bulk actions take `imageIds`: `bulk_delete` removes the cuts (Drive
  files included) and reports `failed`, `bulk_favourite` takes
  `favourite: true|false`, `bulk_tag` takes `tags: [...]` plus
  `mode: "add"|"remove"` (default `add`; removing detaches links, never deletes
  the tags) — both return `updated` and `missing` ids.
- `GET/POST /api/anime/`, `GET/PATCH/DELETE /api/anime/<id>/`,
  `GET /api/anime/<id>/episodes/` (series write fields: `title`, `altTitle`,
  `mediaType`, `description`, `coverUrl`, `coverImageId`, `favourite`;
  deleting a series removes its cuts and their Drive/local files)
- `GET/POST /api/episodes/`, `GET/PATCH/DELETE /api/episodes/<id>/`,
  `GET /api/tags/` (episode write fields: `animeId`, `season`, `number`,
  `title`, `airDate`; `(anime, season, number)` is unique and deleting an
  episode keeps its cuts unfiled)
- `GET/POST /api/collections/`; `GET/PATCH/DELETE /api/collections/<id>/`;
  `POST /api/collections/<id>/add_image/`, `POST /api/collections/<id>/remove_image/`
  (multipart `POST`/`PATCH` accepts a `cover` image file to set/replace the
  collection cover and `removeCover=true` to clear it; covers upload to the
  uploader's Drive under `ScreenshotLibrary/Collection Covers/` when connected
  and fall back to local disk only without a Drive connection). Collections
  carry `visibility`: `"shared"` (default — both members and anonymous readers)
  or `"private"` (only the signed-in owner). Creating or switching to private
  requires an owner, so anonymous requests get a 400; a private collection is
  excluded from list/detail, `collectionId` filters, search, export and the
  admin count for everyone else (404), and making an ownerless shared shelf
  private claims it for the signed-in member.
- `GET /api/search/?q=`, `GET /api/storage/`
- `GET /api/admin/overview/` (admin summary for the in-app `/admin` page:
  counts, storage headroom, each member's Drive connection state, recent
  uploads, recent Drive syncs and backup-job rows when present — never tokens)
- `GET /api/admin/members/`, `PATCH /api/admin/members/<public_id>/` (signed-in
  staff only: edit a member's role, display name and staff/admin access; the
  last owner, your own staff access and the last staff account are protected)
- `POST /api/admin/backups/requeue/` (signed-in staff only: re-queue failed
  backup jobs — all of them, or `{"ids": [...]}`; clears last error and
  completion time)
- `POST /api/admin/drive/sync/` (signed-in staff only: run a sync for the
  calling member's own Drive connection; body `{"syncType": "full"|"incremental"}`,
  default `full`)
- `GET /api/export/` (streamed metadata JSON), `POST /api/import/`
  (multipart `file` or raw JSON; metadata-only, idempotent, transactional)

**Auth / Google Drive**

- `POST /api/auth/app-login/`, `GET /api/auth/app-session/`,
  `POST /api/auth/app-logout/`
- `GET/POST /api/auth/api-tokens/`, `DELETE /api/auth/api-tokens/<id>/`
  (session or bearer auth; list active tokens, create returns the raw token
  once, delete revokes)
- `POST /api/mcp/` (hosted stateless MCP endpoint; requires an API token)
- `GET /api/auth/google/login|callback|status/`,
  `POST /api/auth/google/disconnect/`
- `GET /api/drive/storage/`, `POST /api/drive/upload/`,
  `GET /api/drive/files/` (+ `/<file_id>/`, `preview/`, `download/`)
- Signed previews: `GET /api/drive/files/<file_id>/preview/?exp=<unix>&sig=<sig>`
  (both parameters are required and must be unexpired; session-authenticated
  gallery members can also stream previews without a signature). Local media is
  served only through signed `GET /media/<path>?exp=<unix>&sig=<sig>` URLs.

## API & MCP access

The standalone developer manual at [docs/index.html](docs/index.html) covers
the same setup with copyable snippets, an endpoint reference, the tool
catalogue, protocol notes and JavaScript/Python recipes.

Create a personal API token in **Settings → API & MCP** (the raw token is shown
once) or from the CLI inside the API container:

```bash
docker compose exec api python manage.py create_api_token --user haruki --name "Claude desktop"
```

Authenticate REST calls with `Authorization: Bearer <token>` (or
`X-API-Key: <token>`). The existing archive REST API works unchanged; to make
authentication mandatory for every archive endpoint, set `API_REQUIRE_AUTH=true`
on the API service.

MCP clients connect to `POST /api/mcp/` with the same bearer header. The
endpoint is stateless Streamable HTTP JSON-RPC 2.0, supports protocol versions
`2024-11-05` through `2026-07-28` (legacy `initialize` handshake and modern
`server/discover`), and exposes tools for:

- `archive_overview`, `search_archive`
- `list_anime`, `get_anime`
- `list_collections`, `get_collection`
- `list_cuts`, `get_cut`
- `create_collection`, `add_cut_to_collection`, `remove_cut_from_collection`
- `update_cut` (title, scene title, notes, timecode, tags, characters, favourite)

Example client config (the Settings page shows the live URL and a copy button):

```json
{
  "mcpServers": {
    "animearchive": {
      "url": "http://localhost:8000/api/mcp/",
      "headers": { "Authorization": "Bearer <your-api-token>" }
    }
  }
}
```

Errors are consistent `{"code": "...", "message": "..."}` JSON (401
`GOOGLE_REAUTH_REQUIRED`, 507 `STORAGE_QUOTA_EXCEEDED`, 429
`GOOGLE_RATE_LIMITED`, …). Full table in
[docs/GOOGLE_SETUP.md](docs/GOOGLE_SETUP.md#5-endpoints).

## Tests

Backend (Google APIs fully mocked — no credentials needed):

```bash
cd backend
# DJANGO_SECRET_KEY is required (put it in .env, or export a throwaway one here)
DATABASE_URL=sqlite:///:memory: uv run python manage.py test
```

Front end (there is no unit-test runner yet; type-check/build + manual browser
verification):

```bash
bun run typecheck
bun run build
```

## Project layout

```
app/
  pages/                 home, gallery, recent, favourites, upload,
                         settings, status, log, admin/*, anime/*, collections/*
  components/            app shell, gallery, viewer, collections, ui, search
  composables/           useGallery, useAnimeIndex, useSidebar, useTheme
  plugins/               vue-query.client.ts, api-unreachable.client.ts
  services/api/          client.ts, http.ts, queries.ts (TanStack keys/hooks), types.ts
  assets/css/            tokens.css, tailwind.css, base.css
backend/
  archive/               series/episodes/images/collections API + ingest pipeline
                         + collection cover storage (covers.py)
                         + management commands (seed_archive, backfill_drive_thumbnails)
  api_access/            hashed API tokens, bearer auth, hosted MCP endpoint/tools
  storage/               storage accounts + per-file locations
  gdrive/                OAuth, Drive service, stable signed previews,
                         preview cache, unified gallery API, tests
  config/                Django settings (incl. volume storage), root URLs
  app.yaml               Wasmer API app config (fr-roub1, /data volume)
docs/                    index.html + assets/ (standalone API & MCP manual site),
                         GOOGLE_SETUP.md and design/architecture notes
.github/workflows/       deploy-api.yml, deploy-web.yml (merge-to-main deploys),
                         keep-warm.yml (5-minute API ping)
app.yaml · Staticfile · wasmer.toml · settings/config.toml
                         static frontend packaging for Wasmer Edge
docker-compose.yml
```
