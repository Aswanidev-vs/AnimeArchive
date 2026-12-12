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
- **Alternatives:** npm (`package-lock.json` still present but untracked),
  pnpm, yarn.
- **Why:** faster installs and script startup for a small front-end project.
- **Consequence:** any contributor on npm/pnpm must not re-commit
  `package-lock.json`; `README.md` must stay bun-first.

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
