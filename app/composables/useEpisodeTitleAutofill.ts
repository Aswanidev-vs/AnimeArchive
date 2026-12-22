import { computed, onUnmounted, ref, type ComputedRef, type Ref } from 'vue'
import {
  resolveEpisodeTitle,
  type EpisodeTitleContext,
} from '~/services/episode-titles'

export type EpisodeTitleStatus = 'idle' | 'loading' | 'found' | 'miss' | 'manual'

export interface EpisodeTitleAutofillSnapshot {
  dirty: boolean
  lastAutoTitle: string
  appliedKey: string
}

export interface EpisodeTitleLookupContext extends EpisodeTitleContext {
  episodeNumber?: number | null
}

/**
 * Auto-fill an episode-title field without ever clobbering manual edits.
 *
 * The field's `@input` handler calls `onManualInput()` (programmatic fills
 * never fire it), which makes the session dirty: later lookups leave the
 * value alone. While clean, changing series/season/episode refills from the
 * lookup; a value left over from a previous episode is cleared first so a
 * miss never keeps a stale title.
 */
export function useEpisodeTitleAutofill(options: {
  getValue: () => string
  setValue: (value: string) => void
  getContext: () => EpisodeTitleLookupContext
}): {
  status: Ref<EpisodeTitleStatus>
  hint: ComputedRef<string>
  onManualInput: () => void
  scheduleRefresh: () => void
  refresh: () => Promise<void>
  prime: (initial: string) => void
  reset: () => void
  snapshot: () => EpisodeTitleAutofillSnapshot
  restore: (saved: EpisodeTitleAutofillSnapshot | undefined) => void
} {
  const status = ref<EpisodeTitleStatus>('idle')
  const hint = computed(() =>
    status.value === 'loading'
      ? 'Looking up episode title…'
      : status.value === 'miss'
        ? 'No episode title found — enter it manually.'
        : '',
  )

  let dirty = false
  let lastAutoTitle = ''
  let appliedKey = ''
  let seq = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  let controller: AbortController | null = null

  const keyFor = (ctx: EpisodeTitleLookupContext) =>
    `${ctx.malId ?? ctx.anilistId ?? ctx.seriesName ?? ''}:${ctx.season ?? 1}:${ctx.episodeNumber ?? ''}`

  const stopTimer = () => {
    if (timer) {
      clearTimeout(timer)
      timer = undefined
    }
  }
  const abortPending = () => {
    controller?.abort()
    controller = null
  }

  const onManualInput = () => {
    dirty = true
    stopTimer()
    abortPending()
    seq += 1
    status.value = 'manual'
  }

  const prime = (initial: string) => {
    stopTimer()
    abortPending()
    seq += 1
    dirty = false
    lastAutoTitle = initial
    // Only pin the context when an existing title is being protected;
    // an empty prime must still allow the first lookup to run.
    appliedKey = initial ? keyFor(options.getContext()) : ''
    status.value = initial ? 'found' : 'idle'
  }

  const reset = () => {
    stopTimer()
    abortPending()
    seq += 1
    dirty = false
    lastAutoTitle = ''
    appliedKey = ''
    status.value = 'idle'
  }

  const snapshot = (): EpisodeTitleAutofillSnapshot => ({
    dirty,
    lastAutoTitle,
    appliedKey,
  })

  const restore = (saved: EpisodeTitleAutofillSnapshot | undefined) => {
    stopTimer()
    abortPending()
    seq += 1
    dirty = saved?.dirty ?? false
    lastAutoTitle = saved?.lastAutoTitle ?? ''
    appliedKey = saved?.appliedKey ?? ''
    status.value = dirty ? 'manual' : lastAutoTitle ? 'found' : 'idle'
  }

  const refresh = async () => {
    if (dirty) return
    const ctx = options.getContext()
    const episodeNumber = Number(ctx.episodeNumber)
    const current = options.getValue().trim()
    const key = keyFor(ctx)
    if (key === appliedKey && current === lastAutoTitle) return
    if (current && current !== lastAutoTitle) {
      dirty = true
      status.value = 'manual'
      return
    }
    // A stale auto-filled title from another episode must not survive a miss.
    if (current && current === lastAutoTitle && key !== appliedKey) {
      options.setValue('')
    }
    if (!Number.isInteger(episodeNumber) || episodeNumber < 1) return

    const mySeq = ++seq
    abortPending()
    const ctrl = new AbortController()
    controller = ctrl
    status.value = 'loading'
    const resolved = await resolveEpisodeTitle(ctx, episodeNumber, ctrl.signal)
    if (mySeq !== seq || ctrl.signal.aborted) return
    if (resolved?.title) {
      options.setValue(resolved.title)
      lastAutoTitle = resolved.title
      appliedKey = key
      status.value = 'found'
    } else {
      status.value = 'miss'
    }
    if (controller === ctrl) controller = null
  }

  const scheduleRefresh = () => {
    stopTimer()
    timer = setTimeout(() => {
      void refresh()
    }, 300)
  }

  onUnmounted(() => {
    stopTimer()
    abortPending()
  })

  return { status, hint, onManualInput, scheduleRefresh, refresh, prime, reset, snapshot, restore }
}
