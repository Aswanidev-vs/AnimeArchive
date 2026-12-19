<template>
  <div ref="root" class="filters">
    <div class="dd">
      <button
        class="filter"
        type="button"
        aria-haspopup="listbox"
        :aria-expanded="openDd === 'anime'"
        @click="toggle('anime')"
      >
        <span class="filter__key">Series</span>
        <span class="filter__value">{{ selectedAnimeLabel }}</span>
        <ChevronDown :size="14" class="filter__chev" :class="{ 'is-open': openDd === 'anime' }" />
      </button>
      <div
        v-if="openDd === 'anime'"
        ref="menuEl"
        class="dd__menu"
        :class="{ 'is-up': menuUp }"
        :style="menuMaxHeight !== null ? { maxHeight: `${menuMaxHeight}px` } : undefined"
        role="listbox"
        aria-label="Filter by series"
      >
        <button
          class="dd__item"
          role="option"
          :aria-selected="!local.animeId"
          :class="{ 'is-active': !local.animeId }"
          @click="pickAnime('')"
        >
          All series
          <span class="dd__count">{{ animeList.length }}</span>
        </button>
        <button
          v-for="a in animeList"
          :key="a.id"
          class="dd__item"
          role="option"
          :aria-selected="local.animeId === a.id"
          :class="{ 'is-active': local.animeId === a.id }"
          @click="pickAnime(a.id)"
        >
          <span class="dd__label">{{ a.title }}</span>
          <span class="dd__count">{{ a.screenshotCount }}</span>
        </button>
      </div>
    </div>

    <div class="dd">
      <button
        class="filter"
        type="button"
        aria-haspopup="listbox"
        :aria-expanded="openDd === 'tag'"
        @click="toggle('tag')"
      >
        <span class="filter__key">Tag</span>
        <span class="filter__value">{{ local.tag || 'All' }}</span>
        <ChevronDown :size="14" class="filter__chev" :class="{ 'is-open': openDd === 'tag' }" />
      </button>
      <div
        v-if="openDd === 'tag'"
        ref="menuEl"
        class="dd__menu"
        :class="{ 'is-up': menuUp }"
        :style="menuMaxHeight !== null ? { maxHeight: `${menuMaxHeight}px` } : undefined"
        role="listbox"
        aria-label="Filter by tag"
      >
        <button
          class="dd__item"
          role="option"
          :aria-selected="!local.tag"
          :class="{ 'is-active': !local.tag }"
          @click="pickTag('')"
        >
          All tags
          <span class="dd__count">{{ tags.length }}</span>
        </button>
        <button
          v-for="t in tags"
          :key="t"
          class="dd__item"
          role="option"
          :aria-selected="local.tag === t"
          :class="{ 'is-active': local.tag === t }"
          @click="pickTag(t)"
        >
          <span class="dd__label">{{ t }}</span>
        </button>
      </div>
    </div>

    <button
      class="filter filter--toggle"
      type="button"
      :class="{ 'is-on': local.favourite }"
      :aria-pressed="local.favourite"
      @click="toggleFav"
    >
      <Heart :size="14" :fill="local.favourite ? 'currentColor' : 'none'" />
      Favourites
    </button>

    <button v-if="hasFilters" class="filter filter--clear" type="button" @click="clear">
      Clear
    </button>

    <div class="seg" role="group" aria-label="View mode">
      <button
        v-for="m in modes"
        :key="m.value"
        class="seg__btn"
        type="button"
        :class="{ 'is-on': mode === m.value }"
        :aria-pressed="mode === m.value"
        :title="m.label"
        @click="$emit('update:mode', m.value)"
      >
        <component :is="m.icon" :size="14" />
        <span class="sr-only">{{ m.label }}</span>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { ChevronDown, Heart, Columns3, LayoutGrid, Rows3 } from '@lucide/vue'
import type { Anime } from '~/services/api/types'

const props = defineProps<{ animeList: Anime[]; tags: string[]; mode: string }>()
const emit = defineEmits<{ 'update:filters': [f: any]; 'update:mode': [m: string] }>()

const local = reactive({ animeId: '', tag: '', favourite: false })
const openDd = ref<string | null>(null)
const root = ref<HTMLElement | null>(null)
const menuEl = ref<HTMLElement | null>(null)
const menuUp = ref(false)
const menuMaxHeight = ref<number | null>(null)
const MENU_MAX_HEIGHT = 300
const MENU_GAP = 4
const MENU_MIN_SPACE = 200
const VIEWPORT_MARGIN = 8

// The menu is anchored to its dropdown on tablets/desktop and to the whole
// filter bar on phones; either way, cap it to the room left in the viewport so
// short landscape screens do not cut the list off below the fold.
const placeMenu = () => {
  const menu = menuEl.value
  if (!menu) return
  const anchor =
    menu.offsetParent instanceof HTMLElement ? menu.offsetParent : root.value
  if (!anchor) return
  const rect = anchor.getBoundingClientRect()
  const below = window.innerHeight - rect.bottom - MENU_GAP - VIEWPORT_MARGIN
  const above = rect.top - MENU_GAP - VIEWPORT_MARGIN
  const openUp = below < MENU_MIN_SPACE && above > below
  menuUp.value = openUp
  menuMaxHeight.value = Math.max(
    0,
    Math.floor(Math.min(MENU_MAX_HEIGHT, openUp ? above : below)),
  )
}
const onViewportResize = () => {
  if (openDd.value) placeMenu()
}
watch(openDd, async (open) => {
  if (!open) {
    menuUp.value = false
    menuMaxHeight.value = null
    return
  }
  await nextTick()
  placeMenu()
})

const modes = [
  { value: 'masonry', label: 'Panels', icon: Columns3 },
  { value: 'grid', label: 'Grid', icon: LayoutGrid },
  { value: 'compact', label: 'Strip', icon: Rows3 },
]

const selectedAnimeLabel = computed(() => {
  const a = props.animeList.find((x) => x.id === local.animeId)
  return a ? a.title : 'All'
})

const hasFilters = computed(() => Boolean(local.animeId || local.tag || local.favourite))

const toggle = (name: string) => {
  openDd.value = openDd.value === name ? null : name
}
const emitFilters = () =>
  emit('update:filters', {
    animeId: local.animeId || undefined,
    tag: local.tag || undefined,
    favourite: local.favourite || undefined,
  })
const pickAnime = (id: string) => {
  local.animeId = id
  openDd.value = null
  emitFilters()
}
const pickTag = (t: string) => {
  local.tag = t
  openDd.value = null
  emitFilters()
}
const toggleFav = () => {
  local.favourite = !local.favourite
  emitFilters()
}
const clear = () => {
  local.animeId = ''
  local.tag = ''
  local.favourite = false
  emitFilters()
}

const onDocClick = (e: MouseEvent) => {
  if (root.value && !root.value.contains(e.target as Node)) openDd.value = null
}
const onDocKey = (e: KeyboardEvent) => {
  if (e.key === 'Escape') openDd.value = null
}

onMounted(() => {
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onDocKey)
  window.addEventListener('resize', onViewportResize)
})
onUnmounted(() => {
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onDocKey)
  window.removeEventListener('resize', onViewportResize)
})
</script>

<style scoped>
.filters {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.dd {
  position: relative;
}
.filter {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 38px;
  padding: 0 14px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--elevated);
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease);
}
.filter:hover {
  background: var(--elevated);
  border-color: var(--line-strong);
}
.filter[aria-expanded='true'] {
  background: var(--elevated);
  border-color: var(--line-strong);
}
.filter__key {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
}
.filter__value {
  color: var(--text);
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.filter__chev {
  color: var(--text-muted);
  transition: transform var(--dur-2) var(--ease);
}
.filter__chev.is-open {
  transform: rotate(180deg);
}
.filter--toggle.is-on {
  border-color: var(--accent-fill);
  background: var(--accent-fill);
  color: var(--accent-ink);
}
.filter--clear {
  color: var(--text-muted);
  border-color: transparent;
}
.dd__menu {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  z-index: calc(var(--z-drawer) - 1);
  min-width: 220px;
  max-width: min(320px, calc(100vw - 28px));
  max-height: min(300px, 55vh);
  overflow-y: auto;
  padding: 4px;
  background: var(--raised);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow-lg);
  animation: fade-in var(--dur-2) var(--ease);
}
.dd__menu.is-up {
  top: auto;
  bottom: calc(100% + 4px);
}
.dd__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  min-width: 0;
  padding: 6px 8px;
  border: none;
  border-radius: var(--r-2);
  background: transparent;
  color: var(--text-2);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.dd__label {
  min-width: 0;
  overflow-wrap: anywhere;
}
.dd__item:hover {
  background: var(--elevated);
  color: var(--text);
}
.dd__item.is-active {
  color: var(--text);
}
.dd__item.is-active::before {
  content: '';
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--accent);
  flex-shrink: 0;
}
.dd__count {
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.seg {
  display: inline-flex;
  gap: 2px;
  padding: 2px;
  margin-left: auto;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--elevated);
}
.seg__btn {
  display: grid;
  place-items: center;
  width: 34px;
  height: 30px;
  border: none;
  border-radius: var(--r-2);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.seg__btn:hover {
  color: var(--text);
}
.seg__btn.is-on {
  background: var(--elevated);
  color: var(--text);
}
@media (hover: none) {
  .filter {
    min-height: 44px;
  }
  .seg__btn {
    width: 44px;
    height: 44px;
  }
  .dd__item {
    min-height: 44px;
  }
}
@media (max-width: 767px) {
  .seg {
    margin-left: 0;
  }
}
/* Narrow screens: a 220px menu hung off a trigger near the right edge would
   run past the viewport, so anchor it to the full filter bar instead. */
@media (max-width: 767px) {
  .dd {
    position: static;
  }
  .dd__menu {
    left: 0;
    right: 0;
    min-width: 0;
    max-width: none;
  }
}
</style>
