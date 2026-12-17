import type { MediaType } from './api/types'

export interface AnimeSeriesSuggestion {
  id: number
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
  mediaType: MediaType | null
}

const ANILIST_ENDPOINT = 'https://graphql.anilist.co'
const PER_PAGE = 8
const CACHE_LIMIT = 50

const SEARCH_QUERY = `query ($search: String!) {
  Page(perPage: ${PER_PAGE}) {
    media(search: $search, type: ANIME, sort: SEARCH_MATCH, isAdult: false) {
      id
      title { romaji english native }
      synonyms
      format
      seasonYear
      episodes
      siteUrl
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
  title?: unknown
  synonyms?: unknown
  format?: unknown
  seasonYear?: unknown
  episodes?: unknown
  siteUrl?: unknown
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
  const episodes =
    typeof entry.episodes === 'number' && Number.isFinite(entry.episodes) ? entry.episodes : null

  const synonyms = Array.isArray(entry.synonyms)
    ? entry.synonyms
        .map((value) => cleanText(value))
        .filter((value): value is string => value !== null)
    : []

  return {
    id,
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

  const response = await fetch(ANILIST_ENDPOINT, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: JSON.stringify({ query: SEARCH_QUERY, variables: { search } }),
    signal,
  })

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
