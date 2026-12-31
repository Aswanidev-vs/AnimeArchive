# DECISIONS — AnimeArchive

Append-only. Significant technical/architectural choices only. Newest at the
bottom. Entries below were recorded on 2026-12-12 when this log was created;
the decisions themselves predate it.

## 2026-12-12 — Nuxt 4 as the application framework

- **Decision:** Build on Nuxt 4 with the `app/` source directory, file-based
  routing, Vue 3 Composition API and strict TypeScript.
- **Alternatives:** Plain Vue + Vite, Astro, SvelteKit, Next.js.
- **Why:** file-based routes map cleanly onto the archive's page set, SSR/static
  generation come free, and the `app/` convention keeps components, composables
  and pages in one predictable tree. Nuxt's auto-imports remove most wiring
  boilerplate for a two-person project.

## 2026-12-12 — Mock-first API boundary behind a single `ApiClient` interface

- **Decision:** All data access goes through `app/services/api/client.ts`, which
  exposes an `ApiClient` interface implemented against in-memory mock data.
  Components never import `mockData.ts`.
- **Alternatives:** Wire a real backend first; call `$fetch` directly in pages;
  adopt a data-fetching layer (Vue Query/Nuxt `useAsyncData`) immediately.
- **Why:** the UI could be built and reviewed end-to-end before any server
  existed, and swapping in a Go/Python backend becomes an edit to one file.
  Every method is a `Promise`, so call sites are already async-correct.
- **Consequence:** mutations live in module-level arrays and vanish on reload;
  server-side module state is shared across requests. Acceptable only while
  nothing is persisted.

## 2026-12-12 — TypeScript interfaces in `types.ts` as the backend contract

- **Decision:** `User`, `Anime`, `Episode`, `Tag`, `Screenshot`, `Collection`,
  `StorageInfo`, `UploadItem`, `SearchResult` are defined once and are treated
  as the contract any future backend must satisfy.
- **Alternatives:** derive types from a schema (Zod/OpenAPI), or let the mock
  implementation define types implicitly.
- **Why:** keeps the replacement target explicit and reviewable, with no
  runtime dependency while the shape is still settling.
- **Consequence:** no runtime validation at the boundary yet — worth revisiting
  when a real HTTP client lands.

## 2026-12-12 — Component-local state and composables, no global store

- **Decision:** state lives in component refs, shared where needed through
  composables (`useGallery`, `useAnimeIndex`, `useTheme`, `useSidebar`). No
  Pinia/Vuex.
- **Alternatives:** Pinia from day one; one monolithic archive store.
- **Why:** for a two-user archive the only genuinely shared state is the series
  index (cached and deduplicated in `useAnimeIndex`) and UI preferences. A store
  would add ceremony without removing a real problem.
- **Consequence:** pages refetch on mount; acceptable at this data volume.

## 2026-12-12 — CSS custom properties over a Tailwind theme

- **Decision:** the design system lives in `tokens.css` as CSS variables (dark in
  `:root`, light under `[data-theme='light']`), with hand-written scoped CSS in
  components. Tailwind is installed but not used for layout or theming.
- **Alternatives:** a full Tailwind theme config; a CSS-in-JS runtime; SCSS
  variables.
- **Why:** runtime theme switching needs variables, not build-time tokens, and
  the design direction ("Sakura & Twilight": organic radii, ruled index rows,
  monospaced metadata) is easier to express in authored CSS than in utility
  classes.
- **Consequence:** Tailwind's pipeline is dead weight today — either adopt it for
  utilities deliberately or drop the module.

## 2026-12-12 — Computed masonry instead of CSS columns

- **Decision:** `GalleryGrid` distributes items into N column buckets with
  greedy shortest-column placement using each item's real aspect ratio, with a
  `ResizeObserver` choosing 2 or 3 columns.
- **Alternatives:** CSS `column-count`, a masonry library, uniform grid only.
- **Why:** CSS columns reorder items column-first, which breaks "newest first"
  reading order; a library was unnecessary for one layout. The computed version
  keeps DOM order meaningful and columns visually even.
- **Consequence:** column assignment is JS work on every item-list change — fine
  at archive scale, revisit past a few thousand frames.

## 2026-12-12 — Dark as the default theme

- **Decision:** dark is the default ("the screening room"), light is cosmetic
  ("the light table"). Both are first-class token sets.
- **Alternatives:** light default, or follow `prefers-color-scheme`.
- **Why:** screenshots read better against a dark surround; it suits the private
  archive mood. Preference is persisted to `localStorage['aa-theme']`.
- **Consequence:** first paint is dark regardless of OS preference — deliberate,
  but worth re-checking if the audience broadens.

## 2026-12-12 — bun as the package manager and runner

- **Decision:** `bun install` / `bun run <script>`; `bun.lock` is the lockfile.
- **Alternatives:** npm, pnpm, yarn.
- **Why:** faster installs and script startup for a small front-end project.
- **Consequence:** any contributor on another package manager must not
  re-commit `package-lock.json`; `package-lock.json` is ignored and
  `README.md` stays Bun-first.

## 2026-12-12 — Dependency `overrides` for security bumps

- **Decision:** transitive versions are pinned via `package.json` `overrides`
  (`tar`, `glob`, `cross-spawn`, `minimatch`, `ws`, `node-forge`, `terser`).
- **Alternatives:** wait for upstream releases; vendor patches.
- **Why:** dependabot kept surfacing advisory bumps for packages we do not
  depend on directly; overriding forced the patched versions immediately.
- **Consequence:** overrides must be reviewed and removed as upstreams catch up,
  or they silently pin stale packages.

## 2026-12-12 — Build performance settings in `nuxt.config.ts`

- **Decision:** `experimental.watcher: 'builder'`, `experimental.buildCache:
  true`, and explicit `ignore` of `.mimocode`/`dist`.
- **Alternatives:** Nuxt defaults; manual dev-server tuning.
- **Why:** cold start dropped to roughly 5s and hot updates stopped rescanning
  editor/tooling directories inside the project root.
- **Consequence:** `ignore` must be extended if other tool directories appear,
  otherwise watcher performance regresses quietly.

## 2026-12-14 — Django + DRF for the backend, uv for Python dependencies

- **Decision:** the API is Django with Django REST Framework, Python 3.12,
  dependencies managed by uv and locked in `backend/uv.lock`.
- **Alternatives:** FastAPI, Flask, a Node/Nitro server route in the Nuxt app, a
  Go service (the earlier `architecture.md` mentioned Go/Python).
- **Why:** the workload is ordinary CRUD over relational metadata plus auth and
  permissions — the part Django is strongest at. The built-in auth, admin and
  migration tooling means less code for a two-person team, and DRF gives the
  serializer/viewset layer the `ApiClient` contract already resembles.
- **Status:** Django + uv scaffolded (`d8af028`, `backend/config/`). **DRF is not
  installed** — `backend/uv.lock` pins Django alone. No apps or models exist.
- **Consequence:** choosing Django also chooses its `auth_user` table, which
  collides with the `user` table in the target schema — see open question 2 in
  `ARCHITECTURE.md`.

## 2026-12-14 — Neon PostgreSQL as the shared metadata store

- **Decision:** both users share one Neon PostgreSQL database for image
  metadata, image locations, storage accounts, collections and backup jobs.
- **Alternatives:** SQLite in a shared volume, a second managed Postgres
  (Supabase, Railway), keeping metadata in Backblaze B2 object keys.
- **Why:** two users writing concurrently from two machines need one authoritative
  relational store; serverless Postgres keeps the ops burden near zero at this
  scale, and the relations (image ↔ location ↔ backup job) are genuinely
  relational rather than document-shaped.
- **Status:** accepted, **not wired**. `backend/config/settings.py:75-80` still
  points at SQLite.
- **Consequence:** the database becomes the single point of failure for the
  archive's discoverability — if Neon is lost the bytes survive but the index
  does not. Postgres dumps belong in the backup plan alongside the images.

## 2026-12-14 — A logical image is separate from its physical locations

- **Decision:** `image` is the archive's identity and holds no bytes and no
  provider object ID. Each physical copy is an `image_location` row pointing at a
  `storage_account` and an `object_key`. See
  `diagrams/logical-image-vs-locations.jpeg`.
- **Alternatives:** store B2 object keys directly on the image row; duplicate the
  image row per provider; treat Drive file IDs as the primary identity.
- **Why:** the same frame has to be able to live in B2 (primary), Drive
  (imported) and the other user's B2 (backup) at once. Keeping identity in
  `image` means collections, tags and search keep working when a copy moves,
  fails or is deleted, and "is this backed up?" becomes a query over locations
  rather than a remembered flag.
- **Status:** accepted, **not built**.
- **Consequence:** every read path needs a location join and a rule for picking
  which location to serve. That rule does not exist yet.

## 2026-12-14 — Provider-agnostic storage adapter interface

- **Decision:** one interface (`upload`, `download`, `delete`, `list`,
  `get_metadata`) with provider-specific adapters behind it. Authentication lives
  inside the adapter; a storage manager resolves `storage_account` → adapter and
  is the only code that reads `credentials_reference`.
- **Alternatives:** hardcode B2 (production S3 SDK) first and generalise later;
  one fat client with `if provider ==` branches; adopt a third-party storage
  abstraction library.
- **Why:** MEGA, R2 and Dropbox are explicitly foreseeable additions, and B2 and
  Drive differ in nearly every respect (S3 signatures vs OAuth refresh, key vs
  file ID). One narrow interface absorbs that difference at a single seam.
- **Status:** accepted, **not built**. No provider is integrated.
- **Consequence:** the cost is designing against two providers before either
  works; the mitigation is that only the interface is fixed up front, adapters
  come one at a time.

## 2026-12-14 — Backup is a separate, verification-gated subsystem

- **Decision:** backup is its own subsystem, not a flag set during upload.
  `backup_job` records (image, source location, destination account); a durable
  background worker runs and retries it; the destination object is checksum-
  verified against `image.checksum_sha256`; the copy is marked verified only
  after that passes; restores are tested periodically.
- **Alternatives:** replicate during upload in the same request; trust a
  successful upload's HTTP status as proof of a backup; treat the second user's
  account as a mirror without verification.
- **Why:** upload success proves a write returned, not that a recoverable copy
  exists. The feasibility assessment rates backup reliability *high* difficulty
  and calls it out as the biggest gap between "upload works" and "the archive is
  safe" — verify-then-trust is the only way to know.
- **Status:** accepted, **not built**. `backup_job` also lacks an attempt count
  and last-error column, so "retry failed jobs" is not yet expressible in the
  schema.
- **Consequence:** durability depends on the worker process staying alive, which
  makes the hosting choice in open question 3 a correctness concern, not just a
  cost one.

## 2026-12-14 — Phased rollout: B2 before Drive, extra providers last

- **Decision:** build in this order — (1) Django auth, Neon, the core models and
  a real gallery read; (2) B2 with presigned direct uploads, Pillow thumbnails
  and checksum verification; (3) Drive OAuth and import; (4) backup and restore;
  (5) further providers only after 1–4 are stable.
- **Alternatives:** all providers in parallel; Drive first because the existing
  screenshot collections already live there; build the full abstraction before
  the first upload.
- **Why:** Drive is the highest-risk integration (per-user OAuth, scope
  restrictions, verification requirements) and the extra providers are pure
  optionality. B2 delivers a working archive soonest, and backup only becomes
  meaningful once there are two accounts to reconcile — which is why it follows
  Drive rather than preceding it.
- **Status:** accepted as the build order; phase 1 not started.
- **Consequence:** the first usable version will not contain the existing Drive
  collection, so importing it is a deliberate later milestone rather than part of
  "done".

## 2026-12-14 — Phase 1 backend built with local storage behind the location seam

- **Decision:** ship the DRF backend now (`archive` + `storage` apps) with all
  `ApiClient` methods as real `/api/` endpoints, storing bytes on local disk
  (`MEDIA_ROOT`) behind `ImageLocation` rows. Pillow derives thumbnails,
  dimensions and sha256 on upload. B2/Drive adapters and the backup worker
  stay future phases; the broken root `Dockerfile` was replaced by
  `Dockerfile.backend` / `Dockerfile.frontend` + `docker-compose.yml`.
- **Alternatives:** wait until B2 could be integrated before shipping any
  backend; presigned direct uploads from day one.
- **Why:** the image/location split means the local-disk adapter can be swapped
  for B2 without touching call sites, and a working end-to-end slice now
  de-risks the schema (every UI-rendered field — width/height, characters JSON,
  favourite, notes/description, cover_url, thumb, season, backup
  attempts/last_error — is modelled).
- **Consequence:** "is this backed up?" is queryable but nothing runs backups
  yet; local disk is a single point of failure until a provider lands.

## 2026-12-14 — Open-by-default API, Django admin as the management surface

- **Decision:** no auth on the API by default (`API_REQUIRE_AUTH` env, default
  false). Data is managed through Django admin (`/admin/`); uploads default to
  the owner profile as sender.
- **Alternatives:** session/JWT auth for the two members before exposing the API.
- **Why:** the archive is a private two-person tool; auth ceremony buys nothing
  at this audience size, and admin already covers CRUD management.
- **Consequence:** the API must not be exposed to the public internet without
  setting `API_REQUIRE_AUTH=true`.

## 2026-12-14 — mockData removal and seed relocation to the backend

- **Decision:** delete the front-end `mockData.ts`; the same demo content now
  lives in `backend/archive/demo_data.py`, applied by
  `manage.py seed_archive` (opt out with `ANIMEARCHIVE_SEED_DEMO=false`).
  `client.ts` was rewritten as the HTTP implementation over `http.ts` (ofetch,
  `NUXT_API_BASE` server-side / `NUXT_PUBLIC_API_BASE` browser-side), same
  interface.
- **Alternatives:** keep front-end fixtures and swap only the client; duplicate
  seed content in both places.
- **Why:** one seed source of truth, and the database — not a JS module — is
  now the state the UI renders.
- **Consequence:** a fresh clone needs `migrate` + `seed_archive` before the
  gallery has content; the Docker backend entrypoint does both.

## 2026-12-20 — Admin stays hybrid: Django admin back-office + read-only in-app overview

- **Decision:** Django admin (`/admin/`) stays the write surface for the
  archive, storage and API-token models — the Drive bookkeeping models stay
  read-only there — and the Nuxt app gains a single read-only Admin overview
  page (`/admin`) backed by `GET /api/admin/overview/`: archive counts, storage
  headroom, each member's Drive connection state, recent uploads, and Drive
  sync / backup status only when rows exist. Missing bulk workflows (favourite,
  tag) are added to the gallery selection bar rather than to a new panel. The
  page deep-links into Django admin for edits.
- **Alternatives:** a full admin section in the Nuxt app re-implementing CRUD
  for every model; stock Django admin only; a third-party admin theme (Unfold /
  django-admin-interface).
- **Why:** both members are admins and day-to-day management already lives in the
  archive UI (upload, metadata edits, collections, bulk delete, export/import,
  tokens, wipe); Django admin already covers generic model CRUD, filters and
  inlines for the ~19 registered models after #42, so rebuilding those forms in
  the SPA would double maintenance for little gain, and an admin theme is purely
  cosmetic. What the archive lacked was an at-a-glance overview and two bulk
  actions — not more forms.
- **Consequence:** two surfaces stay live (archive UI + Django admin), joined by
  deep links from the overview page. Backup / sync cards stay hidden until a
  worker creates rows. Deferred parts of #43 (collection visibility policy,
  in-app series/episode CRUD, backup console, member management UI) are tracked
  in #70 and revisited when a third role appears, `API_REQUIRE_AUTH=true` lands,
  or the backup worker exists.

## 2026-12-21 — Fail-closed secrets, capability-signed media and ownerless anonymous writes

- **Decision:** `DJANGO_SECRET_KEY` is required and validated at startup (no
  committed fallback; `change-me*`, `django-insecure-*` and blank values raise
  `ImproperlyConfigured`); Drive preview signatures require an explicit,
  unexpired `exp` and use a v2 salt with the legacy `TimestampSigner` branch
  removed; local `/media/` files are served only through signed, expiring
  `/media/<path>?exp=...&sig=...` links with `Cache-Control: private` and the
  Drive preview cache moved outside `MEDIA_ROOT` (`backend/drive-cache`,
  Compose `/app/data/drive-cache`); an origin/CSRF middleware rejects
  cross-origin anonymous browser mutations on `/api/`; and anonymous archive
  writes no longer inherit the owner profile or Drive — `default_uploader()` is
  removed, anonymous uploads/covers/imports stay local and ownerless, and Drive
  uploads require the signed-in member's own connection (#55–#59).
- **Alternatives:** keeping a dev default secret behind `DEBUG`; gating
  `/media/` on the session cookie (breaks cross-origin `<img>` loads and the
  SPA's anonymous viewing); keeping the open-API posture with no origin gate.
- **Why:** the archive API is open by default for two members, so the browser
  is a realistic network-reachable client and capability URLs signed with a
  source-known key were forgeable. Signed media URLs keep anonymous `<img>` loads
  working without cookies, private cache headers stop shared caches retaining
  private frames, and removing `default_uploader()` closes the path where an
  anonymous upload landed in the owner's personal Drive under an
  attacker-chosen series name.
- **Consequence:** one required env var (`DJANGO_SECRET_KEY`) — rotating it
  invalidates sessions, CSRF tokens, OAuth nonce cookies (≤ 30 min) and all
  previously minted preview/media URLs; existing deployments should delete any
  legacy `MEDIA_ROOT/drive-cache` directory (the prefix is refused by `/media/`
  regardless); uploads only go to Drive when a member is signed in, otherwise
  they stay on local disk with `uploaded_by` unset.

## 2026-12-21 — Collection visibility is owner-only for private shelves

- **Decision:** `collection.visibility` is enforced in the API. `shared`
  collections are visible to both members and to the archive's open anonymous
  readers; `private` collections are visible and editable only by their
  signed-in owner — every other requester gets a 404, and private shelves are
  excluded from the list, `collectionId` screenshot filters, search, export and
  the admin overview count. Creating or switching a shelf to private requires a
  signed-in owner (anonymous requests get a 400); an ownerless shared shelf is
  claimed by the member who makes it private; a member cannot make someone
  else's shared shelf private. Import keeps private collections for a signed-in
  importer, downgrades anonymous private rows to shared with a warning, and
  never matches hidden private shelves by name. The collections UI gains a
  Shared/Private selector (Private disabled with a sign-in hint for anonymous
  users) and Private badges on cards and the detail header.
- **Alternatives:** treat visibility as a display label only; make private
  collections visible to any signed-in member; add per-image visibility too.
- **Why:** PRD non-goals already scoped visibility to private/shared between
  the two members, so a collection is the right boundary; owner-only is the
  least surprising reading of "private" and requires no roles beyond the two
  fixed accounts. Leaving `image` shared keeps search/gallery behavior simple —
  cuts in a private shelf are still archive cuts, only the shelf's name,
  membership and cover are hidden.
- **Consequence:** anonymous requests cannot own collections, so private
  shelves always have an owner (ownerless collections from the open API or
  Django admin stay shared or invisible if legacy rows are private). Other
  deferred #70 items (in-app series/episode CRUD, backup/sync console, member
  management UI) remain open.

## 2026-12-21 — In-app series/episode CRUD, admin console actions and member management (#70)

- **Decision:** finish the remaining #70 deferrals in the archive itself.
  `AnimeViewSet`/`EpisodeViewSet` become writable (`AnimeWriteSerializer`,
  `EpisodeWriteSerializer`): series create/edit covers title, alt title, media
  type, description, cover URL or a cut as cover, favourite; titles are unique
  case-insensitively; deleting a series removes its cuts through `remove_image`
  (Drive + local bytes) and deleting an episode keeps its cuts unfiled
  (`Image.episode` SET_NULL). `(anime, season, number)` is validated on the
  `number` field, and an episode cannot move to another series. The admin
  overview gains recent Drive-sync rows and backup-job rows; new staff-only
  endpoints (`IsAuthenticated` + `IsAdminUser`) handle member edits
  (`GET /api/admin/members/`, `PATCH /api/admin/members/<public_id>/` —
  role, display name, staff access, with last-owner, own-staff and last-staff
  guards), backup re-queue (`POST /api/admin/backups/requeue/`, failed jobs
  only, optional `ids`) and a Drive sync trigger
  (`POST /api/admin/drive/sync/`, the calling member's own connection via
  `gdrive.services.sync_connection`). The library gets a New-series modal, the
  series page gets edit/delete plus an episode management panel, and the
  `/admin` page gets a member edit modal, backup job list with re-queue
  buttons and a Drive sync console.
- **Alternatives:** leave series/episode edits and member management in Django
  admin only; leave admin mutations open to anonymous requests like the rest
  of the API; build the backup worker before exposing a console.
- **Why:** these were the last workflows that still forced a member to switch
  to Django admin for routine curation (renaming a series, fixing a reel,
  changing a cover or role). The console actions build on the existing
  `sync_connection` service and the Django admin re-queue logic rather than a
  new worker, and staff gating keeps those mutations deliberate while the
  read-only overview stays open like the rest of the archive API.
- **Consequence:** deleting a series is destructive (its cuts and Drive/local
  bytes go with it) and the UI confirms it before calling; re-queued backup
  jobs still wait for the future worker to run them. No DB migration ships;
  episodes serialize `airDate`.

## 2026-12-21 â€” Public read-only API, staff-only admin surfaces and email-free responses

- **Decision:** stop letting anonymous visitors act. `REST_FRAMEWORK`'s default
  permission becomes `IsAuthenticatedOrReadOnly` (or `IsAuthenticated` when
  `API_REQUIRE_AUTH=true`): GET reads of cuts, series, episodes, shared
  collections, tags and search stay public, while every write (upload, PATCH,
  DELETE, favourite/bulk actions, series/episode/collection CRUD, import)
  requires a signed-in member via session or API token. Staff-only
  `IsAuthenticated` + `IsAdminUser` now also covers `GET /api/admin/overview/`,
  `/api/storage/`, `/api/export/`, `/api/import/` and the wipe action
  (`ImageViewSet.get_permissions`). `AppSessionView`/`AppLoginView` return
  `isStaff`, and the SPA adds a `useAuth()` composable: anonymous visitors get a
  read-only viewer/gallery/library (`editable`/`selectable` off, favourite,
  edit, delete, collection and upload controls hidden; `/upload` shows a
  sign-in prompt), while the Admin nav entry and `/admin` page require staff
  (non-staff get a gate and the overview query stays disabled). Email exposure
  is removed end to end: `archive.labels` derives public labels from
  display name/username (`<name>'s Drive` for storage volumes and backup
  destinations); `googleEmail` is gone from the admin overview and OAuth status,
  `google_email` from the quota serializer and Drive gallery
  `source_google_email` removed; new Drive storage accounts are labelled
  without emails (reusing existing accounts by `credentials_reference`/owner)
  and the quota dict no longer carries `google_email`.
- **Alternatives:** flip `API_REQUIRE_AUTH=true` for everything (breaks public
  read-only viewing the product still wants); leave the API open and only hide
  UI controls (security by obscurity â€” anyone can curl the API); keep emails
  but mask them in CSS/UI only (they still leak in JSON).
- **Why:** the Wasmer-hosted site is reachable by anyone, so the UI must not be
  the only gate; read-only browsing is still desired for sharing the archive,
  and the existing member/staff roles already express "curator" vs "admin".
  Emails had leaked through the public admin overview, storage summary, Drive
  gallery and quota/status payloads, and labels derived from `google_email`
  were persisted into storage-account rows.
- **Consequence:** existing tests that intentionally created anonymous content
  were rewritten around the auth gate (anonymous reads stay public; anonymous
  writes get 401/403; legacy ownerless shared collections remain claimable on
  privatise). Front-end controls are hidden, not just disabled, and the API
  re-checks every permission. `API_REQUIRE_AUTH=true` still closes reads if a
  fully private deployment is wanted.

## 2026-12-23 — Full Bun toolchain migration (issue #104)

- **Decision:** Bun 1.5.0 is the single JavaScript/TypeScript package manager,
  script runner, test runner and build/runtime tool: `package.json` pins
  `packageManager: "bun@1.5.0"`, `bun.lock` is the only tracked lockfile,
  `bun test` replaces Vitest (`app/services/episode-titles.test.ts` imports
  `bun:test`; `vitest.config.ts` and the `vitest` dependency are gone),
  `Dockerfile.frontend` uses `oven/bun:1.5.0-alpine` for build and runtime,
  and `.github/workflows/deploy-web.yml` installs/generates with
  `oven-sh/setup-bun@v2`, caches `~/.bun/install/cache`, and runs
  `bun install --frozen-lockfile`.
- **Alternatives:** keep Vitest under Bun, keep npm/Node in Docker/CI, or add a
  second lockfile/toolchain for deployment.
- **Why:** one toolchain avoids `bun.lock` / `package-lock.json` drift and
  removes the split between local `bun run` usage and npm/Node CI/Docker
  builds.
- **Consequence:** `package-lock.json` is removed and gitignored; Docker copies
  `package.json`, `bun.lock` and `patches/` before `bun install` so the
  `patchedDependencies` patch applies; the Django API stays Python + `uv`.

## 2026-12-31 — Active sessions verify auth and can be revoked (issue #136)

- **Decision:** `list_active_sessions` (`api_access/sessions.py`) checks every
  row against Django's own auth criteria (`_auth_user_backend` in
  `AUTHENTICATION_BACKENDS`, `_auth_user_hash` matching
  `user.get_session_auth_hash()`) and deletes rows that can no longer
  authenticate; expired rows are pruned on sign-in and on every list.
  `DELETE /api/auth/app-sessions/` signs out all other sessions of the caller,
  and `DELETE /api/auth/app-sessions/<opaque-id>/` signs out one (the caller's
  own id answers 400 `CURRENT_SESSION`, unknown or foreign ids 404; the real
  session key never leaves the server). `AppChangePasswordView` revokes the
  caller's other sessions right after `update_session_auth_hash`, so a password
  change stops other devices from showing up as active. Settings' Active
  sessions card gained a per-row Sign out and a "Sign out other sessions"
  action.
- **Alternatives:** keep listing raw `django_session` rows and leave cleanup to
  `clearsessions`; or only hide stale rows instead of deleting them.
- **Why:** every sign-in from a browser that had dropped its cookie
  (Safari/iOS ITP, private windows, switching `localhost`/`127.0.0.1`) left a
  valid orphan row listed for up to 14 days; a password change only refreshed
  the caller's session hash, so other rows stayed listed while unable to
  authenticate; and there was no way to end another session from the UI.
- **Consequence:** the Wasmer cross-site cookie constraint stays as-is
  (`SESSION_COOKIE_SAMESITE=None` + `SESSION_COOKIE_SECURE=true` in
  `backend/app.yaml`, documented in the README) — Safari/iOS users may still
  sign in again after cookie loss, but orphan rows are revocable and expire on
  schedule. Pre-tracking rows without device metadata keep the existing
  hide-until-backfill behaviour (they remain valid credentials until used);
  revoke-others deletes them too.
