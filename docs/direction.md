# Direction — Night Desk

**Surface:** operate (upload, file, browse, favourite) over look — the frames are the content
**Genre:** portfolio/archive — the smallest unit is a cut (one screenshot from one episode)
**Audience and context:** two collectors (Haruki, Miyu) on desktop and phone, browsing their own saved anime frames in short sessions
**Job in ten seconds:** see a frame worth keeping, open it big, file it under its series and episode — or drop new screenshots in and have them indexed

## Reference

The user supplied a reference image and asked to replicate it. Its read: a floating dark app window on a near-black ground; a full-width header; a slim icon rail; a full-bleed featured frame with its caption in the scrim; a row of tally cards; pill filters; and a masonry wall whose labels sit on the images. That is the direction now — Cutting Desk (warm umber, red pencil, projection gate) is superseded.

## Material

- Exists: 17 screenshot stand-ins (picsum seeds served by the backend seed), 6 series covers, 4 collection covers, the AA logo, real metadata (series, episode, characters, tags, notes, dimensions, dates)
- Missing: real anime screenshots — the seed images are photographs standing in for frames; avatars for the two users
- Route for missing material: let the frame carry the label — scrim, CUT slug, series and episode chip — so any image file reads as a cut; never invent anime artwork
- Never: grey placeholder boxes, stock anime imagery, invented counts beyond the seeded data

## Dial

4 — spend the budget on the featured frame, the overlay labels and the viewer; keep the rail, filters, forms and settings quiet so the archive stays operable daily. The signature gestures (open, favourite, filter, upload) remain conventional; the payoff is that the wall reads as saved cinema rather than cloud files.

## Register

Cue sheet — an archive is a running order of cuts through episodes; borrowed catalogue behaviour supplies consistent metadata rows (series, episode, size, date).

## Engine

Every image is a frame in a wall: framed image first, caption in a scrim on the frame, metadata in a ruled row only in the uniform grid view. The app itself is one floating window — header across its full width, slim rail beneath, content to the right — so the frames, not the chrome, hold the eye.

## Coordinates

- Organizing principle: sequence-as-page — cuts ordered by series, then episode reel, then position
- Structure archetype: full-bleed featured frame over tally cards and a filterable masonry wall; the viewer is a dark booth (frame + timing sheet)
- Type mechanism: Plus Jakarta Sans display for titles and figures, Inter for desk UI, JetBrains Mono restricted to codes, counts and dimensions
- Colour ground: near-black slate window on a darker ground, periwinkle accent; light theme is a soft lavender paper sheet
- Motion: opacity/colour only — a cut between frames, never a slide; reduced motion removes even the cut

## Three concepts

1. Catalogue contact sheet alone — rejected: collapses into a generic card grid
2. **Chosen: the Night Desk** — reference-shaped window, featured frame, tally cards, pill filters and overlay-label masonry; familiar enough to operate immediately, distinctive enough to feel like a screening wall
3. Broadcast programme listings — rejected: invents a transmission schedule the archive doesn't have

Swap test: replacing AnimeArchive with a generic photo cloud breaks the CUT slugs, the series/episode chips and the series-ordered filters — the structure encodes episode sequence, which a file drive does not have.

## Five lines

- **Product:** a private vault where two people upload anime screenshots as cuts, filed by series and episode, and screen them again
- **Character:** nocturnal, precise, quietly electric
- **World:** a dark viewing window after hours, periwinkle light on the frames
- **Moments:** the full-bleed featured frame on Home; the overlay-label masonry wall; the viewer booth
- **Signature:** scrim captions on every frame, with a CUT slug and an episode chip burnt into the image

## Palette

| Token | Value | Role |
| --- | --- | --- |
| `--bg` | #07080c | ground behind the floating window |
| `--surface` | #10131b | window and panels |
| `--elevated` | #171b26 | controls, cards, menus |
| `--text` | #f4f6fb | primary ink |
| `--text-muted` | #98a1b5 | secondary labels (≥4.5:1 on every surface) |
| `--accent` | #a3adff | periwinkle text/icon role |
| `--accent-fill` | #5866e0 | primary action fill (white ink 4.78:1) |
| `--line` | rgba(243,246,255,.09) | hairlines |

Light theme: soft lavender paper — bg #e9ecf5, surface #ffffff, ink #171b28, accent #4655c8, fill #5462de. Full values live in `tokens.css`.

## Type

- Display: Plus Jakarta Sans 700/800, tight tracking — feature title, page and section titles, tallies
- Text: Inter 400/500/600 — desk UI, captions, descriptions
- Figures and codes: JetBrains Mono tabular — CUT slugs, counts, dimensions, keyboard hints only

## Not this

- A beige production desk with red pencil annotations (the superseded Cutting Desk pass)
- Olive catalogue plates, or soft pink rounded studio chrome (earlier passes)
- Glow cards, gradient buttons, lift-on-hover and centred hero stacks

## Assumptions

- Seeded picsum images stand in for real screenshots until real frames are uploaded; framing is built for any image file
- Two members (Haruki, Miyu) with no login — the API is open and management is the Django admin
- Scripts, tests, Docker and CI use Bun only; the Django `backend/` is the API the surface talks to
