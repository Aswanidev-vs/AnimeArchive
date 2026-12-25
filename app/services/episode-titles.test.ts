/// <reference types="bun" />
import { ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, mock } from 'bun:test'
import { fetchWithTimeout, resetAniListCachesForTests } from './anilist'
import {
  findStreamingEpisodeTitle,
  parseStreamingEpisodeTitle,
  pickJikanEpisodeTitle,
  resetEpisodeTitleCacheForTests,
  resolveEpisodeTitle,
} from './episode-titles'
import { useEpisodeTitleAutofill } from '~/composables/useEpisodeTitleAutofill'

type AniListMediaStub = {
  idMal: number | null
  streamingTitles: string[]
}

let anilistMedia: AniListMediaStub = { idMal: null, streamingTitles: [] }
let jikanEpisodesPage: (malId: number, page: number) => unknown
let jikanSearchData: unknown[] = []
let jikanFail = false
let anilistQueries: string[] = []
let tvmazeShows: unknown[] = []
let tvmazeEpisodes: Record<string, unknown> = {}
let tvmazeSearchFailFor = ''
let anilistSearchData: unknown[] = []
let jikan429Once = false
let jikanEpisodeCalls = 0

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const originalFetch = globalThis.fetch

function hostnameOf(url: string): string {
  try {
    return new URL(url).hostname
  } catch {
    return ''
  }
}

function installFetchStub() {
  const fetchMock = mock(async (input: unknown, init?: RequestInit) => {
    const url = String(input)
    const host = hostnameOf(url)
    if (host === 'api.jikan.moe') {
      if (jikanFail) return jsonResponse({ status: 429 }, 429)
      if (url.includes('/episodes') && jikan429Once && jikanEpisodeCalls++ === 0) {
        return new Response(JSON.stringify({ status: 429 }), {
          status: 429,
          headers: { 'Content-Type': 'application/json', 'Retry-After': '0' },
        })
      }
      if (url.includes('/episodes')) {
        const match = url.match(/\/anime\/(\d+)\/episodes\?page=(\d+)/)
        if (!match) return jsonResponse({}, 404)
        return jsonResponse(jikanEpisodesPage(Number(match[1]), Number(match[2])))
      }
      if (url.includes('/anime?')) return jsonResponse({ data: jikanSearchData })
      return jsonResponse({}, 404)
    }
    if (host === 'graphql.anilist.co') {
      const body = JSON.parse(String(init?.body ?? '{}')) as { query?: string }
      anilistQueries.push(body.query ?? '')
      if ((body.query ?? '').includes('Page')) {
        return jsonResponse({ data: { Page: { media: anilistSearchData } } })
      }
      return jsonResponse({
        data: {
          Media: {
            idMal: anilistMedia.idMal,
            streamingEpisodes: anilistMedia.streamingTitles.map((title) => ({ title })),
          },
        },
      })
    }
    if (host === 'api.tvmaze.com') {
      if (url.includes('/search/shows')) {
        const q = new URL(url).searchParams.get('q') ?? ''
        if (q === tvmazeSearchFailFor) return jsonResponse({}, 500)
        return jsonResponse(tvmazeShows)
      }
      const match = url.match(/\/shows\/(\d+)\/episodebynumber\?season=(\d+)&number=(\d+)/)
      if (!match) return jsonResponse({}, 404)
      const body = tvmazeEpisodes[`${match[1]}:${match[2]}:${match[3]}`]
      return body === undefined ? jsonResponse({ name: 'Not Found' }, 404) : jsonResponse(body)
    }
    return jsonResponse({}, 404)
  })
  globalThis.fetch = fetchMock as unknown as typeof fetch
  return fetchMock
}

function jikanPage(
  malId: number,
  page: number,
  titlesByNumber: Record<number, string>,
  hasNext = false,
) {
  return (requestedMalId: number, requestedPage: number) => {
    if (requestedMalId !== malId) return { data: [], pagination: { has_next_page: false, last_visible_page: 1 } }
    if (requestedPage !== page) {
      return { data: [], pagination: { has_next_page: hasNext, last_visible_page: page } }
    }
    return {
      data: Object.entries(titlesByNumber).map(([number, title]) => ({
        mal_id: Number(number),
        title,
      })),
      pagination: { has_next_page: hasNext, last_visible_page: page },
    }
  }
}

beforeEach(() => {
  resetEpisodeTitleCacheForTests()
  resetAniListCachesForTests()
  anilistMedia = { idMal: null, streamingTitles: [] }
  jikanSearchData = []
  jikanFail = false
  anilistQueries = []
  tvmazeShows = []
  tvmazeEpisodes = {}
  tvmazeSearchFailFor = ''
  anilistSearchData = []
  jikan429Once = false
  jikanEpisodeCalls = 0
  jikanEpisodesPage = () => ({ data: [], pagination: { has_next_page: false, last_visible_page: 1 } })
})

afterEach(() => {
  globalThis.fetch = originalFetch
})

describe('parseStreamingEpisodeTitle', () => {
  it('parses the AniList "Episode N - Title" format', () => {
    expect(
      parseStreamingEpisodeTitle(
        'Episode 1 - To You, 2,000 Years in the Future - The Fall of Zhiganshina (1)',
      ),
    ).toEqual({
      episodeNumber: 1,
      title: 'To You, 2,000 Years in the Future - The Fall of Zhiganshina',
    })
    expect(parseStreamingEpisodeTitle('Episode 12: Wound')).toEqual({
      episodeNumber: 12,
      title: 'Wound',
    })
  })

  it('rejects titles without a readable episode number', () => {
    expect(parseStreamingEpisodeTitle('Special Episode')).toBeNull()
    expect(parseStreamingEpisodeTitle('Episode 5')).toBeNull()
    expect(parseStreamingEpisodeTitle('')).toBeNull()
    expect(parseStreamingEpisodeTitle(42)).toBeNull()
    expect(parseStreamingEpisodeTitle(null)).toBeNull()
  })

  it('matches episode numbers exactly, never by substring', () => {
    const titles = ['Episode 5 - Five', 'Episode 15 - Fifteen', 'Episode 50 - Fifty']
    expect(findStreamingEpisodeTitle(titles, 5)).toBe('Five')
    expect(findStreamingEpisodeTitle(titles, 15)).toBe('Fifteen')
    expect(findStreamingEpisodeTitle(titles, 1)).toBeNull()
  })

  it('picks Jikan titles by exact mal_id only', () => {
    const episodes = [
      { mal_id: 5, title: 'Five' },
      { mal_id: 15, title: 'Fifteen' },
      { mal_id: 50, title: '  ' },
    ]
    expect(pickJikanEpisodeTitle(episodes, 5)).toBe('Five')
    expect(pickJikanEpisodeTitle(episodes, 50)).toBeNull()
    expect(pickJikanEpisodeTitle(episodes, 1)).toBeNull()
  })
})

describe('resolveEpisodeTitle', () => {
  it('resolves from Jikan via the MAL id without calling AniList', async () => {
    installFetchStub()
    jikanEpisodesPage = jikanPage(16498, 1, { 1: 'To You', 2: 'That Day' })
    const resolved = await resolveEpisodeTitle({ malId: 16498 }, 2)
    expect(resolved).toEqual({ title: 'That Day', source: 'jikan' })
    expect(anilistQueries).toHaveLength(0)
  })

  it('resolves from AniList streaming titles before Jikan', async () => {
    installFetchStub()
    jikanEpisodesPage = jikanPage(16498, 1, { 1: 'To You' })
    anilistMedia = {
      idMal: 16498,
      streamingTitles: ['Episode 1 - To You', 'Episode 2 - That Day'],
    }
    const resolved = await resolveEpisodeTitle({ malId: 16498, anilistId: 16498 }, 2)
    expect(resolved).toEqual({ title: 'That Day', source: 'anilist' })
  })

  it('prefers AniList streaming over Jikan when both have the episode', async () => {
    installFetchStub()
    jikanEpisodesPage = jikanPage(16498, 1, { 1: 'Jikan Title' })
    anilistMedia = { idMal: 16498, streamingTitles: ['Episode 1 - AniList Title'] }
    const resolved = await resolveEpisodeTitle({ malId: 16498, anilistId: 16498 }, 1)
    expect(resolved).toEqual({ title: 'AniList Title', source: 'anilist' })
  })

  it('uses the AniList media idMal when the suggestion has none', async () => {
    installFetchStub()
    anilistMedia = { idMal: 999, streamingTitles: [] }
    jikanEpisodesPage = jikanPage(999, 1, { 3: 'Third' })
    const resolved = await resolveEpisodeTitle({ anilistId: 555 }, 3)
    expect(resolved).toEqual({ title: 'Third', source: 'jikan' })
  })

  it('falls back to an exact Jikan title search when no ids are known', async () => {
    installFetchStub()
    jikanSearchData = [
      { mal_id: 1, title: 'Attack on Titan: Junior High' },
      { mal_id: 16498, title_english: 'Attack on Titan', title: 'Shingeki no Kyojin' },
    ]
    jikanEpisodesPage = jikanPage(16498, 1, { 1: 'To You' })
    const resolved = await resolveEpisodeTitle({ seriesName: 'Attack on Titan' }, 1)
    expect(resolved).toEqual({ title: 'To You', source: 'jikan-title-search' })
  })

  it('finds episodes beyond the first Jikan page', async () => {
    installFetchStub()
    const page1 = Object.fromEntries(
      Array.from({ length: 100 }, (_, i) => [i + 1, `Episode ${i + 1}`]),
    )
    const combined = (malId: number, page: number) =>
      page === 1
        ? jikanPage(malId, 1, page1, true)(malId, page)
        : jikanPage(malId, 2, { 150: 'Finale' })(malId, page)
    jikanEpisodesPage = combined
    const resolved = await resolveEpisodeTitle({ malId: 21 }, 150)
    expect(resolved).toEqual({ title: 'Finale', source: 'jikan' })
  })

  it('caches episode lists per series so later episodes do not refetch', async () => {
    const fetchMock = installFetchStub()
    jikanEpisodesPage = jikanPage(16498, 1, { 1: 'One', 2: 'Two' })
    await resolveEpisodeTitle({ malId: 16498 }, 1)
    await resolveEpisodeTitle({ malId: 16498 }, 2)
    const episodeFetches = fetchMock.mock.calls.filter(([input]) =>
      String(input).includes('/episodes'),
    )
    expect(episodeFetches).toHaveLength(1)
  })

  it('returns null (never rejects) when every source fails', async () => {
    installFetchStub()
    jikanFail = true
    anilistMedia = { idMal: 16498, streamingTitles: [] }
    await expect(
      resolveEpisodeTitle({ anilistId: 16498, seriesName: 'Attack on Titan' }, 1),
    ).resolves.toBeNull()
    await expect(resolveEpisodeTitle({ malId: 16498 }, 0)).resolves.toBeNull()
  })

  it('falls back to TVmaze by exact series name when Jikan and AniList miss', async () => {
    installFetchStub()
    jikanFail = true
    tvmazeShows = [{ score: 1, show: { id: 919, name: 'Attack on Titan' } }]
    tvmazeEpisodes = { '919:1:2': { name: 'That Day' } }
    const resolved = await resolveEpisodeTitle({ seriesName: 'Attack on Titan', season: 1 }, 2)
    expect(resolved).toEqual({ title: 'That Day', source: 'tvmaze' })
  })

  it('matches a TVmaze show through a MAL-style season suffix', async () => {
    installFetchStub()
    jikanFail = true
    tvmazeShows = [{ show: { id: 919, name: 'Attack on Titan' } }]
    tvmazeEpisodes = { '919:2:1': { name: 'I Am What I Am' } }
    const resolved = await resolveEpisodeTitle(
      { seriesName: 'Attack on Titan Season 2', season: 2 },
      1,
    )
    expect(resolved).toEqual({ title: 'I Am What I Am', source: 'tvmaze' })
  })

  it('derives the season from the series-name suffix when none is given', async () => {
    installFetchStub()
    jikanFail = true
    tvmazeShows = [{ show: { id: 919, name: 'Attack on Titan' } }]
    tvmazeEpisodes = { '919:2:1': { name: 'I Am What I Am' } }
    const resolved = await resolveEpisodeTitle({ seriesName: 'Attack on Titan Season 2' }, 1)
    expect(resolved).toEqual({ title: 'I Am What I Am', source: 'tvmaze' })
  })

  it('tries the bare show name when the suffixed search fails', async () => {
    installFetchStub()
    jikanFail = true
    tvmazeSearchFailFor = 'Attack on Titan Season 2'
    tvmazeShows = [{ show: { id: 919, name: 'Attack on Titan' } }]
    tvmazeEpisodes = { '919:2:1': { name: 'I Am What I Am' } }
    const resolved = await resolveEpisodeTitle(
      { seriesName: 'Attack on Titan Season 2', season: 2 },
      1,
    )
    expect(resolved).toEqual({ title: 'I Am What I Am', source: 'tvmaze' })
  })

  it('never guesses a TVmaze show from a non-exact name', async () => {
    installFetchStub()
    jikanFail = true
    tvmazeShows = [{ show: { id: 1, name: 'Attack on Titan: Junior High' } }]
    tvmazeEpisodes = { '1:1:1': { name: 'Wrong Show' } }
    await expect(resolveEpisodeTitle({ seriesName: 'Attack on Titan' }, 1)).resolves.toBeNull()
  })

  it('retries a transient Jikan 429 and still resolves', async () => {
    installFetchStub()
    jikan429Once = true
    jikanEpisodesPage = jikanPage(16498, 1, { 1: 'After Retry' })
    const resolved = await resolveEpisodeTitle({ malId: 16498 }, 1)
    expect(resolved).toEqual({ title: 'After Retry', source: 'jikan' })
    expect(jikanEpisodeCalls).toBeGreaterThanOrEqual(2)
  })

  it('falls back to AniList found by exact series name when no ids are known', async () => {
    installFetchStub()
    anilistSearchData = [{
      id: 16498,
      idMal: null,
      title: { english: 'Attack on Titan', romaji: 'Shingeki no Kyojin', native: '進撃の巨人' },
      synonyms: [],
      coverImage: { extraLarge: 'https://example.com/cover.jpg' },
    }]
    anilistMedia = { idMal: null, streamingTitles: ['Episode 1 - By Name'] }
    const resolved = await resolveEpisodeTitle({ seriesName: 'Attack on Titan' }, 1)
    expect(resolved).toEqual({ title: 'By Name', source: 'anilist' })
  })

  it('tries Jikan with the AniList idMal when the context MAL id misses', async () => {
    installFetchStub()
    anilistSearchData = [{
      id: 16498,
      idMal: 222,
      title: { english: 'Attack on Titan', romaji: 'Shingeki no Kyojin', native: '進撃の巨人' },
      synonyms: [],
      coverImage: { extraLarge: 'https://example.com/cover.jpg' },
    }]
    anilistMedia = { idMal: 222, streamingTitles: [] }
    jikanEpisodesPage = jikanPage(222, 1, { 1: 'Via Second Candidate' })
    const resolved = await resolveEpisodeTitle(
      { malId: 111, seriesName: 'Attack on Titan' },
      1,
    )
    expect(resolved).toEqual({ title: 'Via Second Candidate', source: 'jikan' })
  })
})

describe('fetchWithTimeout', () => {
  it('aborts a hung request at the timeout instead of waiting forever', async () => {
    globalThis.fetch = mock((_input: unknown, init?: RequestInit) => new Promise((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => {
        const err = new Error('aborted')
        err.name = 'AbortError'
        reject(err)
      })
    })) as unknown as typeof fetch
    const started = Date.now()
    const error = await fetchWithTimeout('https://api.jikan.moe/v4/anime/1/episodes', {}, 30)
      .then(() => null, (err: unknown) => err)
    expect(Date.now() - started).toBeLessThan(2000)
    expect((error as Error).name).toBe('AbortError')
  })

  it('rejects immediately on a pre-aborted signal without fetching', async () => {
    const fetchMock = installFetchStub()
    const error = await fetchWithTimeout(
      'https://graphql.anilist.co',
      {},
      1000,
      AbortSignal.abort(),
    ).then(() => null, (err: unknown) => err)
    expect((error as Error).name).toBe('AbortError')
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

describe('useEpisodeTitleAutofill', () => {
  function setup() {
    const value = ref('')
    const context = ref({
      malId: null as number | null,
      anilistId: null as number | null,
      seriesName: 'Attack on Titan',
      season: 1,
      episodeNumber: 1 as number | null,
    })
    const autofill = useEpisodeTitleAutofill({
      getValue: () => value.value,
      setValue: (v) => {
        value.value = v
      },
      getContext: () => context.value,
    })
    return { value, context, autofill }
  }

  it('auto-fills, preserves manual edits, and clears stale titles on a miss', async () => {
    installFetchStub()
    jikanEpisodesPage = jikanPage(16498, 1, { 1: 'Auto One', 2: 'Auto Two' })
    const { value, context, autofill } = setup()
    context.value.malId = 16498
    autofill.prime('')
    await autofill.refresh()
    expect(value.value).toBe('Auto One')
    expect(autofill.status.value).toBe('found')

    // Manual edit wins over later lookups.
    value.value = 'Mine'
    autofill.onManualInput()
    context.value.episodeNumber = 2
    await autofill.refresh()
    expect(value.value).toBe('Mine')
    expect(autofill.status.value).toBe('manual')
  })

  it('refills clean values when the episode changes and clears on miss', async () => {
    installFetchStub()
    jikanEpisodesPage = jikanPage(16498, 1, { 1: 'Auto One', 2: 'Auto Two' })
    const { value, context, autofill } = setup()
    context.value.malId = 16498
    autofill.prime('')
    await autofill.refresh()
    expect(value.value).toBe('Auto One')

    context.value.episodeNumber = 2
    await autofill.refresh()
    expect(value.value).toBe('Auto Two')

    context.value.episodeNumber = 99
    await autofill.refresh()
    expect(value.value).toBe('')
    expect(autofill.status.value).toBe('miss')
    expect(autofill.hint.value).toBe('No episode title found — enter it manually.')
  })

  it('does not overwrite a primed existing title for the same context', async () => {
    const fetchMock = installFetchStub()
    jikanEpisodesPage = jikanPage(16498, 1, { 5: 'Lookup Five' })
    const { value, context, autofill } = setup()
    context.value.malId = 16498
    context.value.episodeNumber = 5
    value.value = 'Existing Title'
    autofill.prime('Existing Title')
    await autofill.refresh()
    expect(value.value).toBe('Existing Title')
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
