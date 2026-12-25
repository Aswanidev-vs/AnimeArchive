import {
  fetchAniListMediaById,
  fetchWithRetry,
  normalizeSeriesQuery,
  searchAnimeSeries,
} from './anilist'

export interface EpisodeTitleContext {
  anilistId?: number | null
  malId?: number | null
  seriesName?: string
  /** Archive season; partitions caches (MAL entries are per-season). */
  season?: number | null
}

export type EpisodeTitleSource = 'jikan' | 'jikan-title-search' | 'anilist' | 'tvmaze'

export interface ResolvedEpisodeTitle {
  title: string
  source: EpisodeTitleSource
}

export interface JikanEpisode {
  /** In the Jikan episodes list `mal_id` is the episode number. */
  mal_id: number
  title: string
}

const JIKAN_BASE = 'https://api.jikan.moe/v4'
const JIKAN_MIN_INTERVAL_MS = 400
const JIKAN_PAGE_SIZE = 100
const JIKAN_MAX_PAGES = 50
const LIST_CACHE_LIMIT = 50
/** Hard cap per upstream request so a dead host cannot stall the lookup. */
const REQUEST_TIMEOUT_MS = 8000

function cleanText(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const trimmed = value.trim()
  return trimmed || null
}

function normalizeTitleKey(value: string): string {
  return value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '')
}

/**
 * Parse an AniList streaming-episode title such as
 * "Episode 1 - To You, 2,000 Years in the Future (1)".
 * Returns null when no leading episode number can be read — never guess.
 */
export function parseStreamingEpisodeTitle(
  raw: unknown,
): { episodeNumber: number; title: string } | null {
  const text = cleanText(raw)?.replace(/\s+/g, ' ')
  if (!text) return null
  const match =
    text.match(/^episode\s+([\d,]+)\s*(?:[-–—:]\s*)?(.*)$/i) ??
    text.match(/^([\d,]+)\s*[-–—:]\s*(.+)$/)
  if (!match) return null
  const rawNumber = match[1]
  if (!rawNumber) return null
  const episodeNumber = Number(rawNumber.replace(/,/g, ''))
  // Crunchyroll-style part markers ("… (1)") are not part of the title.
  const title = (match[2] ?? '').trim().replace(/\s*\(\d+\)$/, '')
  if (!Number.isInteger(episodeNumber) || episodeNumber < 1 || !title) return null
  return { episodeNumber, title }
}

export function findStreamingEpisodeTitle(
  titles: readonly string[],
  episodeNumber: number,
): string | null {
  for (const raw of titles) {
    const parsed = parseStreamingEpisodeTitle(raw)
    if (parsed && parsed.episodeNumber === episodeNumber) return parsed.title
  }
  return null
}

/** Exact-number pick from a Jikan episode list (5 must never match 15/50). */
export function pickJikanEpisodeTitle(
  episodes: readonly JikanEpisode[],
  episodeNumber: number,
): string | null {
  const hit = episodes.find((ep) => ep.mal_id === episodeNumber && ep.title.trim())
  return hit ? hit.title.trim() : null
}

// --- Jikan throttle: single-flight chain, ~2.5 starts/sec (< 3/s limit) ---
let jikanChain: Promise<unknown> = Promise.resolve()
let nextJikanAt = 0

function abortError(): Error {
  const error = new Error('Aborted')
  error.name = 'AbortError'
  return error
}

function scheduleJikan<T>(fn: () => Promise<T>, signal?: AbortSignal): Promise<T> {
  const run = async (): Promise<T> => {
    if (signal?.aborted) throw abortError()
    const wait = Math.max(0, nextJikanAt - Date.now())
    if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait))
    if (signal?.aborted) throw abortError()
    nextJikanAt = Date.now() + JIKAN_MIN_INTERVAL_MS
    return fn()
  }
  const pending = jikanChain.then(run, run)
  jikanChain = pending.then(
    () => undefined,
    () => undefined,
  )
  return pending
}

async function fetchJikanJson(url: string, signal?: AbortSignal): Promise<unknown> {
  return scheduleJikan(async () => {
    // Timeout + one Retry-After-aware retry inside the throttle: a bare
    // 429 (60/min, or MAL throttling Jikan) must not lose the lookup.
    const response = await fetchWithRetry(
      url,
      { headers: { Accept: 'application/json' } },
      { timeoutMs: REQUEST_TIMEOUT_MS, retries: 1, signal },
    )
    if (!response.ok) throw new Error(`Jikan request failed (${response.status})`)
    return response.json()
  }, signal)
}

// --- Jikan episode lists, cached per (MAL entry, season) ---
interface EpisodeListCache {
  titles: Map<number, string>
  fetchedPages: Set<number>
  inflight: Map<number, Promise<void>>
  lastVisiblePage: number | null
  complete: boolean
}

const episodeListCaches = new Map<string, EpisodeListCache>()

function episodeListCacheFor(key: string): EpisodeListCache {
  let cache = episodeListCaches.get(key)
  if (!cache) {
    cache = {
      titles: new Map(),
      fetchedPages: new Set(),
      inflight: new Map(),
      lastVisiblePage: null,
      complete: false,
    }
    episodeListCaches.set(key, cache)
    while (episodeListCaches.size > LIST_CACHE_LIMIT) {
      const oldest = episodeListCaches.keys().next().value
      if (oldest === undefined) break
      episodeListCaches.delete(oldest)
    }
  }
  return cache
}

async function loadJikanEpisodePage(
  cache: EpisodeListCache,
  malId: number,
  page: number,
  signal?: AbortSignal,
): Promise<void> {
  if (cache.fetchedPages.has(page)) return
  const existing = cache.inflight.get(page)
  if (existing) return existing
  const pending = (async () => {
    const body = await fetchJikanJson(
      `${JIKAN_BASE}/anime/${malId}/episodes?page=${page}`,
      signal,
    )
    if (!body || typeof body !== 'object') throw new Error('Jikan episodes malformed')
    const record = body as {
      data?: unknown
      pagination?: { has_next_page?: unknown; last_visible_page?: unknown }
    }
    const data = Array.isArray(record.data) ? record.data : []
    data.forEach((item, index) => {
      if (!item || typeof item !== 'object') return
      const entry = item as {
        mal_id?: unknown
        title?: unknown
        title_romanji?: unknown
        title_japanese?: unknown
      }
      const title =
        cleanText(entry.title) ?? cleanText(entry.title_romanji) ?? cleanText(entry.title_japanese)
      if (!title) return
      const malIdValue = entry.mal_id
      const number =
        typeof malIdValue === 'number' && Number.isInteger(malIdValue) && malIdValue >= 1
          ? malIdValue
          : (page - 1) * JIKAN_PAGE_SIZE + index + 1
      if (!cache.titles.has(number)) cache.titles.set(number, title)
    })
    cache.fetchedPages.add(page)
    const lastVisible = record.pagination?.last_visible_page
    if (typeof lastVisible === 'number' && Number.isFinite(lastVisible) && lastVisible > 0) {
      cache.lastVisiblePage = lastVisible
    }
    if (record.pagination?.has_next_page !== true) cache.complete = true
  })().finally(() => {
    cache.inflight.delete(page)
  })
  cache.inflight.set(page, pending)
  return pending
}

async function findJikanEpisodeTitle(
  ctx: EpisodeTitleContext,
  malId: number,
  episodeNumber: number,
  signal?: AbortSignal,
): Promise<string | null> {
  const cache = episodeListCacheFor(`${malId}:${ctx.season ?? 1}`)
  const targetedPage = Math.ceil(episodeNumber / JIKAN_PAGE_SIZE)
  try {
    await loadJikanEpisodePage(cache, malId, targetedPage, signal)
  } catch {
    return null
  }
  if (cache.titles.has(episodeNumber)) return cache.titles.get(episodeNumber) ?? null
  if (cache.complete) return null
  // Targeted page missed (page-size heuristic) — scan in order until found.
  for (let page = 1; page <= JIKAN_MAX_PAGES; page += 1) {
    if (cache.fetchedPages.has(page)) continue
    if (cache.lastVisiblePage !== null && page > cache.lastVisiblePage) break
    try {
      await loadJikanEpisodePage(cache, malId, page, signal)
    } catch {
      return cache.titles.get(episodeNumber) ?? null
    }
    if (cache.titles.has(episodeNumber)) return cache.titles.get(episodeNumber) ?? null
    if (cache.complete) break
  }
  return cache.titles.get(episodeNumber) ?? null
}

// --- Jikan title search (only when no MAL id is known) ---
const malIdSearchCache = new Map<string, Promise<number | null>>()

function jikanSearchTitles(item: Record<string, unknown>): string[] {
  const titles: string[] = []
  for (const key of ['title', 'title_english', 'title_japanese'] as const) {
    const value = cleanText(item[key])
    if (value) titles.push(value)
  }
  if (Array.isArray(item.titles)) {
    for (const entry of item.titles) {
      if (entry && typeof entry === 'object') {
        const value = cleanText((entry as { title?: unknown }).title)
        if (value) titles.push(value)
      }
    }
  }
  if (Array.isArray(item.title_synonyms)) {
    for (const synonym of item.title_synonyms) {
      const value = cleanText(synonym)
      if (value) titles.push(value)
    }
  }
  return titles
}

async function searchJikanByTitle(
  seriesName: string,
  signal?: AbortSignal,
): Promise<number | null> {
  const key = normalizeSeriesQuery(seriesName)
  if (!key) return null
  let pending = malIdSearchCache.get(key)
  if (!pending) {
    pending = (async () => {
      try {
        const url = `${JIKAN_BASE}/anime?q=${encodeURIComponent(seriesName.trim())}&limit=10&order_by=members&sort=desc&sfw=true`
        const body = await fetchJikanJson(url, signal)
        if (!body || typeof body !== 'object') return null
        const data = (body as { data?: unknown }).data
        if (!Array.isArray(data)) return null
        const wanted = normalizeTitleKey(seriesName)
        for (const item of data) {
          if (!item || typeof item !== 'object') continue
          const entry = item as Record<string, unknown>
          const malId = entry.mal_id
          if (typeof malId !== 'number' || !Number.isInteger(malId) || malId <= 0) continue
          if (jikanSearchTitles(entry).some((t) => normalizeTitleKey(t) === wanted)) {
            return malId
          }
        }
        return null
      } catch {
        malIdSearchCache.delete(key)
        return null
      }
    })()
    malIdSearchCache.set(key, pending)
    while (malIdSearchCache.size > LIST_CACHE_LIMIT) {
      const oldest = malIdSearchCache.keys().next().value
      if (oldest === undefined) break
      malIdSearchCache.delete(oldest)
    }
  }
  return pending
}

// --- TVmaze fallback (keyless; by series name + archive season/number) ---
const TVMAZE_BASE = 'https://api.tvmaze.com'
const tvmazeShowCache = new Map<string, Promise<number | null>>()
const tvmazeEpisodeCache = new Map<string, Promise<string | null>>()

function evictOldest<T>(cache: Map<string, T>): void {
  while (cache.size > LIST_CACHE_LIMIT) {
    const oldest = cache.keys().next().value
    if (oldest === undefined) break
    cache.delete(oldest)
  }
}

async function fetchTvmazeJson(url: string, signal?: AbortSignal): Promise<unknown> {
  const response = await fetchWithRetry(
    url,
    { headers: { Accept: 'application/json' } },
    { timeoutMs: REQUEST_TIMEOUT_MS, retries: 1, signal },
  )
  if (!response.ok) throw new Error(`TVmaze request failed (${response.status})`)
  return response.json()
}

/** TVmaze has one entry per show; MAL-style "… Season 2" names must also match the bare show name. */
function tvmazeNameCandidates(seriesName: string): string[] {
  const trimmed = seriesName.trim()
  const stripped = trimmed.replace(/\s+(?:final\s+)?(?:season|part)\s*\d*\s*$/i, '').trim()
  return stripped && stripped !== trimmed ? [trimmed, stripped] : [trimmed]
}

/** Season implied by a MAL-style suffix ("… Season 2" / "… Part 3"), if present. */
function seasonFromSeriesName(seriesName: string): number | null {
  const match = seriesName.match(/\b(?:season|part)\s*(\d+)\s*$/i)
  if (!match?.[1]) return null
  const season = Number(match[1])
  return Number.isInteger(season) && season >= 1 ? season : null
}

async function searchTvmazeShowId(seriesName: string): Promise<number | null> {
  const key = normalizeSeriesQuery(seriesName)
  if (!key) return null
  let pending = tvmazeShowCache.get(key)
  if (!pending) {
    pending = (async () => {
      const candidates = tvmazeNameCandidates(seriesName)
      const wanted = candidates.map(normalizeTitleKey)
      let failed = false
      // A season-suffixed query can return no TVmaze results at all, so
      // search each candidate form (full name first, then the bare show);
      // one candidate failing must not skip the rest. Fetches carry no
      // caller signal (timeout only): this promise is shared via the cache,
      // so one caller's abort must not poison it for the others.
      for (const candidate of candidates) {
        let body: unknown
        try {
          body = await fetchTvmazeJson(
            `${TVMAZE_BASE}/search/shows?q=${encodeURIComponent(candidate)}`,
          )
        } catch {
          failed = true
          continue
        }
        if (!Array.isArray(body)) continue
        for (const item of body) {
          if (!item || typeof item !== 'object') continue
          const show = (item as { show?: unknown }).show
          if (!show || typeof show !== 'object') continue
          const entry = show as { id?: unknown; name?: unknown }
          const id = entry.id
          const name = cleanText(entry.name)
          if (typeof id !== 'number' || !Number.isInteger(id) || id <= 0 || !name) continue
          if (wanted.includes(normalizeTitleKey(name))) return id
        }
      }
      // Only cache a clean miss; a failed search may succeed on retry.
      if (failed) tvmazeShowCache.delete(key)
      return null
    })()
    tvmazeShowCache.set(key, pending)
    evictOldest(tvmazeShowCache)
  }
  return pending
}

function findTvmazeEpisodeTitle(
  showId: number,
  season: number,
  episodeNumber: number,
): Promise<string | null> {
  const key = `${showId}:${season}:${episodeNumber}`
  let pending = tvmazeEpisodeCache.get(key)
  if (!pending) {
    pending = (async () => {
      try {
        // No caller signal: the cached promise is shared, so one caller's
        // abort must not resolve a spurious miss for the others.
        const body = await fetchTvmazeJson(
          `${TVMAZE_BASE}/shows/${showId}/episodebynumber?season=${season}&number=${episodeNumber}`,
        )
        if (!body || typeof body !== 'object') return null
        return cleanText((body as { name?: unknown }).name)
      } catch {
        tvmazeEpisodeCache.delete(key)
        return null
      }
    })()
    tvmazeEpisodeCache.set(key, pending)
    evictOldest(tvmazeEpisodeCache)
  }
  return pending
}

/**
 * Resolve an episode title: AniList streaming episodes first (reachable
 * everywhere, while Jikan stalls or times out on some networks), then
 * Jikan (by MAL id, else exact title search), then TVmaze (exact
 * series-name match). Never rejects — null means the caller leaves the
 * field for manual entry.
 */
export async function resolveEpisodeTitle(
  ctx: EpisodeTitleContext,
  episodeNumber: number,
  signal?: AbortSignal,
): Promise<ResolvedEpisodeTitle | null> {
  try {
    if (!Number.isInteger(episodeNumber) || episodeNumber < 1) return null
    let malId: number | null =
      typeof ctx.malId === 'number' && ctx.malId > 0 ? ctx.malId : null
    let streamingTitles: string[] | null = null
    let anilistId: number | null =
      typeof ctx.anilistId === 'number' && ctx.anilistId > 0 ? ctx.anilistId : null
    let malIdFromAnilist: number | null = null

    const loadAnilist = async () => {
      if (!anilistId || streamingTitles !== null) return
      const media = await fetchAniListMediaById(anilistId, signal)
      streamingTitles = media.streamingTitles
      malIdFromAnilist = media.idMal
    }

    if (anilistId) {
      await loadAnilist()
    } else if (ctx.seriesName?.trim()) {
      // No picked suggestion: find the AniList entry by exact series name
      // instead of skipping AniList for manual entries.
      try {
        const suggestions = await searchAnimeSeries(ctx.seriesName, signal)
        const wanted = normalizeTitleKey(ctx.seriesName)
        const exact = suggestions.find((suggestion) =>
          [suggestion.title, suggestion.english, suggestion.romaji, suggestion.native, ...suggestion.synonyms]
            .some((value) => value && normalizeTitleKey(value) === wanted),
        )
        if (exact) {
          anilistId = exact.id
          await loadAnilist()
        }
      } catch {
        /* fall through to Jikan/TVmaze */
      }
    }
    if (streamingTitles) {
      const title = findStreamingEpisodeTitle(streamingTitles, episodeNumber)
      if (title) return { title, source: 'anilist' }
    }

    // Try every MAL id the chain produced: the context id first, then the
    // AniList entry's id when it differs — either may be the right entry.
    const triedMalIds = new Set<number>()
    const tryJikan = async (
      candidate: number | null,
      source: EpisodeTitleSource,
    ): Promise<ResolvedEpisodeTitle | null> => {
      if (!candidate || triedMalIds.has(candidate)) return null
      triedMalIds.add(candidate)
      const title = await findJikanEpisodeTitle(ctx, candidate, episodeNumber, signal)
      return title ? { title, source } : null
    }
    const direct = await tryJikan(malId, 'jikan')
    if (direct) return direct
    const viaAnilist = await tryJikan(malIdFromAnilist, 'jikan')
    if (viaAnilist) return viaAnilist
    if (!malId && !malIdFromAnilist && ctx.seriesName?.trim()) {
      const found = await searchJikanByTitle(ctx.seriesName, signal)
      const searched = await tryJikan(found, 'jikan-title-search')
      if (searched) return searched
    }

    if (ctx.seriesName?.trim()) {
      const showId = await searchTvmazeShowId(ctx.seriesName)
      if (showId) {
        // Archive season wins; a name suffix ("… Season 2") only fills in
        // when no season was supplied, never silently defaults a later
        // season's request to season 1.
        const season =
          Number.isInteger(ctx.season) && (ctx.season as number) >= 1
            ? (ctx.season as number)
            : (seasonFromSeriesName(ctx.seriesName) ?? 1)
        const title = await findTvmazeEpisodeTitle(showId, season, episodeNumber)
        if (title) return { title, source: 'tvmaze' }
      }
    }
    return null
  } catch {
    return null
  }
}

/** Test helper: clears lookup caches and the Jikan throttle clock. */
export function resetEpisodeTitleCacheForTests(): void {
  episodeListCaches.clear()
  malIdSearchCache.clear()
  tvmazeShowCache.clear()
  tvmazeEpisodeCache.clear()
  jikanChain = Promise.resolve()
  nextJikanAt = 0
}
