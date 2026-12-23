# ARCHITECTURE — AnimeArchive

Canonical technical reference. The terse root quick-references that once
shadowed this file (`architecture.md`, `workflow.md`) were removed once the
backend landed; this file is the only architecture record.

Two things live in this file and they must not be confused:

- **Built** — what exists in the repo today. The Nuxt front end is wired over
  HTTP to a real Django REST Framework backend (`archive` + `storage` apps);
  phase 1 stores bytes on local disk behind `ImageLocation` rows.
- **Target** — the multi-provider archival system designed on 2026-12-14
  (diagrams in `diagrams/`, feasibility assessment in
  `assessments/2026-12-14-feasibility.md`). Rated 8/10 feasible. The phase 1
  backend now exists; B2/Drive providers, presigned uploads and the background
  worker remain target-only.

## Status at a glance

| Layer | State |
|---|---|
| Nuxt 4 front end | Built — 10 routes, data over HTTP via `services/api/http.ts` + `client.ts` |
| Django backend | Built — DRF apps `archive` (Profile, Anime, Episode, Tag, Image, Collection + through models) and `storage` (StorageAccount, ImageLocation, BackupJob) |
| Database | SQLite locally; Neon PostgreSQL via `DATABASE_URL` (dj-database-url + psycopg) |
| Storage providers | Phase 1: local disk (`MEDIA_ROOT`) behind `ImageLocation` rows. B2 and Drive are target |
| Backup subsystem | `BackupJob` model built (attempts/last_error included); worker still target |
| Auth | Public read-only by default (`IsAuthenticatedOrReadOnly`; `API_REQUIRE_AUTH=true` closes reads behind sign-in): anyone can browse cuts, series, shared collections, search and signed media, while every write needs a signed-in member (session or API token). Staff-only (`IsAuthenticated` + `IsAdminUser`): `/api/admin/overview/`, the admin console actions (`backend/archive/admin_console.py`), `/api/storage/`, export/import and the wipe action. The SPA gates the same controls via `useAuth()` (anonymous visitors get read-only viewing, non-staff get a staff-only gate on `/admin`). Responses never include email addresses (members use display name/username, Drives use `<name>'s Drive`). `DJANGO_SECRET_KEY` is required (no fallback) and signs sessions, CSRF and all capability URLs |

## Stack

### Built

| Concern | Choice |
|---|---|
| Framework | Nuxt 4 (`^4.6.4`), Vue 3 Composition API, `<script setup>` |
| Language | TypeScript 6, `typescript.strict: true` |
| Styling | CSS custom properties + scoped CSS; Tailwind pipeline present via `@nuxtjs/tailwindcss` but the UI is hand-written CSS |
| Icons | `@lucide/vue`, one set, 16px inline / 20px mobile nav |
| Package manager | Bun 1.5.0 (`packageManager` pinned), `bun.lock`; `bun test` runs the test suite |
| Data | HTTP via `app/services/api/http.ts` (ofetch) + `client.ts`; server/public base split via `NUXT_API_BASE` / `NUXT_PUBLIC_API_BASE` |
| Backend | Django 6.1.4 + DRF 3.18 on Python 3.12, managed with uv (`backend/pyproject.toml`), with Pillow, dj-database-url + psycopg, django-cors-headers, gunicorn |
| Storage (phase 1) | Local disk under `MEDIA_ROOT` behind `ImageLocation` rows; Pillow derives thumbnails, dimensions and sha256 on upload |

### Target

| Concern | Choice | State |
|---|---|---|
| API layer | Django + Django REST Framework | Built (phase 1) |
| Database | Neon PostgreSQL, shared by both users | Wired via `DATABASE_URL`; SQLite locally |
| Primary storage | Backblaze B2 (S3-compatible API) | Not integrated — local disk is the phase 1 backend |
| Imported storage | Google Drive, per-user OAuth | Not integrated |
| Image processing | Pillow — metadata, thumbnails | Built — runs on upload |
| Long-running work | Separate background worker | Not created |
| Hosting | Wasmer — flagged as a risk, not validated | Undecided; Docker Compose provided |

DRF, Pillow, dj-database-url + psycopg, django-cors-headers and gunicorn are
installed and locked in `backend/uv.lock` alongside Django.

## System architecture (target)

![Target system architecture: two users, the AnimeArchive application, per-user cloud accounts and a shared Neon database](diagrams/system-architecture.png)

Four layers, deliberately separable:

1. **Clients** — the two users, each with their own cloud accounts.
2. **Application** — Nuxt 4 serves the gallery; Django REST Framework serves the
   API; a background worker owns everything long-running. Three cross-cutting
   services sit alongside: storage manager, authentication & permissions, and
   image processing (Pillow).
3. **Per-user cloud accounts** — each user's own B2 bucket and Drive folder,
   reached only through that user's credentials. Backup/recovery runs across
   accounts rather than inside one.
4. **Shared Neon database** — image metadata, image locations, backup jobs and
   storage accounts. The only state both users fully share.

The point of the split is that **no layer trusts another's object identity**.
The database never holds a provider's file ID as an image's identity; it holds
locations that point at providers.

## Data flow

### Built (HTTP)

```
pages ──► composables (useGallery, useAnimeIndex, useTheme, useSidebar)
  │                    │
  └────────────────────┴──► services/api/client.ts  (ApiClient, HTTP impl)
                                  │
                                  ├── services/api/http.ts  (ofetch; server/public base)
                                  └── /api/*  DRF -> SQLite / Neon, local-disk media
```

- **No component touches data directly.** Everything is an `api.*` call, all
  promises (so a network-backed implementation needs no call-site changes).
- **`http.ts` splits the base by environment**: SSR uses `NUXT_API_BASE`
  (private/compose address), the browser uses `NUXT_PUBLIC_API_BASE`. One code
  path, two dialects of the same origin.
- **Seed data now lives in the backend** (`backend/archive/demo_data.py`,
  applied by `manage.py seed_archive`; opt out with
  `ANIMEARCHIVE_SEED_DEMO=false`). The front-end `mockData.ts` was deleted.
- **`useAnimeIndex`** is a module-scoped cache of the series list with a
  deduplicating promise, so cards and the viewer resolve a series title without
  each refetching or hardcoding a name map.
- **`useGallery`** owns gallery state: items, loading, view mode, selection Set,
  filters, and the load/toggle actions.
- **Cross-component events** use a DOM event on `window` (`aa:open-search`) for
  the header → search dialog path; everything else is props/emits.

### Target (HTTP)

```
browser ──► Nuxt 4 ──► /api/* ──► DRF ──► Neon (metadata only)
                        │            │
                        │            └──► storage manager ──► B2 / Drive
                        │
                        └──► presigned URL ◄── browser uploads bytes directly
```

Three rules that follow from the design:

- **Bytes never transit Django.** Uploads are direct browser → B2 via presigned
  URLs; Drive files are read provider-side. Django only orchestrates.
- **The database stores no image bytes and no foreign object IDs as identity.**
  It stores `image` rows plus `image_location` rows.
- **Any operation longer than a request is a job.** Backup, checksum
  verification and thumbnail backfill run in the worker, recorded in
  `backup_job`, retried from there.

## Data model

### Built — front end contract

`app/services/api/types.ts` is the contract: `User`, `Anime`, `Episode`, `Tag`,
`Screenshot`, `Collection`, `StorageInfo`, `UploadItem`, `SearchResult`.

- `Screenshot` carries both `thumbUrl` and `originalUrl`, plus `width`/`height`
  (used by masonry ratio math), `uploadedBy`, `uploadedAt`, `viewedAt?`.
- `Collection` holds `screenshotIds[]` — references, not copies.
- `UploadItem` is client-only state (holds a live `File` and an object URL).

### Target — relational schema

![Relational schema: eleven tables centred on IMAGE with IMAGE_LOCATION, the collection/image joins, and BACKUP_JOB](diagrams/erd.png)

Eleven tables. `IMAGE` is the logical record; `IMAGE_LOCATION` is where the bytes
actually are.

| Table | Holds | Notes |
|---|---|---|
| `user` | id, username, email (unique), password_hash, created_at | Overlaps Django's `auth_user` — pick one, don't migrate both (see open questions) |
| `anime` | id, title, alternative_title, cover_url, created_at | Manual entry; no external metadata provider |
| `episode` | id, anime_id, episode_number, title, air_date | Belongs to one anime |
| `image` | id, uploaded_by, anime_id, episode_id, title, checksum_sha256, mime_type, file_size, upload_status, created_at | The logical frame. No bytes, no provider ID |
| `image_location` | id, image_id, storage_account_id, object_key, location_type, verification_status, last_verified_at | One row per physical copy |
| `storage_account` | id, owner_id, provider, account_label, connection_status, credentials_reference, connected_at | `credentials_reference` is a pointer to a secret store, never a credential |
| `collection` | id, owner_id, name, visibility, created_at | `visibility` is the ACL hook |
| `collection_image` | collection_id, image_id, added_at | Composite PK. Join, not ownership |
| `tag` | id, created_by, name | Shared vocabulary |
| `image_tag` | image_id, tag_id | Composite PK |
| `backup_job` | id, image_id, source_location_id, destination_account_id, checksum_sha256, status, created_at, completed_at | The unit of durability work |

### The logical image / physical location split

![One logical image row fanning out to two image locations, one on Backblaze B2 and one on Google Drive](diagrams/logical-image-vs-locations.jpeg)

This is the load-bearing decision of the whole design, and it is what makes
provider independence real rather than aspirational:

- An `image` row is what the gallery, search and collections reference. Its id
  is stable forever, no matter where the bytes live.
- An `image_location` row is one physical copy in one account. The same image
  can exist in B2 (primary), in the same user's Drive (imported) and in the
  other user's B2 (backup) — three locations, one archive entry.
- Consequence: adding MEGA, R2 or Dropbox later is a new `provider` value and a
  new adapter, not a migration.
- Consequence: "is this frame backed up?" is a query over locations, not a
  remembered boolean.

### Gaps between the schema and the current UI — resolved in phase 1

The ERD predated a full read of `types.ts`. The phase 1 migration now carries
every field the built front end renders (verified against
`backend/archive/models.py` and `backend/storage/models.py`):

| Needed by | Field | Status |
|---|---|---|
| `GalleryGrid` masonry | `width`, `height` on the image | Built — read by Pillow on upload |
| `ImageViewer`, search | `characters[]` | Built — JSON list on `Image` |
| Filter bar | `favourite` | Built — boolean on `Image` (and `Anime`) |
| Viewer notes, collection pages | `notes` / `description` | Built on `Image`, `Collection` and `Anime` |
| Collection detail | `cover_url`, `updated_at` | Built on `Collection` |
| Series page | `season` on episode, `description` on anime | Built |
| Every card and plate | `thumb_url` | Built — column plus Pillow-generated thumbnail file |
| Backup retry (architect §5.3) | attempt count, last error | Built — `attempts` / `last_error` on `BackupJob` |

`Screenshot.viewedAt` is modelled in the front end and now has a `viewed_at`
column on `Image`. `Tag` has a real table and read-only endpoint; the UI still
does not surface tags.

Note the naming split: the front-end `Screenshot` (with `originalUrl` /
`thumbUrl`) is the backend `Image` model, whose bytes live in `ImageLocation`
rows under `MEDIA_ROOT` for phase 1.

## Storage abstraction (target)

One interface, provider-specific adapters behind it:

```
upload / download / delete / list / get_metadata
```

Rules:

- Every adapter owns its own authentication. A B2 adapter knows S3 signatures; a
  Drive adapter knows OAuth refresh. Nothing above the interface knows either.
- The storage manager resolves `storage_account` → adapter, and is the only
  component that reads `credentials_reference`.
- Provider object keys are never surfaced above the manager. Callers deal in
  `image` ids and `image_location` rows.

This is the contract the front end already implies: `StorageInfo` is
provider-shaped, and the settings screen shows connected volumes — both become
reads over `storage_account` + `image_location` instead of mock constants.

## Backup subsystem (target)

Backup is a first-class subsystem, not a flag on upload. **Upload success does
not imply a backup exists** — the assessment rates backup reliability as the
hardest problem after Drive OAuth, and that matches the schema: a `backup_job`
only counts as done after the destination object's checksum is verified.

Required behaviour:

1. Enqueue a job per (image, source location, destination account).
2. Durable worker picks it up; failures retry.
3. Verify the destination against `image.checksum_sha256`.
4. Mark the location verified **only after** verification passes.
5. Record status transitions on the job, not just the outcome.
6. Restore is tested periodically — an unverified backup is not a backup.

Open policy question: Google Drive's data-use terms must be reviewed before
replicating Drive-sourced content to another provider.

## Open questions

Recorded because the design depends on the answers and they are not yet decided.

1. **Visibility (resolved 2026-12-21).** `collection.visibility` is enforced by
   the API: `shared` collections are visible to both members and anonymous
   readers, while `private` ones are visible only to their signed-in owner
   (404 for everyone else, and excluded from list, `collectionId` filters,
   search, export and the admin count). Creating or switching to private
   requires an authenticated owner; an ownerless shared shelf is claimed by the
   member who makes it private. `image` still has no visibility — cuts remain
   shared. Connect-a-storage-account must not grant the other user access by
   construction.
2. **Identity of `user`.** The ERD defines a `user` table that duplicates
   Django's `auth_user`. Either make it the `AUTH_USER_MODEL` or drop it and use
   `auth_user` for `uploaded_by` / `owner_id`.
3. **Wasmer viability.** Django + Postgres connectivity + a separate worker on
   Wasmer is unvalidated. Rated 6/10. Containerisation exists (`Dockerfile`), so
   any container host remains an escape hatch.
4. **Thumbnails.** Stored as a second `image_location`, or as a derived key
   convention alongside the original? Affects count and the `location_type`
   vocabulary.
5. **Free-tier limits.** Near-zero-cost operation is rated 6/10 — B2 egress, B2
   API call minimums, Neon storage and Drive quotas all need measuring against
   real usage before the budget claim is trusted.

## Presentation system

- **Tokens** (`assets/css/tokens.css`): dark is `:root`, light is
  `[data-theme='light']`. Surfaces, text roles, accent (`#ff758f` twilight
  rose), semantic colours, lines, five radii, three shadows, type families,
  four motion durations, one easing curve, z-index layers.
- **Base** (`assets/css/base.css`): reset, primitives (`.btn`, `.field`,
  `.panel`, `.chip`, `.tag`, `.code`, `.page-head`, `.section-head`), page
  transition, `prefers-reduced-motion` kill-switch, scrollbar styling.
- **Theme switching**: `useTheme` writes `data-theme` on `<html>` and persists to
  `localStorage['aa-theme']`; dark is the default and `color-scheme` follows.
- **Type roles**: Plus Jakarta Sans for display/UI, JetBrains Mono for all
  metadata and numbers, all figures `tabular-nums`.

## Directory map

```
app/
  app.vue                     root; theme init on mount
  layouts/default.vue         shell: sidebar + header + content + mobile nav + search
  pages/
    index.vue                 home dashboard
    gallery.vue               filterable gallery + viewer
    recent.vue                last 12 uploads, newest first
    favourites.vue            favourite frames only
    collections.vue           collection grid + create/edit/delete modals
    upload.vue                dropzone, queue, per-file metadata
    settings.vue              profile, appearance, storage, data (placeholder)
    admin/index.vue           read-only Admin overview (counts, storage, members,
                              recent uploads, Django admin deep links)
    anime/index.vue           series library with local search
    anime/[id].vue            series detail + episode reels + frames
  components/
    app/                      AppSidebar, AppHeader, AppHeaderMobile
    gallery/                  GalleryGrid, GalleryImageCard, FilterBar, EmptyState
    viewer/                   ImageViewer
    anime/                    AnimeCard
    collections/              CollectionCard
    search/                   SearchCommand
    ui/                       AppModal, ConfirmationDialog, PageHeader, LoadingSkeleton, ThemeSwitcher
    MobileNav.vue
  composables/                useTheme, useSidebar, useGallery, useAnimeIndex
  services/api/
    types.ts                  domain interfaces (the contract)
    http.ts                   ofetch wrapper; server/public base split
    client.ts                 ApiClient interface + HTTP implementation
  utils/catalog.ts            catalogue codes, byte/date/dimension formatting
  assets/css/                 tokens.css → tailwind.css → base.css (load order)
backend/
  manage.py
  config/                     settings.py, urls.py, wsgi.py, asgi.py
  archive/                    Profile, Anime, Episode, Tag, Image, Collection + through
                              models; DRF viewsets/serializers; ingest.py (Pillow);
                              demo_data.py + `seed_archive` management command
  storage/                    StorageAccount, ImageLocation, BackupJob models
  pyproject.toml              Django 6.1.4 + DRF, Pillow, dj-database-url/psycopg, gunicorn
  uv.lock
Dockerfile.backend            migrate + seed + gunicorn
Dockerfile.frontend           Bun build + runtime (`oven/bun:1.5.0-alpine`) of the Nuxt app
docker-compose.yml            api + web services (see Build & deploy)
public/                       logo.png, favicon.ico/png, robots.txt
```

Components are auto-imported with `pathPrefix: false`, so the **filename is the
tag** (`GalleryGrid.vue` → `<GalleryGrid />`). Explicit imports inside
components exist for clarity and for relative siblings.

## API surface (`ApiClient`)

Screenshots: `listScreenshots(filters)`, `getScreenshot`, `updateScreenshot`,
`deleteScreenshot`, `toggleFavourite`, `upload`, `bulkDeleteScreenshots`,
`bulkFavouriteScreenshots`, `bulkTagScreenshots`, `wipeArchive`.
Anime/episodes: `listAnime`, `getAnime`, `createAnime`, `updateAnime`,
`deleteAnime`, `listEpisodes`, `createEpisode`, `updateEpisode`, `deleteEpisode`.
Collections: `listCollections`, `getCollection`, `createCollection`,
`updateCollection`, `deleteCollection`, `addToCollection`, `removeFromCollection`.
Other: `search(query)`, `getStorageInfo`, `adminOverview`, `updateAdminMember`,
`requeueBackups`, `triggerDriveSync`, `exportArchive`,
`importArchive`, `listApiTokens`, `createApiToken`, `revokeApiToken`,
`appSession`, `appLogin`, `appLogout`, `appChangePassword`, `googleStatus`,
`googleLoginUrl`, `googleDisconnect`, `driveStorage`.

`listScreenshots` filters by `animeId`, `episodeId`, `favourite`, `tag`,
`collectionId`. `search` matches title/scene/tags/characters, series title and
alt title, and collection name; results capped at 20 and typed as
`screenshot | anime | collection | tag`.

Every method above is a real endpoint under `/api/` in the DRF backend
(screenshots CRUD + upload + `toggle_favourite` + bulk `bulk_delete` /
`bulk_favourite` / `bulk_tag` + `wipe`, anime + `episodes` action, episodes,
collections + `add_image`/`remove_image`, tags, search, storage, admin overview,
export/import, auth + tokens, Drive).
`client.ts` is the HTTP implementation of the same interface, over `http.ts`
(ofetch, server/public base split via `NUXT_API_BASE` / `NUXT_PUBLIC_API_BASE`) —
no endpoint is invented that is not already a method here.

## Notable implementation details

- **Masonry** is computed, not CSS-columns: greedy shortest-column placement
  using each item's real height ratio, with a `ResizeObserver` choosing 2 or 3
  columns (`GalleryGrid.vue:99-110`).
- **Catalogue codes** are derived from ids in `utils/catalog.ts` (`AA-001`,
  `AN-01`, `CL-01`, `E01`) — the archive metaphor has one source of truth.
- **Viewer** handles `Escape`, `←/→`, `F`, `+/-`, locks body scroll while open,
  and offers zoom (0.5–3×), favourite toggle, fullscreen, and add-to-collection
  via a filterable combobox (`ImageViewer.vue`).
- **Upload** posts the file to the API (`POST /api/screenshots/`) with real
  XHR progress; previews are `URL.createObjectURL` object URLs until the server
  responds. Pillow derives the thumbnail, dimensions and sha256 server-side.
- **`nuxt.config.ts`** performance settings: `experimental.watcher: 'builder'`,
  `buildCache: true`, and `.mimocode`/`dist` ignored. Fonts come from Google
  Fonts via `<link>` preconnect.
- **`runtimeConfig` API bases**: `apiBase` (server, from `NUXT_API_BASE`) and
  `public.apiBase` (browser, from `NUXT_PUBLIC_API_BASE`, default
  `http://localhost:8000/api`) are read by `http.ts`, which picks per environment.
  Loopback bases are aligned to the page hostname so session cookies stay
  same-site; locally `GOOGLE_REDIRECT_URI` must use that same hostname
  (`localhost`) or the signed browser-nonce cookie is not sent to the callback,
  while `FRONTEND_URL` must match too or the callback redirects to a different
  site without the signed-in session (guarded by `gdrive.W001` and
  `GOOGLE_LOOPBACK_HOST_MISMATCH`; an empty `GOOGLE_REDIRECT_URI` falls back to
  the localhost default consistently across services and the guard).

## Build & deploy

- `bun run dev` / `build` / `generate` / `preview` / `typecheck` / `test`.
- Type checking: `bun run typecheck` exists and runs `vue-tsc --noEmit -p
  .nuxt/tsconfig.json` (so `nuxt prepare` must have run, i.e. after install).
- SSR output: `.output/`, run with `bun .output/server/index.mjs`. `generate`
  produces a static build.
- Backend: in `backend/`, `uv sync`; `uv run python manage.py migrate`;
  `uv run python manage.py seed_archive` (idempotent demo seed; opt out with
  `ANIMEARCHIVE_SEED_DEMO=false`); `uv run python manage.py runserver`. The
  database is SQLite locally and Neon via `DATABASE_URL` when set.
- Docker: `docker compose up --build` runs `Dockerfile.backend`
  (migrate + seed + gunicorn on :8000) and `Dockerfile.frontend` (Bun
  `bun install --frozen-lockfile` + Nuxt build, then `bun .output/server/index.mjs`
  on :3000), with `NUXT_API_BASE=http://api:8000/api` for SSR and
  `NUXT_PUBLIC_API_BASE` for the browser. The old broken root `Dockerfile`
  (built the empty root project, ran nonexistent `main.py`) was deleted, along
  with that empty root `pyproject.toml`; `backend/pyproject.toml` is the only
  Python project and the one the Docker image builds.

## Known constraints

- Persistence is real (database + local-disk media), but phase 1 storage is a
  single local disk behind `ImageLocation` rows — B2/Drive adapters and the
  backup worker are still target, so `BackupJob` rows have no runner yet (the
  in-app admin console can list and re-queue them, and trigger Drive syncs via
  `gdrive.services.sync_connection`).
- Access control is now enforced on the API, not just the UI. Anonymous
  requests are read-only (`IsAuthenticatedOrReadOnly`): GETs on screenshots,
  anime, episodes, shared collections, tags and search stay public, but every
  mutation (upload, PATCH/DELETE, favourite/bulk actions, series/episode and
  collection CRUD, import) requires a signed-in member. Staff-only
  (`IsAuthenticated` + `IsAdminUser`) surfaces are `GET /api/admin/overview/`,
  the admin console actions in `backend/archive/admin_console.py`, `/api/storage/`,
  `/api/export/`, `/api/import/` and `POST /api/screenshots/wipe/`. Public API
  payloads never contain email addresses: `archive.labels` names members by
  display name/username and Drives as `<name>'s Drive`, and `google_email` /
  `source_google_email` were removed from the storage, Drive-gallery, OAuth
  status/quota and admin-overview responses. Anonymous cross-origin browser
  mutations are still rejected by `api_access.middleware.ApiOriginGuardMiddleware`
  (untrusted `Origin`/`Referer`, or a `csrftoken` cookie not echoed in
  `X-CSRFToken`), and signed-in session requests keep DRF's CSRF check.
  `DJANGO_SECRET_KEY` is required — placeholders fail startup — and signs local
  media (`/media/<path>?exp=...&sig=...`, private cache headers), Drive
  previews (`exp` + `sig` required, v2 salt) and sessions. The Drive preview
  cache lives outside `MEDIA_ROOT` (`backend/drive-cache`; Compose
  `/app/data/drive-cache`). The
  front-end display mapping (`uploadedBy === 'u1' ? 'Haruki' : 'Miyu'`, in the
  viewer and home) is still hardcoded, fed by seeded `Profile.public_id` values.
- Search results for screenshots navigate to `/gallery`, not to a specific
  frame; collection results go to `/collections`. No `tag` results are produced.
- `Screenshot.viewedAt` is modelled but unused, and has no target column.
- `settings.vue` storage reads go to the real `/api/storage/` endpoint, but it
  reports the phase 1 local-disk `StorageAccount`; no cloud account is connected.
- Two defects recorded here on 2026-12-12 are now **fixed** — uploaded frames
  resolve their episode against the series' own reels (`client.ts:65-70`), and
  `AppModal` + `SearchCommand` trap Tab and hand focus back to the opener
  (`0bd080f`, `c87995f`).
- Test coverage is limited to `bun test` (`app/services/episode-titles.test.ts`);
  there is no end-to-end suite and there are no versioned releases. This matters
  more now: checksum verification and restore are exactly the kind of behaviour
  that cannot be trusted without broader tests.
