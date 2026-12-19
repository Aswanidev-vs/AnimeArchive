<template>
  <div ref="fieldEl" class="series-field">
    <label class="series-field__label" :for="inputId">
      Series Name <span class="req">*</span>
    </label>
    <div class="series-field__box">
      <input
        :id="inputId"
        :value="modelValue"
        class="field series-field__input"
        type="text"
        role="combobox"
        aria-autocomplete="list"
        aria-required="true"
        :aria-expanded="panelVisible"
        :aria-controls="panelVisible && results.length ? listboxId : undefined"
        :aria-activedescendant="activeOptionId"
        :aria-busy="loading"
        placeholder="Search AniList or type any name"
        autocomplete="off"
        spellcheck="false"
        @input="onInput"
        @click="onClick"
        @focus="onFocus"
        @blur="onBlur"
        @keydown="onKeydown"
      />
      <LoaderCircle v-if="loading" :size="14" class="series-field__spinner" aria-hidden="true" />
      <Search v-else :size="14" class="series-field__icon" aria-hidden="true" />
    </div>

    <div
      v-if="panelVisible"
      class="series-menu"
      :class="{ 'series-menu--up': menuUp }"
      :style="menuMaxHeight !== null ? { maxHeight: `${menuMaxHeight}px` } : undefined"
    >
      <ul
        v-if="results.length"
        :id="listboxId"
        class="series-menu__list"
        role="listbox"
        aria-label="AniList series suggestions"
      >
        <li
          v-for="(item, index) in results"
          :id="optionId(index)"
          :key="item.id"
          class="series-opt"
          :class="{ 'is-active': index === activeIndex }"
          role="option"
          :aria-selected="index === activeIndex"
          @mouseenter="activeIndex = index"
          @mousedown.prevent
          @click="choose(item)"
        >
          <span class="series-opt__top">
            <span class="series-opt__title">{{ item.title }}</span>
            <span v-if="item.formatLabel" class="series-opt__badge">{{ item.formatLabel }}</span>
          </span>
          <span v-if="alternateTitle(item) || metaText(item)" class="series-opt__bottom">
            <span class="series-opt__alt">{{ alternateTitle(item) }}</span>
            <span v-if="metaText(item)" class="series-opt__meta">{{ metaText(item) }}</span>
          </span>
        </li>
      </ul>
      <p v-else-if="query.length < MIN_QUERY_LENGTH" class="series-menu__state">
        Keep typing to search AniList — or use any custom name.
      </p>
      <p v-else-if="loading" class="series-menu__state">
        <LoaderCircle :size="12" class="series-field__spinner" aria-hidden="true" />
        Searching AniList…
      </p>
      <p v-else-if="error" class="series-menu__state series-menu__state--error">
        {{ error }}
      </p>
      <p v-else class="series-menu__state">
        No AniList matches for “{{ query }}”. You can still use this name.
      </p>
    </div>

    <p class="sr-only" role="status" aria-live="polite">{{ statusMessage }}</p>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { LoaderCircle, Search } from '@lucide/vue'
import {
  getCachedSeries,
  searchAnimeSeries,
  type AnimeSeriesSuggestion,
} from '~/services/anilist'

const props = defineProps<{
  modelValue: string
  itemId: string
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string]
  select: [suggestion: AnimeSeriesSuggestion]
}>()

const MIN_QUERY_LENGTH = 2
const DEBOUNCE_MS = 300

const uid = useId()
const inputId = `${uid}-series-input`
const listboxId = `${uid}-series-list`
const optionId = (index: number) => `${uid}-series-option-${index}`

const open = ref(false)
const results = ref<AnimeSeriesSuggestion[]>([])
const loading = ref(false)
const error = ref('')
const activeIndex = ref(-1)
const fieldEl = ref<HTMLElement | null>(null)
const menuUp = ref(false)
const menuMaxHeight = ref<number | null>(null)
// Roughly the height the panel needs before it starts scrolling.
const MENU_MIN_SPACE = 200
// The panel lives inside the modal body, a scrollport that would clip a menu
// hung below the input near the bottom of the form — flip it above instead.
const MENU_MAX_HEIGHT = 280
const MENU_GAP = 4

const clipAncestor = (el: HTMLElement): HTMLElement | null => {
  let node = el.parentElement
  while (node && node !== document.body) {
    const style = getComputedStyle(node)
    if (style.overflowY !== 'visible' || style.overflowX !== 'visible') return node
    node = node.parentElement
  }
  return null
}

const placeMenu = () => {
  const el = fieldEl.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  const clip = clipAncestor(el)
  const bounds = clip ? clip.getBoundingClientRect() : { top: 0, bottom: window.innerHeight }
  // Rooms are measured against the scrollport that actually clips the menu,
  // not the modal panel — the body's own overflow hides anything past it.
  const below = bounds.bottom - rect.bottom - MENU_GAP
  const above = rect.top - bounds.top - MENU_GAP
  menuUp.value = below < MENU_MIN_SPACE && above > below
  const room = menuUp.value ? above : below
  // Never force a floor larger than the room: an 88px menu in a 40px gap would
  // spill past the clip edge again. Stay fitted and scrollable instead.
  menuMaxHeight.value = Math.max(
    0,
    Math.round(Math.min(MENU_MAX_HEIGHT, window.innerHeight * 0.5, room)),
  )
}

const onViewportChange = () => {
  if (panelVisible.value) placeMenu()
}

let timer: ReturnType<typeof setTimeout> | undefined
let controller: AbortController | null = null
let requestSeq = 0

const query = computed(() => props.modelValue.trim())
const panelVisible = computed(() => open.value && query.value.length > 0)
watch(panelVisible, (visible) => {
  if (visible) void nextTick(placeMenu)
})
const activeOptionId = computed(() =>
  activeIndex.value >= 0 && activeIndex.value < results.value.length
    ? optionId(activeIndex.value)
    : undefined,
)

const cancelPending = (): number => {
  if (timer !== undefined) {
    clearTimeout(timer)
    timer = undefined
  }
  if (controller) {
    controller.abort()
    controller = null
  }
  loading.value = false
  requestSeq += 1
  return requestSeq
}

const resetState = () => {
  cancelPending()
  results.value = []
  error.value = ''
  activeIndex.value = -1
}

const dismiss = () => {
  open.value = false
  resetState()
}

const isAbortError = (err: unknown): boolean =>
  typeof err === 'object' &&
  err !== null &&
  'name' in err &&
  (err as { name?: unknown }).name === 'AbortError'

const searchFor = (rawQuery: string, delay: number) => {
  const seq = cancelPending()
  const raw = rawQuery.trim().replace(/\s+/g, ' ')
  activeIndex.value = -1

  if (raw.length < MIN_QUERY_LENGTH) {
    results.value = []
    error.value = ''
    return
  }

  const cached = getCachedSeries(raw)
  if (cached) {
    results.value = cached
    error.value = ''
    return
  }

  results.value = []
  error.value = ''
  loading.value = true

  const requestItemId = props.itemId
  timer = setTimeout(() => {
    timer = undefined
    if (seq !== requestSeq || requestItemId !== props.itemId) return

    const ctrl = new AbortController()
    controller = ctrl
    void (async () => {
      try {
        const list = await searchAnimeSeries(raw, ctrl.signal)
        if (seq !== requestSeq || requestItemId !== props.itemId) return
        results.value = list
        error.value = ''
      } catch (err) {
        if (seq !== requestSeq || requestItemId !== props.itemId) return
        if (isAbortError(err)) return
        results.value = []
        error.value = 'AniList is unavailable right now — you can still type any name.'
      } finally {
        if (seq === requestSeq && requestItemId === props.itemId) {
          loading.value = false
          if (controller === ctrl) controller = null
        }
      }
    })()
  }, delay)
}

const onInput = (event: Event) => {
  const value = (event.target as HTMLInputElement).value
  emit('update:modelValue', value)
  if (!value.trim()) {
    open.value = false
    resetState()
    return
  }
  open.value = true
  searchFor(value, DEBOUNCE_MS)
}

const onFocus = () => {
  if (!query.value) return
  open.value = true
  if (query.value.length >= MIN_QUERY_LENGTH) searchFor(props.modelValue, 0)
}

const onClick = () => {
  if (open.value || !query.value) return
  open.value = true
  if (query.value.length >= MIN_QUERY_LENGTH) searchFor(props.modelValue, 0)
}

const onBlur = () => {
  dismiss()
}

const scrollActiveIntoView = () => {
  void nextTick(() => {
    const id = activeOptionId.value
    if (id) document.getElementById(id)?.scrollIntoView({ block: 'nearest' })
  })
}

const onKeydown = (event: KeyboardEvent) => {
  if (event.isComposing) return

  if (event.key === 'ArrowDown') {
    if (!open.value) {
      if (!query.value) return
      event.preventDefault()
      open.value = true
      if (query.value.length >= MIN_QUERY_LENGTH) searchFor(props.modelValue, 0)
      return
    }
    if (!results.value.length) return
    event.preventDefault()
    activeIndex.value =
      activeIndex.value >= results.value.length - 1 ? 0 : activeIndex.value + 1
    scrollActiveIntoView()
    return
  }

  if (event.key === 'ArrowUp') {
    if (!panelVisible.value || !results.value.length) return
    event.preventDefault()
    activeIndex.value =
      activeIndex.value <= 0 ? results.value.length - 1 : activeIndex.value - 1
    scrollActiveIntoView()
    return
  }

  if (event.key === 'Enter') {
    const picked =
      panelVisible.value && activeIndex.value >= 0 ? results.value[activeIndex.value] : undefined
    if (picked) {
      event.preventDefault()
      event.stopPropagation()
      choose(picked)
    }
    return
  }

  if (event.key === 'Escape') {
    if (panelVisible.value || open.value) {
      event.preventDefault()
      event.stopPropagation()
      dismiss()
    }
    return
  }

  if (event.key === 'Tab' && open.value) {
    dismiss()
  }
}

const alternateTitle = (item: AnimeSeriesSuggestion): string => {
  const seen = new Set([item.title])
  const parts: string[] = []
  for (const candidate of [item.romaji, item.native, item.english]) {
    if (candidate && !seen.has(candidate)) {
      seen.add(candidate)
      parts.push(candidate)
    }
  }
  return parts.join(' · ')
}

const metaText = (item: AnimeSeriesSuggestion): string => {
  const parts: string[] = []
  if (item.seasonYear) parts.push(String(item.seasonYear))
  if (item.episodes) parts.push(`${item.episodes} ep`)
  return parts.join(' · ')
}

const choose = (suggestion: AnimeSeriesSuggestion) => {
  emit('update:modelValue', suggestion.title)
  emit('select', suggestion)
  dismiss()
}

const statusMessage = computed(() => {
  if (!panelVisible.value) return ''
  if (query.value.length < MIN_QUERY_LENGTH) return 'Type at least two characters to search AniList.'
  if (loading.value) return 'Searching AniList.'
  if (error.value) return error.value
  if (!results.value.length) return 'No AniList matches. You can still use a custom series name.'
  return `${results.value.length} AniList suggestions available.`
})

onBeforeUnmount(() => {
  cancelPending()
  window.removeEventListener('resize', onViewportChange)
  document.removeEventListener('scroll', onViewportChange, true)
})

onMounted(() => {
  // The modal body scrolls and the window resizes: both move the input inside
  // its scrollport, so the menu has to re-decide where it fits.
  window.addEventListener('resize', onViewportChange)
  document.addEventListener('scroll', onViewportChange, true)
})
</script>

<style scoped>
.series-field {
  position: relative;
  z-index: 5;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.series-field__label {
  font-size: 11px;
  font-weight: 500;
  line-height: 14px;
  color: var(--text-muted);
}
.req {
  color: var(--danger);
}
.series-field__box {
  position: relative;
  display: flex;
}
.series-field__input {
  width: 100%;
  height: 36px;
  padding-right: 30px;
  font-size: 12px;
}
.series-field__icon,
.series-field__spinner {
  position: absolute;
  top: 50%;
  right: 10px;
  transform: translateY(-50%);
  color: var(--text-muted);
  pointer-events: none;
}
.series-field__spinner {
  animation: series-spin 800ms linear infinite;
}
.series-menu {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  z-index: 10;
  max-height: min(280px, 50vh);
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 4px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-field);
  background: var(--surface);
  box-shadow: var(--shadow-lg);
}
.series-menu--up {
  top: auto;
  bottom: calc(100% + 4px);
}
.series-menu__list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.series-menu__state {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  padding: 8px 9px;
  font-size: 12px;
  line-height: 16px;
  color: var(--text-muted);
}
.series-menu__state .series-field__spinner {
  position: static;
  transform: none;
  animation-name: series-spin-inline;
}
.series-menu__state--error {
  color: var(--text-2);
}
.series-opt {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 7px 9px;
  border-radius: var(--r-2);
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease);
}
.series-opt.is-active,
.series-opt:hover {
  background: var(--elevated);
}
.series-opt__top {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.series-opt__title {
  flex: 0 1 auto;
  min-width: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.series-opt__badge {
  flex: 0 0 auto;
  padding: 1px 6px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--elevated);
  color: var(--text-2);
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  letter-spacing: 0.02em;
  text-transform: uppercase;
}
.series-opt.is-active .series-opt__badge,
.series-opt:hover .series-opt__badge {
  background: var(--raised);
  border-color: var(--line-strong);
}
.series-opt__bottom {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}
.series-opt__alt {
  flex: 1 1 auto;
  min-width: 0;
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.series-opt__meta {
  flex: 0 0 auto;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
@keyframes series-spin {
  to {
    transform: translateY(-50%) rotate(360deg);
  }
}
@keyframes series-spin-inline {
  to {
    transform: rotate(360deg);
  }
}
/* Touch: the field and every suggestion row clear 44px so the list is usable
   inside the upload / edit modals on a phone. */
@media (hover: none) {
  .series-field__input {
    height: 44px;
  }
  .series-opt {
    min-height: 44px;
    justify-content: center;
    padding: 6px 10px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .series-field__spinner {
    animation: none;
  }
}
</style>
