# ARCHITECTURE — AnimeArchive

Canonical technical reference. `architecture.md` and `workflow.md` at the repo
root remain as terse quick-reference; if they drift, this file wins.

## Stack

| Concern | Choice |
|---|---|
| Framework | Nuxt 4 (`^4.6.4`), Vue 3 Composition API, `<script setup>` |
| Language | TypeScript 6, `typescript.strict: true` |
| Styling | CSS custom properties + scoped CSS; Tailwind pipeline present via `@nuxtjs/tailwindcss` but the UI is hand-written CSS |
| Icons | `@lucide/vue`, one set, 16px inline / 20px mobile nav |
| Package manager | bun (`bun.lock`); `package-lock.json` is stale/untracked |
| Data | In-memory mock inside `app/services/api/client.ts` |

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
public/                       logo.png, favicon.ico/png, robots.txt
```

Components are auto-imported with `pathPrefix: false`, so the **filename is the
tag** (`GalleryGrid.vue` → `<GalleryGrid />`). Explicit imports inside
components exist for clarity and for relative siblings.

## Data flow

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

## Data model

`types.ts` is the contract: `User`, `Anime`, `Episode`, `Tag`, `Screenshot`,
`Collection`, `StorageInfo`, `UploadItem`, `SearchResult`.

- `Screenshot` carries both `thumbUrl` and `originalUrl`, plus `width`/`height`
  (used by masonry ratio math), `uploadedBy`, `uploadedAt`, `viewedAt?`.
- `Collection` holds `screenshotIds[]` — references, not copies.
- `UploadItem` is client-only state (holds a live `File` and an object URL).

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

- `bun run dev` / `build` / `generate` / `preview`.
- Type checking: there is **no `typecheck` script** in `package.json` despite
  `README.md` advertising one. Use `bunx vue-tsc --noEmit` (or add the script).
- SSR output: `.output/`, run with `bun .output/server/index.mjs` or any Node
  host. `generate` produces a static build.

## Known constraints

- No persistence — every reload restores mock seed data.
- No auth; the two members and the uploader mapping
  (`uploadedBy === 'u1' ? 'Haruki' : 'Miyu'`, repeated in home and viewer) are
  hardcoded.
- Search results for screenshots navigate to `/gallery`, not to a specific
  frame; collection results go to `/collections`. No `tag` results are produced.
- `Screenshot.viewedAt` and `Tag` are modelled but unused.
- **Upload silently drops the episode.** `upload.vue` collects
  `metadata.episodeNumber`, but `upload()` in `client.ts` reads
  `metadata.episodeId` (`client.ts:67`), so every uploaded frame gets
  `episodeId: undefined` and never appears in an episode reel on
  `/anime/[id]`. The form's numbered field does not match the id-based model.
- **Dialogs do not trap Tab.** `AppModal` focuses the first control on open and
  closes on Escape; `SearchCommand` handles arrows/Enter/Escape. Neither
  contains focus, so Tab walks into the page behind an open dialog.
- No test suite, no CI configuration, no versioned releases.
