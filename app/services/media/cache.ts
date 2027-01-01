import type { Screenshot } from '~/services/api/types'

/**
 * Cache-aside store for played video/audio blobs.
 *
 * The viewer downloads the whole file from Drive into a Blob before playing,
 * so the bytes are already in hand: the first play stores a copy here and
 * every revisit plays instantly from cache, with the Drive fetch kept purely
 * as the miss fallback. Entries are keyed by screenshot id + updatedAt +
 * fileSize (stable), never by the expiring signed media URL.
 *
 * Every function swallows storage failures: caching must never break or
 * block playback (private mode, quota exceeded, no Cache Storage support).
 */

const CACHE_NAME = 'aa-media-v1'
const MAX_BYTES = 256 * 1024 * 1024
const MAX_ENTRIES = 24

function available(): boolean {
  return typeof caches !== 'undefined'
}

function keyFor(item: Screenshot): string {
  const version = `${encodeURIComponent(item.updatedAt || '')}-${item.fileSize ?? 0}`
  return `https://aa-media.invalid/${item.id}/${version}`
}

async function prune(cache: Cache): Promise<void> {
  const keys = await cache.keys()
  let total = 0
  const sizes = await Promise.all(
    keys.map(async (key) => {
      const res = await cache.match(key)
      const size = Number(res?.headers.get('content-length')) || 0
      total += size
      return size
    }),
  )
  // keys() is insertion-ordered, so index 0 is the least recently stored.
  let idx = 0
  while (idx < keys.length && (total > MAX_BYTES || keys.length - idx > MAX_ENTRIES)) {
    await cache.delete(keys[idx]!)
    total -= sizes[idx]!
    idx++
  }
}

/** Cached blob for this item, or null on miss/unavailable/corrupt entry. */
export async function getCachedMedia(item: Screenshot): Promise<Blob | null> {
  if (!available()) return null
  try {
    const cache = await caches.open(CACHE_NAME)
    const key = keyFor(item)
    const res = await cache.match(key)
    if (!res) return null
    const copy = res.clone()
    const blob = await res.blob()
    // A size mismatch means a truncated/foreign entry: drop it and refetch.
    if (item.fileSize && blob.size !== item.fileSize) {
      await cache.delete(key).catch(() => undefined)
      return null
    }
    // Refresh recency (delete + re-put moves the key to the newest end).
    void cache
      .delete(key)
      .then(() => cache.put(key, copy))
      .catch(() => undefined)
    return item.mimeType && blob.type !== item.mimeType
      ? new Blob([blob], { type: item.mimeType })
      : blob
  } catch {
    return null
  }
}

/** Store a played blob for instant revisits. Fire-and-forget by design. */
export async function storeMedia(item: Screenshot, blob: Blob): Promise<void> {
  if (!available() || blob.size === 0 || blob.size > MAX_BYTES) return
  try {
    const cache = await caches.open(CACHE_NAME)
    const key = keyFor(item)
    await cache.put(key, new Response(blob))
    await prune(cache)
  } catch {
    // Quota/full/private mode: playback already has the blob in memory.
  }
}

/** Drop every cached media blob (on sign-out: it is private Drive content). */
export async function clearMediaCache(): Promise<void> {
  if (!available()) return
  try {
    await caches.delete(CACHE_NAME)
  } catch {
    // Best effort only.
  }
}
