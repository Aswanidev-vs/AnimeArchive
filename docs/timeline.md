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
