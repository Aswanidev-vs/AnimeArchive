# PRD — AnimeArchive

> Reconstructed on 2026-12-12 from `README.md`, `architecture.md`, `workflow.md`
> and the implementation in `app/`. Statements marked _(inferred)_ are read from
> the code rather than stated by the team — correct them if they are wrong.

## Overview

AnimeArchive is a private, two-person archive for anime screenshots. It is not a
media player or a public gallery: it is a catalogue. Each frame is captured,
given metadata (series, episode, scene, characters, tags, a note), and kept so
that it can be found again years later.

The product reads as a physical archive: catalogue numbers on every plate,
ruled index rows instead of cards, monospaced metadata, and a dark "screening
room" default with a light "light table" alternative.

Two people keep it — Haruki (owner) and Miyu (collaborator). Every frame records
who added it.

## Goals

- **Find an old frame fast.** Search across titles, scenes, characters, tags and
  collections from any screen (Ctrl/Cmd+K), plus filter by series, tag and
  favourite in the gallery.
- **Keep metadata while it is fresh.** Upload in bulk with drag-and-drop, set
  series / episode / tags per file before it lands in the archive.
- **Curate without moving anything.** Collections are shelves that reference
  frames; deleting a shelf never deletes a frame.
- **Make the archive pleasant to browse.** Featured frame, counters, recently
  added, favourite series, recent collections on the home dashboard; three
  gallery densities; a full viewer with zoom and keyboard control.
- **Stay replaceable at the data boundary.** All reads and writes go through one
  `ApiClient` interface so a real backend can replace the mock without touching
  components.

## Non-Goals

- **Public sharing.** No public profiles, share links, embeds or feeds. The
  archive is private by design _(inferred: no auth, no visibility model)_.
- **Playback.** Video and audio are out of scope; only still images are kept.
- **Social features.** No likes, comments, following or discovery.
- **Multi-tenant accounts.** Exactly two fixed members; no registration, login
  or per-user permissions in the current build.
- **Anime metadata provider.** No MAL/AniList sync, no episode thumbnails, no
  scraped synopses. Series and episodes are entered by hand.
- **Editing images.** No crop, rotate, filter or retouch. Originals are preserved
  as captured.
- **Native apps.** Web only, mobile-first responsive.

## User Stories / Use Cases

**Capture**
- As Haruki, I drop 20 screenshots onto the upload page, set the series and
  episode per file, tag them, and upload in one pass. (The episode field is
  collected but not yet persisted — see **Current Status**.)
- As Miyu, I add a single frame from a scene I just watched, with a note about
  why it matters.

**Browse**
- As either user, I open Home and immediately see the latest featured frame,
  archive totals, recent additions, favourite series and recent collections.
- As either user, I switch the gallery between masonry, uniform grid and
  compact to compare frames at different densities.
- As either user, I filter the gallery to one series, one tag, or favourites
  only, and clear those filters in one click.

**Inspect**
- As either user, I open a frame in the viewer, arrow through the rest of the
  set, zoom in on detail, favourite it, and add it to a collection without
  leaving the viewer.
- As either user, I browse the anime library, open a series, filter by episode
  reel, and open any frame from there.

**Curate**
- As either user, I create a collection with a name and description, add frames
  to it from the viewer, rename or re-describe it later, and delete it knowing
  the frames stay in the archive.

**Administer**
- As either user, I check storage headroom (total, per-volume) and switch theme.

## Success Criteria

- A frame captured in 2025 can be found again from a single search box using
  only a character name or a tag.
- Every archived record carries a catalogue code (`AA-`, `AN-`, `CL-`) — frame
  plates, series cards, collection shelves, the viewer and search results — and
  every browsing page states its total count, so the archive reads as indexed
  rather than as a feed. Recently added (fixed at twelve), Upload and Settings
  show no total by design.
- Swapping the mock API for a real backend requires changes to
  `app/services/api/client.ts` only — no component edits.
- The primary flows are keyboard-operable — search (Ctrl/Cmd+K, arrows, Enter),
  viewer paging, zoom, favourite, and Escape to dismiss every dialog. Focus is
  **not** trapped inside dialogs yet: Tab can reach the page behind an open
  modal or search palette (see `ARCHITECTURE.md` → Known constraints).
- Dark and light themes are driven by tokens only; no component hardcodes a
  colour outside `tokens.css` _(inferred: verified in shared CSS, not audited
  exhaustively)_.
- Mobile (≤767px) is a first-class layout: bottom nav, single-column grids,
  full-width viewer panel.

## Current Status (2026-12-12)

Front-end complete against mock data. No persistence, no auth, no real upload
transport. Two defects are known and unfixed: uploaded frames lose their episode
selection, and dialogs do not trap Tab focus. Both are written up in
`ARCHITECTURE.md` → Known constraints; progress is in `timeline.md`.
