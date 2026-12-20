/* Shared helpers for the explorer-style sort/group toolbars on the library and
   series pages: timestamps, buckets and stable collation. */

export type SortDir = 'asc' | 'desc'

export const stamp = (iso: string) => {
  const value = Date.parse(iso)
  return Number.isNaN(value) ? 0 : value
}

export const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' })

export const DATE_BUCKETS = [
  'Today',
  'Yesterday',
  'Last week',
  'Earlier this month',
  'Last month',
  'Earlier this year',
  'Long ago',
]

export const SIZE_BUCKETS = [
  'Unknown size',
  'Tiny (under 100 KB)',
  'Small (100 KB – 1 MB)',
  'Medium (1–16 MB)',
  'Large (16–128 MB)',
  'Huge (128 MB and up)',
]

const dayMs = 86400000

export const dateBucket = (iso: string): string => {
  const t = stamp(iso)
  if (!t) return 'Long ago'
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  if (t >= today) return 'Today'
  if (t >= today - dayMs) return 'Yesterday'
  if (t >= today - 7 * dayMs) return 'Last week'
  const monthStart = new Date(now.getFullYear(), now.getMonth(), 1).getTime()
  if (t >= monthStart) return 'Earlier this month'
  const lastMonthStart = new Date(now.getFullYear(), now.getMonth() - 1, 1).getTime()
  if (t >= lastMonthStart) return 'Last month'
  const yearStart = new Date(now.getFullYear(), 0, 1).getTime()
  if (t >= yearStart) return 'Earlier this year'
  return 'Long ago'
}

export const sizeBucket = (bytes?: number | null): string => {
  if (!bytes || bytes <= 0) return SIZE_BUCKETS[0]!
  if (bytes < 100 * 1024) return SIZE_BUCKETS[1]!
  if (bytes < 1024 * 1024) return SIZE_BUCKETS[2]!
  if (bytes < 16 * 1024 * 1024) return SIZE_BUCKETS[3]!
  if (bytes < 128 * 1024 * 1024) return SIZE_BUCKETS[4]!
  return SIZE_BUCKETS[5]!
}

export const alphaBucket = (text: string): string => {
  const first = text.trim().charAt(0).toUpperCase()
  return /^[A-Z]$/.test(first) ? first : '#'
}

export const timecodeSeconds = (raw?: string | null): number | null => {
  const text = (raw || '').trim()
  if (!text) return null
  const parts = text.split(':')
  if (!parts.length || parts.length > 3) return null
  let total = 0
  for (const part of parts) {
    if (!/^\d+$/.test(part)) return null
    total = total * 60 + Number(part)
  }
  return total
}

const formatClock = (seconds: number): string => {
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  const secs = seconds % 60
  const mm = String(minutes).padStart(2, '0')
  const ss = String(secs).padStart(2, '0')
  return hours > 0 ? `${String(hours).padStart(2, '0')}:${mm}:${ss}` : `${mm}:${ss}`
}

// The episode timestamp is free-form, so grouping walks it in five-minute
// blocks: "00:00–04:59", "05:00–09:59", …
const TIMECODE_BLOCK = 300
export const timecodeBucket = (raw?: string | null): string => {
  const seconds = timecodeSeconds(raw)
  if (seconds === null) return 'No timecode'
  const low = Math.floor(seconds / TIMECODE_BLOCK) * TIMECODE_BLOCK
  return `${formatClock(low)}–${formatClock(low + TIMECODE_BLOCK - 1)}`
}

/* Canonical group order is ascending for every bucket kind (oldest date first,
   smallest size first, '#' before A–Z, values collated); a descending sort
   flips the whole group list, matching Windows Explorer. */
export const orderedGroupKeys = (
  buckets: Map<string, unknown>,
  kind: 'date' | 'size' | 'alpha' | 'value' | 'timecode',
  dir: SortDir,
): string[] => {
  let order: string[]
  if (kind === 'date') order = [...DATE_BUCKETS].reverse().filter((key) => buckets.has(key))
  else if (kind === 'size') order = SIZE_BUCKETS.filter((key) => buckets.has(key))
  else if (kind === 'timecode') {
    const start = (key: string) =>
      key === 'No timecode' ? -1 : (timecodeSeconds(key.split('–')[0]) ?? 0)
    order = [...buckets.keys()].sort((a, b) => start(a) - start(b))
  } else if (kind === 'alpha') {
    order = [...buckets.keys()].sort((a, b) => {
      if (a === '#') return -1
      if (b === '#') return 1
      return a.localeCompare(b)
    })
  } else {
    order = [...buckets.keys()].sort((a, b) => collator.compare(a, b))
  }
  return dir === 'desc' ? [...order].reverse() : order
}
