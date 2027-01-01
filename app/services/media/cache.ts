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

// In-memory recency (monotonic tick per hit/store) consulted by prune, so a
// hit never rewrites the cached body just to mark the entry recent. Session
// scoped by design: after a reload, insertion order is the fallback.
const recency = new Map<string, number>()
let tick = 0

// Generation guard for the sign-out race: clear increments the epoch and
// drains in-flight stores before deleting, so a store started before sign-out
// cannot recreate the cache after it was cleared.
let epoch = 0
const pending = new Set<Promise<void>>()

function available(): boolean {
  return typeof caches !== 'undefined'
}

function keyFor(item: Screenshot): string {
  const version = `${encodeURIComponent(item.updatedAt || '')}-${item.fileSize ?? 0}`
  return `https://aa-media.invalid/${item.id}/${version}`
}

function urlOf(key: Request | string): string {
  return typeof key === 'string' ? key : key.url
}

async function prune(cache: Cache): Promise<void> {
  const keys = await cache.keys()
  const entries = await Promise.all(
    keys.map(async (key) => {
      const res = await cache.match(key)
      return { key, url: urlOf(key), size: Number(res?.headers.get('content-length')) || 0 }
    }),
  )
  let total = entries.reduce((sum, e) => sum + e.size, 0)
  // Oldest-first by last hit/store; unseen entries count as oldest.
  const oldestFirst = [...entries].sort(
    (a, b) => (recency.get(a.url) ?? 0) - (recency.get(b.url) ?? 0),
  )
  let remaining = entries.length
  for (const entry of oldestFirst) {
    if (total <= MAX_BYTES && remaining <= MAX_ENTRIES) break
    await cache.delete(entry.key)
    recency.delete(entry.url)
    total -= entry.size
    remaining--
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
    const blob = await res.blob()
    // A size mismatch means a truncated/foreign entry: drop it and refetch.
    if (item.fileSize && blob.size !== item.fileSize) {
      await cache.delete(key).catch(() => undefined)
      return null
    }
    recency.set(key, ++tick)
    return item.mimeType && blob.type !== item.mimeType
      ? new Blob([blob], { type: item.mimeType })
      : blob
  } catch {
    return null
  }
}

async function store(item: Screenshot, blob: Blob, gen: number): Promise<void> {
  const cache = await caches.open(CACHE_NAME)
  if (gen !== epoch) return
  await cache.put(
    keyFor(item),
    new Response(blob, {
      // Explicit headers: prune accounts bytes from content-length, which a
      // constructed Response does not synthesise on its own.
      headers: {
        'content-length': String(blob.size),
        'content-type': blob.type || item.mimeType || 'application/octet-stream',
      },
    }),
  )
  recency.set(keyFor(item), ++tick)
  await prune(cache)
}

/** Store a played blob for instant revisits. Fire-and-forget by design. */
export async function storeMedia(item: Screenshot, blob: Blob): Promise<void> {
  if (!available() || blob.size === 0 || blob.size > MAX_BYTES) return
  const gen = epoch
  const run = store(item, blob, gen).catch(() => undefined)
  pending.add(run)
  void run.then(() => pending.delete(run))
}

/** Drop every cached media blob (on sign-out: it is private Drive content). */
export async function clearMediaCache(): Promise<void> {
  if (!available()) return
  epoch++
  recency.clear()
  // Await in-flight stores first: anything they wrote before the epoch check
  // (or are still writing) is then removed by the delete below, and anything
  // starting now sees the new epoch and aborts before writing.
  await Promise.allSettled([...pending])
  try {
    await caches.delete(CACHE_NAME)
  } catch {
    // Best effort only.
  }
}
