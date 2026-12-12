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
              aria-label="Search anime, moments, characters, tags"
              @keydown.down.prevent="move(1)"
              @keydown.up.prevent="move(-1)"
              @keydown.enter.prevent="choose"
            />
            <kbd>Esc</kbd>
          </div>

          <div class="search__results" role="listbox" aria-label="Results">
            <button
              v-for="(r, i) in results"
              :key="r.type + r.id"
              class="result"
              role="option"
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

            <p v-if="q && !results.length" class="search__empty">No matches for "{{ q }}"</p>
            <p v-if="!q" class="search__empty">Type a title, tag, character or collection</p>
          </div>

          <footer class="search__foot">
            <span><kbd>↑</kbd><kbd>↓</kbd> navigate</span>
            <span><kbd>↵</kbd> open</span>
            <span><kbd>esc</kbd> close</span>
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
const input = ref<HTMLInputElement | null>(null)
const panel = ref<HTMLElement | null>(null)
const router = useRouter()

const close = () => {
  open.value = false
  q.value = ''
  results.value = []
  active.value = 0
}

const openSearch = () => {
  open.value = true
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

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
  else router.push('/gallery')
  close()
}

const move = (delta: number) => {
  if (!results.value.length) return
  active.value = (active.value + delta + results.value.length) % results.value.length
}

const choose = () => {
  const r = results.value[active.value]
  if (r) go(r)
}

const code = (r: SearchResult) => {
  const prefix = r.type === 'anime' ? 'AN' : r.type === 'collection' ? 'CL' : r.type === 'tag' ? 'TG' : 'AA'
  return catalogNo(r.id, prefix)
}

watch(q, async (value) => {
  active.value = 0
  if (!value.trim()) {
    results.value = []
    return
  }
  results.value = await api.search(value)
})

let returnFocus: HTMLElement | null = null

watch(open, async (isOpen) => {
  document.body.classList.toggle('is-locked', isOpen)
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
  z-index: var(--z-modal);
  display: grid;
  place-items: start center;
  padding: 12vh 16px 16px;
  background: rgba(0, 0, 0, 0.55);
}
.search__panel {
  width: 100%;
  max-width: 560px;
  overflow: hidden;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--r-5);
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.3);
}
.search__field {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 14px;
  height: 48px;
  border-bottom: 1px solid var(--line);
  color: var(--text-muted);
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
.search__field kbd,
.search__foot kbd {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  border: 1px solid var(--line);
  border-radius: var(--r-1);
  padding: 1px 5px;
}
.search__results {
  max-height: 50vh;
  overflow-y: auto;
  padding: 6px;
}
.result {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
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
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.search__empty {
  padding: 24px 12px;
  text-align: center;
  color: var(--text-muted);
  font-size: 13px;
}
.search__foot {
  display: flex;
  gap: 16px;
  padding: 8px 14px;
  border-top: 1px solid var(--line);
  font-size: 11px;
  color: var(--text-muted);
}
.search__foot span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.search-enter-active,
.search-leave-active {
  transition: opacity var(--dur-2) var(--ease);
}
.search-enter-active .search__panel,
.search-leave-active .search__panel {
  transition:
    opacity var(--dur-2) var(--ease),
    transform var(--dur-2) var(--ease);
}
.search-enter-from,
.search-leave-to {
  opacity: 0;
}
.search-enter-from .search__panel,
.search-leave-to .search__panel {
  opacity: 0;
  transform: translateY(6px);
}
</style>
