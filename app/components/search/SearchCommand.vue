<template>
  <Teleport to="body">
    <Transition name="search">
      <div
        v-if="open"
        class="search"
        role="dialog"
        aria-modal="true"
        aria-label="Search the archive"
        @click.self="close"
        @keydown.esc.stop="close"
        @keydown="trapTab"
      >
        <div ref="panel" class="search__panel">
          <div class="search__field">
            <Search :size="16" />
            <input
              ref="input"
              v-model="q"
              type="search"
              placeholder="Search"
              aria-label="Search anime, cuts, characters, tags"
              role="combobox"
              aria-expanded="true"
              aria-controls="search-listbox"
              aria-autocomplete="list"
              :aria-activedescendant="results.length ? `search-option-${active}` : undefined"
              @keydown.down.prevent="move(1)"
              @keydown.up.prevent="move(-1)"
              @keydown.enter.prevent="choose"
            />
            <kbd class="kbd">Esc</kbd>
          </div>

          <div class="search__results">
            <div
              id="search-listbox"
              role="listbox"
              aria-label="Results"
              :aria-busy="loading"
            >
              <button
                v-for="(r, i) in results"
                :id="`search-option-${i}`"
                :key="r.type + r.id"
                type="button"
                class="result"
                role="option"
                tabindex="-1"
                :aria-selected="i === active"
                :class="{ 'is-active': i === active }"
                @mouseenter="active = i"
                @click="go(r)"
              >
                <img v-if="r.thumbUrl" :src="r.thumbUrl" alt="" class="result__thumb" />
                <span v-else class="result__thumb result__thumb--icon"><Film :size="14" /></span>
                <span class="result__body">
                  <span class="result__title">{{ r.title }}</span>
                  <span class="result__sub">
                    {{ r.type }}<template v-if="r.subtitle"> · {{ r.subtitle }}</template>
                  </span>
                </span>
                <span class="result__code">{{ code(r) }}</span>
              </button>
            </div>

            <p v-if="loading" class="search__empty" role="status">Searching…</p>
            <p v-else-if="error" class="search__empty search__empty--error" role="status">
              {{ error }}
            </p>
            <p
              v-else-if="q.trim() && !results.length"
              class="search__empty"
              role="status"
            >
              No matches for “{{ q.trim() }}”
            </p>
            <p v-else-if="!q.trim()" class="search__empty">
              Type a title, tag, character or collection
            </p>
          </div>

          <footer class="search__foot">
            <span><kbd class="kbd">↑</kbd><kbd class="kbd">↓</kbd> navigate</span>
            <span><kbd class="kbd">↵</kbd> open</span>
            <span><kbd class="kbd">esc</kbd> close</span>
          </footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { Search, Film } from '@lucide/vue'
import { useRouter } from 'vue-router'
import { api } from '~/services/api/client'
import type { SearchResult } from '~/services/api/types'
import { catalogNo } from '~/utils/catalog'

const open = ref(false)
const q = ref('')
const results = ref<SearchResult[]>([])
const active = ref(0)
const loading = ref(false)
const error = ref('')
const input = ref<HTMLInputElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const router = useRouter()

// Monotonic request id: a slow response for "a" must never land after the
// response for "ab" and repaint stale results.
let requestId = 0
let debounce: ReturnType<typeof setTimeout> | undefined

const close = () => {
  open.value = false
  q.value = ''
  results.value = []
  active.value = 0
  error.value = ''
  loading.value = false
}

const openSearch = () => {
  open.value = true
}

// Result rows are driven by arrow keys and are never in the tab order, so the
// trap only ever has the field to hold on to.
const FOCUSABLE =
  'a[href], button:not([disabled]):not([tabindex="-1"]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

const trapTab = (e: KeyboardEvent) => {
  if (e.key !== 'Tab') return
  const nodes = panel.value?.querySelectorAll<HTMLElement>(FOCUSABLE)
  if (!nodes?.length) return
  const first = nodes[0]!
  const last = nodes[nodes.length - 1]!
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault()
    last.focus()
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault()
    first.focus()
  }
}

const go = (r: SearchResult) => {
  if (r.type === 'anime') router.push(`/anime/${r.id}`)
  else if (r.type === 'collection') router.push('/collections')
  else if (r.type === 'screenshot') router.push({ path: '/gallery', query: { cut: r.id } })
  else router.push('/gallery')
  close()
}

const move = (delta: number) => {
  if (!results.value.length) return
  active.value = (active.value + delta + results.value.length) % results.value.length
  // Keep the highlighted row inside the scrolling list, so the visible row and
  // the announced active descendant never disagree.
  void nextTick(() => {
    document
      .getElementById(`search-option-${active.value}`)
      ?.scrollIntoView({ block: 'nearest' })
  })
}

const choose = () => {
  if (loading.value) return
  const r = results.value[active.value]
  if (r) go(r)
}

const code = (r: SearchResult) => {
  const prefix = r.type === 'anime' ? 'AN' : r.type === 'collection' ? 'CL' : r.type === 'tag' ? 'TG' : 'CUT'
  return catalogNo(r.id, prefix)
}

watch(q, (value) => {
  const term = value.trim()
  active.value = 0
  error.value = ''
  clearTimeout(debounce)
  const id = ++requestId
  if (!term) {
    results.value = []
    loading.value = false
    return
  }
  // Never leave the previous query's rows actionable under "Searching…": a tap
  // or Enter would open a result for the text that was just replaced.
  results.value = []
  loading.value = true
  debounce = setTimeout(async () => {
    try {
      const found = await api.search(value)
      if (id !== requestId) return
      results.value = found ?? []
    } catch {
      if (id !== requestId) return
      results.value = []
      error.value = 'Couldn’t reach the archive. Check your connection and try again.'
    } finally {
      if (id === requestId) loading.value = false
    }
  }, 300)
})

let returnFocus: HTMLElement | null = null

watch(open, async (isOpen) => {
  if (import.meta.client) document.body.classList.toggle('is-locked', isOpen)
  if (isOpen) {
    returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    await nextTick()
    input.value?.focus()
  } else {
    // Hand focus back to whatever opened the palette. Otherwise closing from
    // inside another dialog strands focus on body, where that dialog's Tab trap
    // can no longer see it and the next Tab moves behind the open modal.
    returnFocus?.focus()
    returnFocus = null
  }
})

const onKeydown = (e: KeyboardEvent) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    open.value = true
  }
  if (e.key === 'Escape' && open.value) close()
}

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('aa:open-search', openSearch)
})

onUnmounted(() => {
  clearTimeout(debounce)
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('aa:open-search', openSearch)
  document.body.classList.remove('is-locked')
})

defineExpose({ open })
</script>

<style scoped>
.search {
  position: fixed;
  inset: 0;
  z-index: var(--z-palette);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: calc(12vh + env(safe-area-inset-top)) max(16px, env(safe-area-inset-right)) 16px
    max(16px, env(safe-area-inset-left));
  background: var(--scrim);
}
.search__panel {
  /* The list is the only part that scrolls: the field and the key hints stay
     pinned, and 100% of the padded backdrop caps the panel at any dvh. */
  display: flex;
  flex-direction: column;
  width: 100%;
  max-width: 560px;
  max-height: 100%;
  overflow: hidden;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow-lg);
}
.search__field {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
  padding: 0 14px;
  height: 48px;
  border-bottom: 1px solid var(--line);
  color: var(--text-muted);
  transition: box-shadow var(--dur-1) var(--ease);
}
/* The field has no box of its own, so the ring is drawn around the row. */
.search__field:focus-within {
  box-shadow: inset 0 0 0 2px var(--accent);
}
.search__field input {
  flex: 1;
  min-width: 0;
  height: 100%;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text);
  font-size: 14px;
}
.search__field input::placeholder {
  color: var(--text-muted);
}
.search__field input::-webkit-search-cancel-button {
  display: none;
}
.search__results {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 6px;
}
.result {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 52px;
  padding: 8px 10px;
  border: none;
  border-radius: var(--r-3);
  background: transparent;
  color: var(--text);
  text-align: left;
  cursor: pointer;
}
.result.is-active {
  background: var(--elevated);
}
.result__thumb {
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  object-fit: cover;
  border-radius: var(--r-2);
  border: 1px solid var(--line);
}
.result__thumb--icon {
  display: grid;
  place-items: center;
  color: var(--text-muted);
  background: var(--elevated);
}
.result__body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}
.result__title {
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.result__sub {
  font-size: 11px;
  color: var(--text-muted);
  text-transform: capitalize;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.result__code {
  flex-shrink: 0;
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.search__empty {
  padding: 24px 12px;
  text-align: center;
  color: var(--text-muted);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.search__empty--error {
  color: var(--danger);
}
.search__foot {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  flex-shrink: 0;
  padding: 8px 14px;
  border-top: 1px solid var(--line);
  font-size: 11px;
  color: var(--text-muted);
}
.search__foot span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}
.search-enter-active,
.search-leave-active {
  transition: opacity var(--dur-2) var(--ease);
}
.search-enter-active .search__panel,
.search-leave-active .search__panel {
  transition: opacity var(--dur-2) var(--ease);
}
.search-enter-from,
.search-leave-to {
  opacity: 0;
}
.search-enter-from .search__panel,
.search-leave-to .search__panel {
  opacity: 0;
}

/* Phones: 8vh keeps the panel off the top edge and the gutters stay slim. */
@media (max-width: 479px) {
  .search {
    padding: calc(8vh + env(safe-area-inset-top)) max(8px, env(safe-area-inset-right))
      calc(8px + env(safe-area-inset-bottom)) max(8px, env(safe-area-inset-left));
  }
  .search__foot {
    padding: 8px 10px;
  }
}

/* Below 360px the catalog number would leave the title about a dozen glyphs. */
@media (max-width: 359px) {
  .result {
    gap: 10px;
    padding: 8px;
  }
  .result__code {
    display: none;
  }
}
</style>
