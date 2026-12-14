# AnimeArchive

![AnimeArchive logo](./logo.png)

A premium, private, collaborative anime screenshot archive built with Nuxt 4.

Preserve the moments. Organise the memories. Revisit the frames.

## Stack

- Nuxt 4 (Vue 3 Composition API, TypeScript)
- Tailwind CSS
- Lucide icons (`@lucide/vue`)
- Django 6 + Django REST Framework backend (`backend/`), Pillow on upload
- SQLite locally; Neon PostgreSQL via `DATABASE_URL` when set

## Getting started

Scripts use bun, but npm works too (`npm install`, `npm run dev`).

Front end:

```bash
bun install
bun run dev
```

Open http://localhost:3000.

Backend (separate terminal):

```bash
cd backend
uv sync
uv run python manage.py migrate
uv run python manage.py seed_archive
uv run python manage.py runserver
```

The API is served at http://localhost:8000/api/ and the Django admin
(management surface — the API itself is open by default) at
http://localhost:8000/admin/.

Front-end API base env vars (see `app/services/api/http.ts`):

- `NUXT_API_BASE` — server-side (SSR) address of the API, e.g.
  `http://api:8000/api` under Docker Compose
- `NUXT_PUBLIC_API_BASE` — browser-reachable address, e.g.
  `http://127.0.0.1:8000/api` (the default)

Docker:

```bash
docker compose up --build
```

This builds `Dockerfile.backend` (migrate + seed + gunicorn) and
`Dockerfile.frontend`, serving the app on http://localhost:3000.

## Scripts

- `bun run dev` — development server
- `bun run build` — production build
- `bun run preview` — preview production build
- `bun run typecheck` — TypeScript check

## Features

- Home dashboard with featured moment, stats, recent uploads, favourites, collections
- Gallery with masonry/grid/compact views, filters, selection, image viewer
- Anime library and per-anime archive with episode browsing
- Collections (create, edit, delete)
- Favourites and recently added views
- Upload with drag-and-drop, queue, progress, metadata
- Global search (Ctrl/Cmd+K)
- Settings with storage usage
- Dark (default) and light themes
