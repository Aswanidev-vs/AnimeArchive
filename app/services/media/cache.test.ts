import { afterEach, beforeEach, describe, expect, test } from 'bun:test'
import { clearMediaCache, getCachedMedia, storeMedia } from './cache'
import type { Screenshot } from '~/services/api/types'

// Minimal in-memory CacheStorage stand-in: bodies are stored as blobs and a
// fresh Response is handed out per match, mirroring real clone semantics.
class FakeCache {
  entries = new Map<string, Blob>()

  async match(key: string | Request): Promise<Response | undefined> {
    const blob = this.entries.get(String(key))
    if (!blob) return undefined
    return new Response(blob, {
      headers: { 'content-length': String(blob.size), 'content-type': blob.type },
    })
  }

  async put(key: string | Request, response: Response): Promise<void> {
    this.entries.set(String(key), await response.blob())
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

const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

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

  test('size-mismatched entry is dropped, not returned', async () => {
    await storeMedia(item('1', 5), new Blob(['hello']))
    const [key] = [...fake.entries.keys()] as [string]
    fake.entries.set(key, new Blob(['hi'])) // simulate a truncated entry
    expect(await getCachedMedia(item('1', 5))).toBeNull()
    expect(fake.entries.has(key)).toBe(false)
  })

  test('entries beyond the cap evict least recently used first', async () => {
    for (let i = 0; i < 24; i++) await storeMedia(item(String(i), 1), new Blob(['x']))
    // Touch item 0 so it becomes most-recent, then push past the cap.
    await getCachedMedia(item('0', 1))
    await flush()
    for (let i = 24; i < 28; i++) await storeMedia(item(String(i), 1), new Blob(['x']))
    expect(await getCachedMedia(item('0', 1))).not.toBeNull()
    expect(await getCachedMedia(item('1', 1))).toBeNull()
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
