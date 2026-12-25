import type { MediaType } from './api/types'

export interface AnimeSeriesSuggestion {
  id: number
  /** MyAnimeList id (`idMal`) when AniList knows it; drives Jikan episode lookup. */
  malId: number | null
  /** Preferred series name: English when available, then romaji, then native. */
  title: string
  romaji: string | null
  english: string | null
  native: string | null
  synonyms: string[]
  format: string | null
  formatLabel: string
  seasonYear: number | null
  episodes: number | null
  siteUrl: string | null
  coverUrl: string | null
  mediaType: MediaType | null
}

const ANILIST_ENDPOINT = 'https://graphql.anilist.co'
const PER_PAGE = 8
const CACHE_LIMIT = 50

const SEARCH_QUERY = `query ($search: String!) {
  Page(perPage: ${PER_PAGE}) {
    media(search: $search, type: ANIME, sort: SEARCH_MATCH, isAdult: false) {
      id
      idMal
      title { romaji english native }
      synonyms
      format
      seasonYear
      episodes
      siteUrl
      coverImage { extraLarge large medium }
    }
  }
}`

const FORMAT_MEDIA_TYPE: Record<string, MediaType> = {
  TV: 'series',
  TV_SHORT: 'series',
  MOVIE: 'movie',
  OVA: 'ova',
  ONA: 'ona',
}

const FORMAT_LABELS: Record<string, string> = {
  TV: 'TV',
  TV_SHORT: 'TV Short',
  MOVIE: 'Movie',
  OVA: 'OVA',
  ONA: 'ONA',
  SPECIAL: 'Special',
  MUSIC: 'Music',
}

interface RawTitle {
  romaji?: unknown
  english?: unknown
  native?: unknown
}

interface RawMedia {
  id?: unknown
  idMal?: unknown
  title?: unknown
  synonyms?: unknown
  format?: unknown
  seasonYear?: unknown
  episodes?: unknown
  siteUrl?: unknown
  coverImage?: unknown
}

interface RawCoverImage {
  extraLarge?: unknown
  large?: unknown
  medium?: unknown
}

interface RawSearchBody {
  data?: {
    Page?: {
      media?: unknown
    } | null
  } | null
  errors?: unknown
}

const cache = new Map<string, AnimeSeriesSuggestion[]>()

export function abortError(): Error {
  const error = new Error('Aborted')
  error.name = 'AbortError'
  return error
}

function sleepWithAbort(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(abortError())
      return
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    const onAbort = () => {
      clearTimeout(timer)
      reject(abortError())
    }
    signal?.addEventListener('abort', onAbort, { once: true })
  })
}

/**
 * Fetch with a hard timeout composed with the caller's signal. Without this
 * a hung upstream (Jikan routinely stalls) blocks the lookup until the
 * browser's TCP timeout, minutes later.
 */
export async function fetchWithTimeout(
  input: string,
  init: RequestInit,
  timeoutMs: number,
  signal?: AbortSignal,
): Promise<Response> {
  // An already-aborted signal never fires the listener below, so reject
  // immediately instead of starting a fetch nobody is listening for.
  if (signal?.aborted) throw abortError()
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  const onAbort = () => controller.abort()
  signal?.addEventListener('abort', onAbort, { once: true })
  try {
    return await fetch(input, { ...init, signal: controller.signal })
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', onAbort)
  }
}

function retryDelayMs(response: Response): number {
  const header = response.headers.get('Retry-After')
  const seconds = header ? Number(header) : Number.NaN
  const requested = Number.isFinite(seconds) && seconds > 0 ? seconds * 1000 : 1000
  return Math.min(Math.max(requested, 200), 6000)
}

/**
 * Fetch with a per-attempt timeout and one bounded retry on 429/503,
 * honoring Retry-After (capped). Jikan (60/min + upstream MAL limits),
 * AniList (currently degraded to 30/min) and TVMaze all rate-limit this
 * way; without a retry a single transient 429 loses the whole lookup.
 */
export async function fetchWithRetry(
  input: string,
  init: RequestInit,
  options: { timeoutMs: number; retries?: number; signal?: AbortSignal },
): Promise<Response> {
  const retries = options.retries ?? 1
  for (let attempt = 0; ; attempt += 1) {
    const response = await fetchWithTimeout(input, init, options.timeoutMs, options.signal)
    const retryable = response.status === 429 || response.status === 503
    if (!retryable || attempt >= retries) return response
    try {
      await response.body?.cancel()
    } catch {
      /* best-effort */
    }
    await sleepWithAbort(retryDelayMs(response), options.signal)
  }
}

export function normalizeSeriesQuery(query: string): string {
  return query.trim().replace(/\s+/g, ' ').toLowerCase()
}

export function getCachedSeries(query: string): AnimeSeriesSuggestion[] | undefined {
  const key = normalizeSeriesQuery(query)
  if (!key) return undefined
  return cache.get(key)
}

function rememberSeries(key: string, results: AnimeSeriesSuggestion[]) {
  if (cache.has(key)) cache.delete(key)
  cache.set(key, results)
  while (cache.size > CACHE_LIMIT) {
    const oldest = cache.keys().next().value
    if (oldest === undefined) break
    cache.delete(oldest)
  }
}

function cleanText(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const trimmed = value.trim()
  return trimmed || null
}

function cleanFormat(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const trimmed = value.trim().toUpperCase()
  return trimmed || null
}

function cleanUrl(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const trimmed = value.trim()
  if (!/^https?:\/\//i.test(trimmed)) return null
  return trimmed
}

function extractCoverUrl(value: unknown): string | null {
  if (!value || typeof value !== 'object') return null
  const cover = value as RawCoverImage
  return cleanUrl(cover.extraLarge) ?? cleanUrl(cover.large) ?? cleanUrl(cover.medium)
}

function normalizeTitle(value: string): string {
  return value.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '')
}

function titleTokens(value: string): string[] {
  return value.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean)
}

function suggestionTitles(suggestion: AnimeSeriesSuggestion): string[] {
  return [
    suggestion.title,
    suggestion.english,
    suggestion.romaji,
    suggestion.native,
    ...suggestion.synonyms,
  ].filter((value): value is string => Boolean(value))
}

function pickBestSuggestion(query: string, results: AnimeSeriesSuggestion[]): AnimeSeriesSuggestion | null {
  if (!results.length) return null
  const queryNorm = normalizeTitle(query)
  for (const item of results) {
    if (
      queryNorm &&
      suggestionTitles(item).some((value) => normalizeTitle(value) === queryNorm) &&
      item.coverUrl
    ) {
      return item
    }
  }
  const queryTokens = new Set(titleTokens(query))
  let best: AnimeSeriesSuggestion | null = null
  let bestKey: [number, number] | null = null
  for (const item of results) {
    const titles = suggestionTitles(item)
    let overlap = 0
    for (const value of titles) {
      const tokens = new Set(titleTokens(value))
      let count = 0
      for (const token of queryTokens) {
        if (tokens.has(token)) count += 1
      }
      overlap = Math.max(overlap, count)
    }
    const diffs = titles
      .map((value) => normalizeTitle(value))
      .filter(Boolean)
      .map((value) => Math.abs(value.length - queryNorm.length))
    const diff = diffs.length ? Math.min(...diffs) : 1_000_000
    const key: [number, number] = [overlap, -diff]
    if (!bestKey || key[0] > bestKey[0] || (key[0] === bestKey[0] && key[1] > bestKey[1])) {
      best = item
      bestKey = key
    }
  }
  return best
}

export function formatAnilistLabel(format: string | null): string {
  if (!format) return ''
  if (FORMAT_LABELS[format]) return FORMAT_LABELS[format]
  return format
    .toLowerCase()
    .split('_')
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}

function toSuggestion(raw: unknown): AnimeSeriesSuggestion | null {
  if (!raw || typeof raw !== 'object') return null
  const entry = raw as RawMedia
  const id = typeof entry.id === 'number' ? entry.id : null
  if (id === null) return null

  const titleObj = entry.title && typeof entry.title === 'object' ? (entry.title as RawTitle) : null
  const romaji = cleanText(titleObj?.romaji)
  const english = cleanText(titleObj?.english)
  const native = cleanText(titleObj?.native)
  const title = english ?? romaji ?? native
  if (!title) return null

  const format = cleanFormat(entry.format)
  const seasonYear =
    typeof entry.seasonYear === 'number' && Number.isFinite(entry.seasonYear) ? entry.seasonYear : null
  const malId =
    typeof entry.idMal === 'number' && Number.isFinite(entry.idMal) && entry.idMal > 0
      ? entry.idMal
      : null
  const episodes =
    typeof entry.episodes === 'number' && Number.isFinite(entry.episodes) ? entry.episodes : null

  const synonyms = Array.isArray(entry.synonyms)
    ? entry.synonyms
        .map((value) => cleanText(value))
        .filter((value): value is string => value !== null)
    : []

  return {
    id,
    malId,
    title,
    romaji,
    english,
    native,
    synonyms,
    format,
    formatLabel: formatAnilistLabel(format),
    seasonYear,
    episodes,
    siteUrl: cleanText(entry.siteUrl),
    coverUrl: extractCoverUrl(entry.coverImage),
    mediaType: format ? (FORMAT_MEDIA_TYPE[format] ?? null) : null,
  }
}

export async function searchAnimeSeries(
  query: string,
  signal?: AbortSignal,
): Promise<AnimeSeriesSuggestion[]> {
  const search = query.trim().replace(/\s+/g, ' ')
  const key = normalizeSeriesQuery(search)
  if (!key) return []

  const cached = cache.get(key)
  if (cached) return cached

  const response = await fetchWithTimeout(
    ANILIST_ENDPOINT,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: JSON.stringify({ query: SEARCH_QUERY, variables: { search } }),
    },
    8000,
    signal,
  )

  if (!response.ok) {
    throw new Error(`AniList search failed (${response.status})`)
  }

  const parsed = (await response.json()) as unknown
  if (!parsed || typeof parsed !== 'object') return []
  const body = parsed as RawSearchBody
  const media = body.data?.Page?.media

  if (Array.isArray(body.errors) && body.errors.length && !Array.isArray(media)) {
    const first = body.errors[0] as { message?: unknown } | null | undefined
    const message = typeof first?.message === 'string' ? first.message : 'AniList search failed'
    throw new Error(message)
  }

  const results = (Array.isArray(media) ? media : [])
    .map((entry) => toSuggestion(entry))
    .filter((entry): entry is AnimeSeriesSuggestion => entry !== null)

  rememberSeries(key, results)
  return results
}

const coverCache = new Map<string, Promise<string>>()

/** Test helper: clears the in-memory AniList caches. */
export function resetAniListCachesForTests(): void {
  cache.clear()
  coverCache.clear()
  mediaByIdCache.clear()
}

/** Resolve a cover URL for an archive series missing `coverUrl`, via AniList. */
export async function resolveAnimeCover(title: string, altTitle?: string): Promise<string> {
  const queries = [title, altTitle]
    .filter((value): value is string => Boolean(value && value.trim()))
    .filter((value, index, list) => list.findIndex((other) => normalizeSeriesQuery(other) === normalizeSeriesQuery(value)) === index)

  for (const query of queries) {
    const key = normalizeSeriesQuery(query)
    if (!key) continue
    let pending = coverCache.get(key)
    if (!pending) {
      pending = searchAnimeSeries(query)
        .then((results) => pickBestSuggestion(query, results)?.coverUrl ?? '')
        .catch(() => '')
      coverCache.set(key, pending)
    }
    const cover = await pending
    if (cover) return cover
  }
  return ''
}

export interface AniListMediaRef {
  idMal: number | null
  streamingTitles: string[]
}

const MEDIA_BY_ID_QUERY = `query ($id: Int!) {
  Media(id: $id, type: ANIME) {
    idMal
    streamingEpisodes { title }
  }
}`

const mediaByIdCache = new Map<number, Promise<AniListMediaRef>>()

/**
 * AniList media ref for episode-title fallback: the MAL id (for Jikan) and
 * raw streaming-episode titles. Fail-soft: any failure resolves to empty
 * data and evicts the cache entry so a later lookup may retry.
 */
export async function fetchAniListMediaById(
  anilistId: number,
  signal?: AbortSignal,
): Promise<AniListMediaRef> {
  const empty: AniListMediaRef = { idMal: null, streamingTitles: [] }
  if (!Number.isInteger(anilistId) || anilistId <= 0) return empty
  let pending = mediaByIdCache.get(anilistId)
  if (!pending) {
    pending = (async () => {
      try {
        const response = await fetchWithRetry(
          ANILIST_ENDPOINT,
          {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              Accept: 'application/json',
            },
            body: JSON.stringify({ query: MEDIA_BY_ID_QUERY, variables: { id: anilistId } }),
          },
          { timeoutMs: 8000, retries: 1, signal },
        )
        if (!response.ok) throw new Error(`AniList lookup failed (${response.status})`)
        const parsed = (await response.json()) as unknown
        if (!parsed || typeof parsed !== 'object') return empty
        const media = (parsed as { data?: { Media?: unknown } }).data?.Media
        if (!media || typeof media !== 'object') return empty
        const entry = media as { idMal?: unknown; streamingEpisodes?: unknown }
        const idMal =
          typeof entry.idMal === 'number' && Number.isFinite(entry.idMal) && entry.idMal > 0
            ? entry.idMal
            : null
        const streamingTitles = Array.isArray(entry.streamingEpisodes)
          ? entry.streamingEpisodes
              .map((item) =>
                item && typeof item === 'object'
                  ? cleanText((item as { title?: unknown }).title)
                  : null,
              )
              .filter((value): value is string => value !== null)
          : []
        return { idMal, streamingTitles }
      } catch {
        mediaByIdCache.delete(anilistId)
        return empty
      }
    })()
    mediaByIdCache.set(anilistId, pending)
    while (mediaByIdCache.size > CACHE_LIMIT) {
      const oldest = mediaByIdCache.keys().next().value
      if (oldest === undefined) break
      mediaByIdCache.delete(oldest)
    }
  }
  return pending
}
