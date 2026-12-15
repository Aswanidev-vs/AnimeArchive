# AnimeArchive

![AnimeArchive logo](./logo.png)

A private, two-person anime screenshot archive. Preserve the moments,
organise the memories, revisit the frames — with every member's screenshots
stored in **their own Google Drive** and browsed through one shared gallery.

## Stack

- **Front end:** Nuxt 4 (Vue 3, TypeScript) in SPA mode, Tailwind CSS,
  Lucide icons. All data loads client-side; there is no SSR.
- **Back end:** Django 6 + Django REST Framework (`backend/`), Pillow for
  thumbnails/dimensions.
- **Database:** Neon PostgreSQL via `DATABASE_URL` (SQLite fallback for
  tests/local experiments). Neon stores metadata, connections, gallery
  membership and upload records — never image bytes.
- **Storage:** Google Drive per member (`drive.file` scope only) via
  `google-api-python-client`; OAuth tokens Fernet-encrypted at rest.
  Members without a connected Drive upload to local disk.
- **Auth:** Django session sign-in (two app accounts), then per-member
  Google OAuth 2.0 connection. See [docs/GOOGLE_SETUP.md](docs/GOOGLE_SETUP.md).

## Architecture in 30 seconds

```
Browser (Nuxt SPA, :3000)
  │  REST/JSON (+ session cookie, CSRF)
  ▼
Django API (:8000) ── Neon PostgreSQL: users, series/episodes/images,
  │                   Drive connections (encrypted tokens), gallery,
  │                   upload records, quota snapshots, sync state
  │  Google APIs (per-member credentials, auto-refresh)
  ▼
Each member's Google Drive: ScreenshotLibrary/ folders hold the bytes
```

Uploads keep their series/episode/tag filing in the archive, but when the
uploader has a connected Drive the bytes land there; the gallery streams
them back through short-lived signed preview URLs. Uploads are **never**
redirected to the other member's Drive — a full Drive is a 507 error.

## Quick start (Docker)

```bash
cp backend/.env.example .env   # then fill in DATABASE_URL + GOOGLE_* (see below)
docker compose up --build
```

- App: http://localhost:3000
- API: http://localhost:8000/api/
- Django admin: http://localhost:8000/admin/

The API image migrates + collects static files on boot and seeds only the
two member accounts (`ANIMEARCHIVE_SEED_DEMO=true` also inserts demo
series/frames — off by default). Set passwords for the seeded users with
`manage.py changepassword haruki` (and `miyu`), or via the admin.

> First time? Do the Google setup below before connecting Drive in the app.

## Local development

Front end (bun; npm works too):

```bash
bun install
bun run dev        # http://localhost:3000
```

Back end (uv; or a plain venv + pip with the same dependencies):

```bash
cd backend
uv sync
uv run python manage.py migrate
uv run python manage.py seed_archive   # members + storage account (demo off by default)
uv run python manage.py runserver      # http://127.0.0.1:8000
```

Settings load `backend/.env` first, then the repo-root `.env` as fallback,
so a root `.env` with `DATABASE_URL` works for both `manage.py` and compose.

Front-end API base (`app/services/api/http.ts`):

- `NUXT_PUBLIC_API_BASE` — browser-reachable API origin
  (default `http://localhost:8000/api`; loopback hosts are aligned to the
  page hostname at runtime so session cookies stay same-site)
- `NUXT_API_BASE` — server-side only (unused in SPA mode, kept for parity)

## Environment

Copy `backend/.env.example` to `.env` and fill in values. The important ones:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Neon Postgres URL (`?sslmode=require`); SQLite used if unset |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | OAuth client (Web application) |
| `GOOGLE_REDIRECT_URI` | Must match the Console registration exactly |
| `GOOGLE_TOKEN_ENCRYPTION_KEY` | Fernet key for tokens at rest (comma-separate to rotate) |
| `GOOGLE_OAUTH_SCOPES` | Defaults to `openid,email,profile,.../drive.file` |
| `GOOGLE_OAUTH_ENVIRONMENT` | `testing` vs `production` (see expiry note below) |
| `MAX_UPLOAD_SIZE_MB` | Upload ceiling (default 50) |
| `CORS_ALLOW_CREDENTIALS` | `true` so the SPA can carry the session cookie |
| `API_REQUIRE_AUTH` | `true` closes the archive API; Drive endpoints always require auth |
| `ANIMEARCHIVE_SEED_DEMO` | `true` also seeds demo series/frames (off by default) |

Never commit a filled `.env` (it is gitignored; `.env.example` is the template).

## Google Drive setup

Full walkthrough in [docs/GOOGLE_SETUP.md](docs/GOOGLE_SETUP.md). Summary:

1. Enable the Drive API; consent screen user type **External**; add only
   `openid`, `email`, `profile`, `https://www.googleapis.com/auth/drive.file`.
2. Web OAuth client with redirect URI
   `http://127.0.0.1:8000/api/auth/google/callback/` registered exactly.
3. Add both members as test users (Testing mode) or publish the app.
   **Testing mode expires Drive refresh tokens after 7 days** — affected
   users simply reconnect; publishing removes the expiry.
4. In the app: **Settings → Account** sign in as yourself, then
   **Google Drive → Connect**. OAuth uses PKCE + server-side state.

## Features

- Home dashboard (featured frame, tallies, newest cuts, series boards, collections)
- Gallery with masonry/grid/compact views, filters, selection, viewer
  (keyboard navigation, zoom, favourite, add-to-collection)
- Anime library + per-series episode reels; collections CRUD
- Favourites and recently-added views
- Upload with drag-and-drop, queue, progress, metadata
  (series/episode/tags/characters) — bytes to the uploader's Drive when connected
- Unified Drive gallery API across both accounts (`/api/drive/files/…`)
  with source-account attribution, pagination, signed previews
- Per-member Drive quota endpoint; upload quota pre-checks and 507 handling
- Global search (Ctrl/Cmd+K)
- Settings: account sign-in, Google Drive connection status/quota, storage
  usage, dark/light themes

The archive API is open by default for this private two-person tool
(`API_REQUIRE_AUTH=true` closes it); all Drive/OAuth endpoints always
require a signed-in member.

## API overview

Archive (existing front-end contract): `/api/anime/` (incl.
`/api/anime/<id>/episodes/`), `/api/screenshots/`, `/api/collections/`,
`/api/search/`, `/api/storage/`.

Google/Drive (new): `GET /api/auth/google/login|callback|status/`,
`POST /api/auth/google/disconnect/`, `GET /api/drive/storage/`,
`POST /api/drive/upload/`, `GET /api/drive/files/` (+ `/{id}/`, `preview/`,
`download/`), plus `POST /api/auth/app-login/`, `GET /api/auth/app-session/`,
`POST /api/auth/app-logout/`. Errors are consistent
`{"code": "...", "message": "..."}` JSON (401 `GOOGLE_REAUTH_REQUIRED`,
507 `STORAGE_QUOTA_EXCEEDED`, 429 `GOOGLE_RATE_LIMITED`, …). Full table in
[docs/GOOGLE_SETUP.md](docs/GOOGLE_SETUP.md#5-endpoints).

## Tests

Backend (Google APIs fully mocked — no credentials needed):

```bash
cd backend
DATABASE_URL=sqlite:///:memory: uv run python manage.py test
```

Front end:

```bash
bun run typecheck
bun run build
```

## Project layout

```
app/            Nuxt front end (pages, components, services/api client)
backend/
  archive/      series/episodes/images/collections API + ingest pipeline
  storage/      storage accounts + per-file locations
  gdrive/       Google OAuth, Drive service, unified gallery, tests
  config/       Django settings + root URLs
docs/           GOOGLE_SETUP.md and direction notes
docker-compose.yml
```
