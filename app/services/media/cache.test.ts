import { afterEach, beforeEach, describe, expect, test } from 'bun:test'
import { clearMediaCache, getCachedMedia, storeMedia } from './cache'
import type { Screenshot } from '~/services/api/types'

// Minimal in-memory CacheStorage stand-in: responses are stored as given
// (headers and all) and a fresh clone is handed out per match, mirroring
// real Cache semantics — notably, no synthesised content-length on match.
class FakeCache {
  entries = new Map<string, Response>()

  async match(key: string | Request): Promise<Response | undefined> {
    return this.entries.get(String(key))?.clone()
  }

  async put(key: string | Request, response: Response): Promise<void> {
    this.entries.set(String(key), response.clone())
  }

  async delete(key: string | Request): Promise<boolean> {
    return this.entries.delete(String(key))
  }

  async keys(): Promise<string[]> {
    return [...this.entries.keys()]
  }
}

const fake = new FakeCache()

const item = (id: string, fileSize: number): Screenshot =>
  ({ id, updatedAt: '2027-01-01T00:00:00Z', fileSize, mimeType: 'video/mp4' }) as Screenshot

beforeEach(() => {
  fake.entries.clear()
  ;(globalThis as { caches?: unknown }).caches = {
    open: async () => fake,
    delete: async () => {
      fake.entries.clear()
      return true
    },
  }
})

afterEach(() => {
  delete (globalThis as { caches?: unknown }).caches
})

describe('media cache', () => {
  test('miss returns null', async () => {
    expect(await getCachedMedia(item('1', 5))).toBeNull()
  })

  test('stored blob round-trips with its type', async () => {
    const blob = new Blob(['hello'], { type: 'video/mp4' })
    await storeMedia(item('1', 5), blob)
    const hit = await getCachedMedia(item('1', 5))
    expect(hit?.size).toBe(5)
    expect(hit?.type).toBe('video/mp4')
  })

  test('stored response carries explicit length/type headers for prune', async () => {
    await storeMedia(item('1', 5), new Blob(['hello'], { type: 'video/mp4' }))
    const [key] = [...fake.entries.keys()] as [string]
    const res = await fake.match(key)
    expect(res?.headers.get('content-length')).toBe('5')
    expect(res?.headers.get('content-type')).toBe('video/mp4')
  })

  test('size-mismatched entry is dropped, not returned', async () => {
    await storeMedia(item('1', 5), new Blob(['hello']))
    const [key] = [...fake.entries.keys()] as [string]
    fake.entries.set(key, new Response('hi')) // simulate a truncated entry
    expect(await getCachedMedia(item('1', 5))).toBeNull()
    expect(fake.entries.has(key)).toBe(false)
  })

  test('entries beyond the cap evict least recently used first', async () => {
    for (let i = 0; i < 24; i++) await storeMedia(item(String(i), 1), new Blob(['x']))
    // Touch item 0 so it is most-recent, then push past the cap.
    await getCachedMedia(item('0', 1))
    for (let i = 24; i < 28; i++) await storeMedia(item(String(i), 1), new Blob(['x']))
    expect(await getCachedMedia(item('0', 1))).not.toBeNull()
    expect(await getCachedMedia(item('1', 1))).toBeNull()
  })

  test('a store in flight during clear cannot resurrect the cache', async () => {
    const originalPut = fake.put.bind(fake)
    let release!: () => void
    const gate = new Promise<void>((resolve) => (release = resolve))
    fake.put = async (key, response) => {
      await gate
      return originalPut(key, response)
    }
    try {
      const storing = storeMedia(item('1', 5), new Blob(['hello']))
      const clearing = clearMediaCache()
      release()
      await Promise.all([storing, clearing])
    } finally {
      fake.put = originalPut
    }
    expect(fake.entries.size).toBe(0)
    expect(await getCachedMedia(item('1', 5))).toBeNull()
  })

  test('clearMediaCache empties the store', async () => {
    await storeMedia(item('1', 5), new Blob(['hello']))
    await clearMediaCache()
    expect(await getCachedMedia(item('1', 5))).toBeNull()
  })

  test('without Cache Storage every call is a safe no-op', async () => {
    delete (globalThis as { caches?: unknown }).caches
    await storeMedia(item('1', 5), new Blob(['hello']))
    expect(await getCachedMedia(item('1', 5))).toBeNull()
    await clearMediaCache()
  })
})
