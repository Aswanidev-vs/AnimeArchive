# Project Memory

## Discovered durable knowledge

- Restore Google OAuth PKCE by passing the saved verifier into `Flow.from_client_config(..., code_verifier=...)`; mutating the flow after construction can cause `invalid_grant` during token exchange.
- Map Google `invalid_grant` callback failures to a client-actionable 400 that asks for a fresh sign-in; keep raw provider details out of API responses.
- Request canonical Google `userinfo.email` and `userinfo.profile` scopes; Google may return those URLs even when shorthand `email`/`profile` aliases were requested, and strict oauthlib validation rejects that apparent scope change.
- The Upload page uses the local `/api/screenshots/` endpoint for series/episode metadata; Google Drive `/api/drive/upload/` is a separate model and is not interchangeable without a gallery integration decision.
- Keep the upload limit in `MAX_UPLOAD_SIZE_MB` for both local validation and request sizing; default Docker CORS/CSRF origins must include both `localhost:3000` and `127.0.0.1:3000` because the browser treats them as different sites.
- Drive preview URLs must bucket their signed `exp` (not `now + TTL` per response) so identical URLs reach browser caches; pair with a bounded origin disk cache and local derived thumbnails for Drive uploads.
- TanStack Vue Query owns SPA server state; invalidate key prefixes after mutations (`screenshots`, `anime`, `collections`, `storage`, `google`) and bridge `ApiUnreachableError` from `QueryCache.onError` to the global banner because query errors bypass Vue's error handler.
- AniList GraphQL `Page.media(search: ..., type: ANIME, sort: SEARCH_MATCH)` matches English, romaji, native, and alternative titles directly; keep it as suggestions only so the Series Name input still accepts any custom name when AniList is empty or unavailable.
- Metadata is shared via Neon while `MEDIA_ROOT` is per-instance, so serializers must verify local thumbnail/original files exist before emitting their URLs and fall back to signed Drive previews (or empty URLs) when a file lives on another machine.
- Drive uploads seed the preview cache with the converted payload (best-effort) so the first preview hits local disk; keep seeding non-fatal and bounded by the existing cache TTL/size settings.
- AniList `coverImage.extraLarge` URLs are stored on `Anime.cover_url` via upload `coverUrl` and `backfill_anime_covers`; `AnimeCard` resolves missing covers through AniList search as a fallback.
- Archive export JSON imports metadata-only and idempotently (maps export IDs to natural keys, ignores image source URLs, leaves cut media blank); deleting the last cut must prune empty Episode/Anime rows (`remove_image`), with `prune_empty_anime` for legacy orphans.
- Viewer metadata edits use `PATCH /api/screenshots/<id>/` (title, sceneTitle, tags, characters, timecode, notes, plus seriesName/mediaType/season/episodeNumber/coverUrl to move a cut between series/reels), update the displayed cut optimistically, and invalidate screenshot/anime/collection/storage queries so lists/cards refresh. Moving a cut prunes the old empty episode/series inside the same transaction.
- Viewer expanded view is in-app (hides header/toolbar/panel, image fills viewport) and must not call `requestFullscreen` on the page; Esc exits expanded first, then closes the viewer.
