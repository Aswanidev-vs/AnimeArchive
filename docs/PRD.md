# PRD — AnimeArchive

> Reconstructed on 2026-12-12 from `README.md`, `architecture.md`, `workflow.md`
> and the implementation in `app/`. Statements marked _(inferred)_ are read from
> the code rather than stated by the team — correct them if they are wrong.
>
> **Revised 2026-12-14** for a scope change: the project is no longer
> front-end-only. It gains a Django backend, real user accounts, files held in
> each owner's own cloud storage, and a verified backup system. Goals, Non-Goals,
> User Stories and Success Criteria were all updated; the rationale is in
> `DECISIONS.md` (2026-12-14) and the design in `ARCHITECTURE.md`.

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

**Storage ownership is the point.** Neither person's screenshots are handed to a
third party as the price of using the tool: files stay in storage accounts the
two of them already own — one Backblaze B2 account each, plus each person's
existing Google Drive collection to import — and the application keeps only the
metadata needed to find them. One shared database indexes frames that live in two
separate people's storage, so the archive feels unified while ownership stays
separate.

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
- **Never lose a frame.** Every uploaded frame ends up in at least two
  independent places, and a copy counts as a backup only after its checksum has
  been verified — not after an upload reported success.
- **Keep the bytes in accounts we own.** No provider lock-in: an image is a
  catalogue record, not a B2 object key, so storage can move between providers
  without changing what the archive knows about a frame.
- **One gallery across two people's storage.** Search, filter and browse see a
  single archive even though the files sit in two separate sets of credentials.
- **Run at close to zero cost** for two users and modest usage, without relying
  on any allowance staying free forever.

## Non-Goals

- **Public sharing.** No public profiles, share links, embeds, feeds or public
  API. Accessibility is the two accounts' own access to their own storage —
  there is no external audience to design for. Visibility exists only as
  private/shared _between the two members_.
- **Playback.** Video and audio are out of scope; only still images are kept.
- **Social features.** No likes, comments, following or discovery.
- **Public registration or growth.** Two invited accounts, no signup page, no
  roles beyond owner and collaborator, no per-tenant billing. Added
  2026-12-14: login and per-user credentials are now **in** scope (they were
  excluded when the build was front-end only), but the user count is still fixed
  by design, not by invitation limits to be lifted later.
- **A general-purpose drive.** Anime screenshots only. No arbitrary documents,
  no folder trees, no desktop sync client, no file versioning beyond
  point-in-time backup copies.
- **Anime metadata provider.** No MAL/AniList sync, no episode thumbnails, no
  scraped synopses. Series and episodes are entered by hand.
- **Editing images.** No crop, rotate, filter or retouch. Originals are preserved
  as captured; thumbnails are derived copies, not replacements.
- **Native apps.** Web only, mobile-first responsive.

## User Stories / Use Cases

**Capture**
- As Haruki, I drop 20 screenshots onto the upload page, set the series and
  episode per file, tag them, and upload in one pass.
- As Miyu, I add a single frame from a scene I just watched, with a note about
  why it matters.
- As either user, the bytes go straight from my browser to my own storage
  account, so a large batch does not wait on the application server.

**Connect storage** _(added 2026-12-14)_
- As Haruki, I connect my own Backblaze B2 account once. It stays mine — Miyu
  does not gain read access to my bucket because I connected it.
- As Miyu, I authorize Google Drive, pick the folders that already hold my
  screenshots, and see them in the same gallery as new uploads rather than in a
  separate Drive view.
- As either user, when a token or key expires I am told which account needs
  reconnecting, and frames in that account are marked unavailable rather than
  silently disappearing.

**Durability** _(added 2026-12-14)_
- As either user, I can see which frames are verified in two places, and which
  exist in only one.
- As either user, I can restore a frame from its copy and trust that the bytes
  match the original.
- As either user, when a backup fails I can see that it failed, why, and that it
  is being retried — rather than assuming the archive is safe.

**Browse**
- As either user, I open Home and immediately see the latest featured frame,
  archive totals, recent additions, favourite series and recent collections.
- As either user, I switch the gallery between masonry, uniform grid and
  compact to compare frames at different densities.
- As either user, I filter the gallery to one series, one tag, or favourites
  only, and clear those filters in one click.

**Inspect**
- As an anonymous visitor, I can browse the gallery, anime library and shared
  collections, open the viewer and search read-only: no upload, edit, delete,
  favourite or collection actions are shown or accepted without signing in.
  *(added 2026-12-21)*
- As either user, I open a frame in the viewer, arrow through the rest of the
  set, zoom in on detail, favourite it, and add it to a collection without
  leaving the viewer.
- As either user, I browse the anime library, open a series, filter by episode
  reel, and open any frame from there.
- As either user, I create a series by hand, edit its title, alternative
  title, type, description, cover or favourite flag, delete a series with its
  cuts, and add, edit or delete its episodes (deleting an episode leaves its
  cuts unfiled). *(added 2026-12-21)*

**Curate**
- As either user, I create a collection with a name and description, add frames
  to it from the viewer, rename or re-describe it later, and delete it knowing
  the frames stay in the archive.
- As either user, I can mark a collection private so only I see and edit it, or
  keep it shared so both members (and the archive's open readers) can. A
  signed-in import can create private collections; an anonymous import cannot.
  *(added 2026-12-21)*

**Administer**
- As either user, I check storage headroom per account (not one fake total),
  see connection status for each, and switch theme.
- As either user, I open the Admin overview to see archive totals (cuts, series,
  episodes, collections, members), storage headroom, each member's Drive
  connection state and recent uploads, and jump into Django admin for model
  edits. Bulk favourite and bulk tag are available from the gallery selection
  bar. *(added 2026-12-20)*
- As a signed-in staff member, I edit member roles, names and admin access,
  re-queue failed backup jobs and trigger a Drive sync for my own connection
  from the Admin console. *(added 2026-12-21)*
- As a member, I upload cuts with a queue I can reorder by dragging thumbnails
  and prune individually with each thumbnail's remove button. *(added
  2026-12-21)*
- Admin-only surfaces (Admin overview/console, storage info, export/import,
  wipe-all, Django admin links) are hidden from non-staff visitors and require a
  staff account; public API responses never expose Google account emails.
  *(added 2026-12-21)*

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
- A frame whose primary location is deleted can be restored from its copy, and
  the restored file's SHA-256 matches the original's recorded checksum.
  _(added 2026-12-14)_
- Only verified copies count as backed up. An upload that reported success but
  whose duplicate never verified is reported as single-copy, not as safe.
  _(added 2026-12-14)_
- One user's credentials never authorize a read of the other's storage: the
  isolation is enforced in the application, not by convention. _(added
  2026-12-14)_
- No screen depends on a provider's identity. Replacing Backblaze B2 with R2, or
  adding MEGA, requires no component change. _(added 2026-12-14)_
- Uploading N frames produces N archive records and at least N physical
  locations, each traceable to the account that holds it. _(added 2026-12-14)_
- Framework: the backend exposes exactly the operations `ApiClient` already
  declares — no endpoint is invented that the UI does not call. _(added
  2026-12-14)_

## Current Status (2026-12-14)

Front end complete and wired over HTTP to a real DRF backend (apps `archive`
and `storage`): every `ApiClient` method is a real `/api/` endpoint, the
schema carries every field the UI renders (`width`/`height`, `characters`,
`favourite`, `notes`, `thumb_url`, …), storage is phase 1 local disk behind
`ImageLocation` rows, and the database is SQLite locally / Neon via
`DATABASE_URL`. Still target-only: B2/Drive providers, presigned uploads and
the backup worker. Auth is enforced since 2026-12-21: the public API is
read-only (writes require a signed-in member), staff-only surfaces cover the
admin console and archive-wide destructive/data actions, and a signed-in
Django admin remains the back-office.

Previously listed as unfixed, now resolved: uploaded frames keep their episode
(resolved against the series' own reels), and dialogs trap Tab with focus
returned to the opener. Remaining gaps are listed in `ARCHITECTURE.md` → Known
constraints and Open questions. Progress is in `timeline.md`.
