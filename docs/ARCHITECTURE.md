# ARCHITECTURE — AnimeArchive

Canonical technical reference. `architecture.md` and `workflow.md` at the repo
root remain as terse quick-reference; if they drift, this file wins.

Two things live in this file and they must not be confused:

- **Built** — what exists in the repo today. Front end is real and working
  against mock data; the backend is a bare Django scaffold.
- **Target** — the multi-provider archival system designed on 2026-12-14
  (diagrams in `diagrams/`, feasibility assessment in
  `assessments/2026-12-14-feasibility.md`). Rated 8/10 feasible, **none of it
  built yet**.

## Status at a glance

| Layer | State |
|---|---|
| Nuxt 4 front end | Built — 9 routes, full mock data, no network calls |
| Django backend | Scaffold only — `config/` project, no apps, no models, no DRF |
| Database | Django default SQLite. Neon PostgreSQL agreed, not wired |
| Storage providers | None integrated. B2 and Drive are target |
| Backup subsystem | Designed on paper only |
| Auth | Django's stock `auth` app installed; nothing uses it |

## Stack

### Built

| Concern | Choice |
|---|---|
| Framework | Nuxt 4 (`^4.6.4`), Vue 3 Composition API, `<script setup>` |
| Language | TypeScript 6, `typescript.strict: true` |
| Styling | CSS custom properties + scoped CSS; Tailwind pipeline present via `@nuxtjs/tailwindcss` but the UI is hand-written CSS |
| Icons | `@lucide/vue`, one set, 16px inline / 20px mobile nav |
| Package manager | bun (`bun.lock`); `package-lock.json` is stale/untracked |
| Data | In-memory mock inside `app/services/api/client.ts` |
| Backend | Django 6.1.4 on Python 3.12, managed with uv (`backend/pyproject.toml`) |

### Target

| Concern | Choice | State |
|---|---|---|
| API layer | Django + Django REST Framework | DRF not installed yet |
| Database | Neon PostgreSQL, shared by both users | Not wired |
| Primary storage | Backblaze B2 (S3-compatible API) | Not integrated |
| Imported storage | Google Drive, per-user OAuth | Not integrated |
| Image processing | Pillow — metadata, thumbnails | Not installed |
| Long-running work | Separate background worker | Not created |
| Hosting | Wasmer — flagged as a risk, not validated | Undecided |

Django REST Framework, Pillow and a Postgres driver all appear in the design and
in none of `backend/uv.lock`, which currently pins Django alone.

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

### Built (mock)

```
pages ──► composables (useGallery, useAnimeIndex, useTheme, useSidebar)
  │                    │
  └────────────────────┴──► services/api/client.ts  (ApiClient)
                                  │
                                  ├── mockData.ts      seed constants
                                  └── module-level mutable arrays
```

- **No component touches data directly.** Everything is an `api.*` call, all
  promises (so a network-backed implementation needs no call-site changes).
- **Mock store is module-level and mutable** (`let screenshots/collections/anime`
  at `client.ts:5-7`). Mutations persist for the lifetime of the JS context and
  reset on reload. On the server this state is shared across requests, which is
  fine only because nothing is persisted.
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

### Gaps between the schema and the current UI

The ERD predates a full read of `types.ts` and does not yet carry several fields
the built front end actually renders. These must be resolved before the first
migration, or the gallery breaks on real data:

| Needed by | Field | Status |
|---|---|---|
| `GalleryGrid` masonry | `width`, `height` on the image | **Missing** — masonry ratio math has no source |
| `ImageViewer`, search | `characters[]` | **Missing** — no table, no column |
| Filter bar | `favourite` | **Missing** — no column on `image` |
| Viewer notes, collection pages | `notes` / `description` | **Missing** on both `image` and `collection` |
| Collection detail | `cover_url`, `updated_at` | **Missing** on `collection` |
| Series page | `season` on episode, `description` on anime | **Missing** |
| Every card and plate | `thumb_url` | **Missing** — must either be a column or a derivable `object_key` convention |
| Backup retry (architect §5.3) | attempt count, last error | **Missing** on `backup_job` — "retry failed jobs" is not expressible yet |

`Screenshot.viewedAt` and `Tag` are modelled in the front end; `viewedAt` has no
target column and `Tag` is currently unused by the UI.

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

1. **Visibility.** Can both users see everything, or does each image/collection
   carry private/shared visibility? `collection.visibility` exists; `image` has
   no equivalent. Connect-a-storage-account must not grant the other user access
   by construction.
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
    mockData.ts               17 screenshots, 6 series, 4 collections, storage info
    client.ts                 ApiClient interface + mock implementation
  utils/catalog.ts            catalogue codes, byte/date/dimension formatting
  assets/css/                 tokens.css → tailwind.css → base.css (load order)
backend/
  manage.py
  config/                     settings.py, urls.py, wsgi.py, asgi.py — nothing else
  pyproject.toml              Django 6.1.4 only
  uv.lock
public/                       logo.png, favicon.ico/png, robots.txt
```

Components are auto-imported with `pathPrefix: false`, so the **filename is the
tag** (`GalleryGrid.vue` → `<GalleryGrid />`). Explicit imports inside
components exist for clarity and for relative siblings.

## API surface (`ApiClient`)

Screenshots: `listScreenshots(filters)`, `getScreenshot`, `updateScreenshot`,
`deleteScreenshot`, `toggleFavourite`, `upload`.
Anime/episodes: `listAnime`, `getAnime`, `listEpisodes`.
Collections: `listCollections`, `getCollection`, `createCollection`,
`updateCollection`, `deleteCollection`, `addToCollection`, `removeFromCollection`.
Other: `search(query)`, `getStorageInfo`.

`listScreenshots` filters by `animeId`, `episodeId`, `favourite`, `tag`,
`collectionId`. `search` matches title/scene/tags/characters, series title and
alt title, and collection name; results capped at 20 and typed as
`screenshot | anime | collection | tag`.

This set is the DRF resource list to build against — no endpoint should be
invented that is not already a method here.

## Notable implementation details

- **Masonry** is computed, not CSS-columns: greedy shortest-column placement
  using each item's real height ratio, with a `ResizeObserver` choosing 2 or 3
  columns (`GalleryGrid.vue:99-110`).
- **Catalogue codes** are derived from ids in `utils/catalog.ts` (`AA-001`,
  `AN-01`, `CL-01`, `E01`) — the archive metaphor has one source of truth.
- **Viewer** handles `Escape`, `←/→`, `F`, `+/-`, locks body scroll while open,
  and offers zoom (0.5–3×), favourite toggle, fullscreen, and add-to-collection
  via a filterable combobox (`ImageViewer.vue`).
- **Upload** simulates progress with a `setInterval` ramp to 95% then completes;
  previews are `URL.createObjectURL` object URLs. Nothing is transmitted.
- **`nuxt.config.ts`** performance settings: `experimental.watcher: 'builder'`,
  `buildCache: true`, and `.mimocode`/`dist` ignored. Fonts come from Google
  Fonts via `<link>` preconnect.
- **`runtimeConfig.public.apiBase = '/api'`** is declared but unused by the mock
  client — it exists for the future HTTP implementation.

## Build & deploy

- `bun run dev` / `build` / `generate` / `preview` / `typecheck`.
- Type checking: `bun run typecheck` exists and runs `vue-tsc --noEmit -p
  .nuxt/tsconfig.json` (so `nuxt prepare` must have run, i.e. after install).
- SSR output: `.output/`, run with `bun .output/server/index.mjs` or any Node
  host. `generate` produces a static build.
- Backend: `uv sync` then `uv run python manage.py runserver` in `backend/`;
  `uv run python manage.py migrate` targets SQLite until `DATABASES` changes.
- `Dockerfile` + `.dockerignore` exist at the root and build from the
  `astral-sh/uv` image, but the `CMD` points at `main.py`, which does not exist.
  The image does not run as committed.
- **Two Python projects.** The root `pyproject.toml` declares `animearchive`
  with **no dependencies**; `backend/pyproject.toml` is the one that actually
  holds Django. The root `Dockerfile` builds the empty one and copies `uv.lock`
  from the root. Until these are reconciled, the container and the backend are
  unrelated artefacts.

## Known constraints

- No persistence — every reload restores mock seed data.
- No auth wired; the two members and the uploader mapping
  (`uploadedBy === 'u1' ? 'Haruki' : 'Miyu'`, repeated in home and viewer) are
  hardcoded.
- Search results for screenshots navigate to `/gallery`, not to a specific
  frame; collection results go to `/collections`. No `tag` results are produced.
- `Screenshot.viewedAt` is modelled but unused, and has no target column.
- `settings.vue` storage and data sections are placeholders against mock
  `StorageInfo`; nothing reads a real account.
- Two defects recorded here on 2026-12-12 are now **fixed** — uploaded frames
  resolve their episode against the series' own reels (`client.ts:65-70`), and
  `AppModal` + `SearchCommand` trap Tab and hand focus back to the opener
  (`0bd080f`, `c87995f`).
- No test suite, no CI configuration, no versioned releases. This matters more
  now: checksum verification and restore are exactly the kind of behaviour that
  cannot be trusted without tests.
