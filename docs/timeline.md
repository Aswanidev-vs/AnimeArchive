# Timeline — AnimeArchive

Append-only, newest at the bottom. Retrofitted on 2026-12-12: this log starts
from the point documentation was introduced, so earlier work is not backfilled.

## 2026-12-12

- Retrofitted a `docs/` folder onto an existing, undocumented project.
- Created `PRD.md` by reading the README plus the implemented screens (reconstructed, not team-authored — assumptions are marked _inferred_).
- Created `ARCHITECTURE.md` as the canonical technical reference; the root `architecture.md` and `workflow.md` are kept as terse quick-reference and are now subordinate to it.
- Created `DECISIONS.md` with the choices already baked into the codebase (Nuxt 4, mock-first `ApiClient`, no store, CSS tokens over Tailwind, computed masonry, dark default, bun, dependency overrides, build perf settings).
- No `CHANGELOG.md` yet — the project has no versions or releases.
- Found two documentation/code mismatches while writing: `README.md` advertises `bun run typecheck` but `package.json` defines no such script (`vue-tsc` is installed as a devDependency), and `runtimeConfig.public.apiBase` is declared but unused by the mock client. Neither was fixed in this session.
- PR review (CodeAnt on #28) caught a third mismatch we had introduced ourselves: the success criterion claimed "every screen shows a catalogue code and a frame count". Corrected after verifying the pages — codes are on every record (frame plate, series card, collection shelf, viewer, search result), but Upload and Settings carry no total, and Recently added uses static "last twelve" wording.
- Review of #28 actually held three items, not one: two were inline file comments, which `gh pr view --comments` does not return (only issue comments), so the first pass addressed just the nitpicks summary. Also corrected the keyboard criterion — dialogs dismiss with Escape but do not trap Tab — and reclassified the third item as a **defect, not a doc error**: `upload.vue` collects `metadata.episodeNumber` while `client.ts:67` reads `metadata.episodeId`, so every uploaded frame loses its episode. Both defects are now listed in `ARCHITECTURE.md` → Known constraints and left unfixed, to keep this PR markdown-only.

## 2026-12-14

- Received a technical feasibility assessment plus three diagrams covering the move from a front-end-only build to a real storage-backed archive. Filed the assessment as `docs/assessments/2026-12-14-feasibility.md` and the diagrams as `docs/diagrams/` (`erd.png`, `system-architecture.png`, `logical-image-vs-locations.jpeg`) — descriptive names so `ARCHITECTURE.md` can embed them.
- Folded the assessment into the canonical docs rather than leaving it as a competing architecture reference, per the docs convention of not keeping parallel files.
- `ARCHITECTURE.md` rewritten around an explicit **Built vs Target** split: the front end is real, the backend is a bare scaffold, and everything else is design. Added the target system architecture, the eleven-table relational schema, the logical-image/physical-location split, the storage adapter contract, the backup subsystem, and a list of open questions the design depends on.
- `DECISIONS.md` gained six ADRs (Django/DRF + uv, Neon PostgreSQL, image-vs-location split, provider-agnostic storage adapter, verification-gated backup, phased rollout). Each carries a **Status** line — most are "accepted, not built" — so the log does not imply more is done than is.
- `PRD.md` revised for the scope change: login and per-user credentials moved from Non-Goals into scope (still two fixed accounts, no public signup), storage ownership became the framing paragraph, two non-goals added (no general-purpose drive, no public registration), plus Connect-storage and Durability user stories and five new success criteria centred on restore-with-matching-checksum and credential isolation.
- **Blocking finding:** the schema cannot be migrated yet — it is missing fields the built UI already renders (`width`/`height` for masonry, `characters`, `favourite`, `notes`/`description`, `thumb_url`, `collection.cover_url`), and `backup_job` has no attempt count or error column, so the "retry failed jobs" requirement is not expressible. Tabled in `ARCHITECTURE.md` → Gaps.
- Corrected three stale claims found while reading the code: `bun run typecheck` now exists in `package.json`; the upload-episode defect is fixed (`a70ea7a`, episode now resolved against the series' own reels); and dialog Tab-trapping landed (`0bd080f` trap, `c87995f` focus return). PRD and ARCHITECTURE no longer describe these as open defects.
- Noted two unreconciled Python projects: root `pyproject.toml` declares no dependencies while `backend/pyproject.toml` holds Django, and the root `Dockerfile` builds the empty one with a `CMD` pointing at a `main.py` that does not exist. The container does not run as committed. Left unfixed — out of scope for a docs pass.
- Feasibility assessment rates the project 8/10 overall, with Google Drive OAuth, backup reliability and Wasmer deployment as the three highest-risk items. Wasmer remains undecided; the Dockerfile means any container host stays available.
