import {
  abortError,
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
  const title = (match[2] ?? '').trim()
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
    // Timeout + one Retry-After-aware retry: Jikan allows 60/min and MAL
    // rate-limits Jikan's own servers, so a bare 429 must not lose the lookup.
    const response = await fetchWithRetry(
      url,
      { headers: { Accept: 'application/json' } },
      { timeoutMs: 8000, retries: 1, signal },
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

// --- TVMaze fallback (by series name; exact season+number pick) ---
const TVMAZE_BASE = 'https://api.tvmaze.com'

export interface TvmazeEpisode {
  name: string
  season: number
  number: number
}

/** Exact season+number pick; specials (season 0) and unnumbered entries never match. */
export function pickTvmazeEpisodeTitle(
  episodes: readonly TvmazeEpisode[],
  season: number,
  episodeNumber: number,
): string | null {
  const hit = episodes.find(
    (ep) => ep.season === season && ep.number === episodeNumber && ep.name.trim(),
  )
  return hit ? hit.name.trim() : null
}

const tvmazeShowCache = new Map<string, Promise<number | null>>()
const tvmazeEpisodesCache = new Map<number, Promise<Map<string, string>>>()

async function searchTvmazeShow(name: string, signal?: AbortSignal): Promise<number | null> {
  const trimmed = name.trim()
  const key = normalizeSeriesQuery(trimmed)
  if (!key) return null
  let pending = tvmazeShowCache.get(key)
  if (!pending) {
    pending = (async () => {
      try {
        const response = await fetchWithRetry(
          `${TVMAZE_BASE}/search/shows?q=${encodeURIComponent(trimmed)}`,
          { headers: { Accept: 'application/json' } },
          { timeoutMs: 8000, retries: 1, signal },
        )
        if (!response.ok) throw new Error(`TVMaze search failed (${response.status})`)
        const body: unknown = await response.json()
        if (!Array.isArray(body)) return null
        const wanted = normalizeTitleKey(trimmed)
        for (const entry of body) {
          if (!entry || typeof entry !== 'object') continue
          const show = (entry as { show?: unknown }).show
          if (!show || typeof show !== 'object') continue
          const record = show as { id?: unknown; name?: unknown }
          const showName = cleanText(record.name)
          if (typeof record.id !== 'number' || !Number.isInteger(record.id) || record.id <= 0) continue
          if (showName && normalizeTitleKey(showName) === wanted) return record.id
        }
        return null
      } catch {
        tvmazeShowCache.delete(key)
        return null
      }
    })()
    tvmazeShowCache.set(key, pending)
    while (tvmazeShowCache.size > LIST_CACHE_LIMIT) {
      const oldest = tvmazeShowCache.keys().next().value
      if (oldest === undefined) break
      tvmazeShowCache.delete(oldest)
    }
  }
  return pending
}

async function loadTvmazeEpisodes(
  showId: number,
  signal?: AbortSignal,
): Promise<Map<string, string>> {
  let pending = tvmazeEpisodesCache.get(showId)
  if (!pending) {
    pending = (async () => {
      try {
        const response = await fetchWithRetry(
          `${TVMAZE_BASE}/shows/${showId}/episodes`,
          { headers: { Accept: 'application/json' } },
          { timeoutMs: 8000, retries: 1, signal },
        )
        if (!response.ok) throw new Error(`TVMaze episodes failed (${response.status})`)
        const body: unknown = await response.json()
        const titles = new Map<string, string>()
        if (Array.isArray(body)) {
          for (const item of body) {
            if (!item || typeof item !== 'object') continue
            const entry = item as { name?: unknown; season?: unknown; number?: unknown }
            const name = cleanText(entry.name)
            if (!name) continue
            if (typeof entry.season !== 'number' || !Number.isInteger(entry.season) || entry.season < 1) continue
            if (typeof entry.number !== 'number' || !Number.isInteger(entry.number) || entry.number < 1) continue
            const key = `${entry.season}:${entry.number}`
            if (!titles.has(key)) titles.set(key, name)
          }
        }
        return titles
      } catch {
        tvmazeEpisodesCache.delete(showId)
        return new Map<string, string>()
      }
    })()
    tvmazeEpisodesCache.set(showId, pending)
    while (tvmazeEpisodesCache.size > LIST_CACHE_LIMIT) {
      const oldest = tvmazeEpisodesCache.keys().next().value
      if (oldest === undefined) break
      tvmazeEpisodesCache.delete(oldest)
    }
  }
  return pending
}

async function findTvmazeEpisodeTitle(
  ctx: EpisodeTitleContext,
  episodeNumber: number,
  signal?: AbortSignal,
): Promise<string | null> {
  if (!ctx.seriesName?.trim()) return null
  const showId = await searchTvmazeShow(ctx.seriesName, signal)
  if (!showId) return null
  const episodes = await loadTvmazeEpisodes(showId, signal)
  return episodes.get(`${ctx.season ?? 1}:${episodeNumber}`) ?? null
}

/**
 * Resolve an episode title: Jikan (by MAL id, else exact title search) first,
 * then AniList streaming episodes (by picked id, else exact name search),
 * then TVMaze by series name. Never rejects — null means the caller leaves
 * the field for manual entry.
 */
export async function resolveEpisodeTitle(
  ctx: EpisodeTitleContext,
  episodeNumber: number,
  signal?: AbortSignal,
): Promise<ResolvedEpisodeTitle | null> {
  try {
    if (!Number.isInteger(episodeNumber) || episodeNumber < 1) return null
    const triedMalIds = new Set<number>()
    let streamingTitles: string[] | null = null
    let anilistId: number | null =
      typeof ctx.anilistId === 'number' && ctx.anilistId > 0 ? ctx.anilistId : null
    let malIdFromAnilist: number | null = null

    const loadAnilist = async () => {
      if (!anilistId) return
      const media = await fetchAniListMediaById(anilistId, signal)
      streamingTitles = media.streamingTitles
      malIdFromAnilist = media.idMal
    }
    const tryJikan = async (
      malId: number | null,
      source: EpisodeTitleSource,
    ): Promise<ResolvedEpisodeTitle | null> => {
      if (!malId || triedMalIds.has(malId)) return null
      triedMalIds.add(malId)
      const title = await findJikanEpisodeTitle(ctx, malId, episodeNumber, signal)
      return title ? { title, source } : null
    }

    let malId: number | null =
      typeof ctx.malId === 'number' && ctx.malId > 0 ? ctx.malId : null
    if (!malId && anilistId) {
      await loadAnilist()
      malId = malIdFromAnilist
    }
    const direct = await tryJikan(malId, 'jikan')
    if (direct) return direct

    if (!malId && ctx.seriesName?.trim()) {
      const found = await searchJikanByTitle(ctx.seriesName, signal)
      const searched = await tryJikan(found, 'jikan-title-search')
      if (searched) return searched
    }

    // AniList fallback even when no suggestion was picked: find the entry by
    // exact series name instead of giving up on manual entries.
    if (!anilistId && ctx.seriesName?.trim()) {
      try {
        const suggestions = await searchAnimeSeries(ctx.seriesName, signal)
        const wanted = normalizeTitleKey(ctx.seriesName)
        const exact = suggestions.find((suggestion) =>
          [suggestion.title, suggestion.english, suggestion.romaji, suggestion.native, ...suggestion.synonyms]
            .some((value) => value && normalizeTitleKey(value) === wanted),
        )
        if (exact) anilistId = exact.id
      } catch {
        /* fall through to TVMaze */
      }
    }
    if (anilistId) {
      if (streamingTitles === null) await loadAnilist()
      const title = streamingTitles
        ? findStreamingEpisodeTitle(streamingTitles, episodeNumber)
        : null
      if (title) return { title, source: 'anilist' }
      const viaMal = await tryJikan(malIdFromAnilist, 'jikan')
      if (viaMal) return viaMal
    }

    const tvmazeTitle = await findTvmazeEpisodeTitle(ctx, episodeNumber, signal)
    if (tvmazeTitle) return { title: tvmazeTitle, source: 'tvmaze' }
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
  tvmazeEpisodesCache.clear()
  jikanChain = Promise.resolve()
  nextJikanAt = 0
}
