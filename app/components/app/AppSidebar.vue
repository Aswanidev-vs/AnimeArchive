<template>
  <aside class="sidebar" :class="{ 'is-collapsed': isCollapsed }">
    <div class="sidebar__brand">
      <NuxtLink to="/" class="sidebar__brand-link" aria-label="AnimeArchive home">
        <img src="/logo.png" alt="" class="sidebar__mark" />
        <span v-if="!isCollapsed" class="sidebar__brand-text">
          <span class="sidebar__name">AnimeArchive</span>
          <span class="sidebar__tag">Private archive</span>
        </span>
      </NuxtLink>
      <button
        v-if="!expanded"
        class="sidebar__collapse"
        type="button"
        :aria-label="isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'"
        :aria-expanded="!isCollapsed"
        @click="toggle"
      >
        <PanelLeft :size="16" />
      </button>
    </div>

    <nav class="sidebar__nav" aria-label="Archive">
      <div class="nav-group">
        <p v-if="!isCollapsed" class="nav-label">Archive</p>
        <NuxtLink
          v-for="item in primaryNav"
          :key="item.to"
          :to="item.to"
          class="nav-link"
          :class="{ 'is-active': isActive(item.to) }"
          :title="isCollapsed ? item.label : undefined"
        >
          <component :is="item.icon" :size="16" />
          <span v-if="!isCollapsed" class="nav-link__label">{{ item.label }}</span>
        </NuxtLink>
      </div>

      <div class="nav-group">
        <p v-if="!isCollapsed" class="nav-label">Index</p>
        <NuxtLink
          v-for="item in indexNav"
          :key="item.to"
          :to="item.to"
          class="nav-link"
          :class="{ 'is-active': isActive(item.to) }"
          :title="isCollapsed ? item.label : undefined"
        >
          <component :is="item.icon" :size="16" />
          <span v-if="!isCollapsed" class="nav-link__label">{{ item.label }}</span>
        </NuxtLink>
      </div>

      <div v-if="!isCollapsed && (collections.length || recentAnime.length)" class="nav-group">
        <p class="nav-label">Shelves</p>
        <NuxtLink
          v-for="c in collections"
          :key="c.id"
          to="/collections"
          class="shelf-link"
        >
          <FolderKanban :size="14" />
          <span class="shelf-link__label">{{ c.name }}</span>
          <span class="shelf-link__count">{{ c.screenshotIds.length }}</span>
        </NuxtLink>
        <NuxtLink
          v-for="a in recentAnime"
          :key="a.id"
          :to="`/anime/${a.id}`"
          class="shelf-link"
        >
          <Library :size="14" />
          <span class="shelf-link__label">{{ a.title }}</span>
          <span class="shelf-link__count">{{ a.screenshotCount }}</span>
        </NuxtLink>
      </div>
    </nav>

    <div class="sidebar__foot">
      <div v-if="!isCollapsed && storage" class="storage">
        <div class="storage__head">
          <span class="nav-label">Storage</span>
          <span class="storage__pct">{{ usedPct }}%</span>
        </div>
        <div class="storage__bar">
          <span class="storage__fill" :style="{ transform: `scaleX(${usedRatio})` }" />
        </div>
        <p class="storage__meta">{{ formatBytes(storage.usedBytes) }} of {{ formatBytes(storage.totalBytes) }}</p>
      </div>

      <div class="sidebar__people">
        <div v-if="!isCollapsed" class="people">
          <span class="avatar" title="Haruki">H</span>
          <span class="avatar" title="Miyu">M</span>
        </div>
        <NuxtLink
          to="/settings"
          class="icon-link"
          :class="{ 'icon-link--active': isActive('/settings') }"
          aria-label="Settings"
          title="Settings"
        >
          <Settings :size="16" />
        </NuxtLink>
      </div>

      <NuxtLink
        to="/upload"
        class="btn btn--primary sidebar__upload"
        :aria-label="isCollapsed ? 'Upload moments' : undefined"
        :title="isCollapsed ? 'Upload moments' : undefined"
      >
        <Plus :size="16" />
        <span v-if="!isCollapsed">Upload moments</span>
      </NuxtLink>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  Home,
  Images,
  Library,
  FolderKanban,
  Heart,
  Clock,
  Settings,
  PanelLeft,
  Plus,
} from '@lucide/vue'
import { api } from '~/services/api/client'
import type { Anime, Collection, StorageInfo } from '~/services/api/types'
import { useSidebar } from '~/composables/useSidebar'
import { formatBytes } from '~/utils/catalog'

const props = defineProps<{ expanded?: boolean }>()

const route = useRoute()
const { collapsed, toggle } = useSidebar()
const isCollapsed = computed(() => !props.expanded && collapsed.value)

const collections = ref<Collection[]>([])
const recentAnime = ref<Anime[]>([])
const storage = ref<StorageInfo | null>(null)

const usedRatio = computed(() => (storage.value ? storage.value.usedBytes / storage.value.totalBytes : 0))
const usedPct = computed(() => Math.round(usedRatio.value * 100))

const primaryNav = [
  { to: '/', label: 'Home', icon: Home },
  { to: '/gallery', label: 'Gallery', icon: Images },
  { to: '/recent', label: 'Recently added', icon: Clock },
]

const indexNav = [
  { to: '/anime', label: 'Anime library', icon: Library },
  { to: '/collections', label: 'Collections', icon: FolderKanban },
  { to: '/favourites', label: 'Favourites', icon: Heart },
]

const isActive = (to: string) => (to === '/' ? route.path === '/' : route.path === to || route.path.startsWith(to + '/'))

onMounted(async () => {
  const [cols, anime, info] = await Promise.all([
    api.listCollections(),
    api.listAnime(),
    api.getStorageInfo(),
  ])
  collections.value = cols.slice(0, 4)
  recentAnime.value = anime.slice(0, 3)
  storage.value = info
})
</script>

<style scoped>
.sidebar {
  display: flex;
  flex-direction: column;
  gap: 20px;
  width: 100%;
  height: 100vh;
  position: sticky;
  top: 0;
  overflow-y: auto;
  padding: 16px 12px;
  background: var(--surface);
  border-right: 1px solid var(--line);
}
.sidebar.is-collapsed {
  align-items: center;
  padding: 16px 8px;
  gap: 12px;
}
.sidebar__brand {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 4px;
}
.sidebar__brand-link {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1;
}
.sidebar__mark {
  width: 28px;
  height: 28px;
  object-fit: contain;
  border-radius: var(--r-2);
}
.sidebar__brand-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.sidebar__name {
  font-family: var(--font-display);
  font-size: 16px;
  line-height: 20px;
  font-weight: 600;
  letter-spacing: -0.01em;
  white-space: nowrap;
}
.sidebar__tag {
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 14px;
  color: var(--text-muted);
}
.sidebar__collapse {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: var(--r-3);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.sidebar__collapse:hover {
  background: var(--elevated);
  color: var(--text);
}
.sidebar__nav {
  display: flex;
  flex-direction: column;
  gap: 16px;
  flex: 1;
}
.nav-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.nav-label {
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 14px;
  color: var(--text-muted);
  padding: 0 8px;
  margin-bottom: 6px;
}
.nav-link {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  height: 34px;
  padding: 0 8px;
  border-radius: var(--r-3);
  color: var(--text-2);
  font-size: 13px;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.nav-link:hover {
  background: var(--elevated);
  color: var(--text);
}
.nav-link.is-active {
  background: var(--accent-soft);
  color: var(--accent);
}
.nav-link__label {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.is-collapsed .nav-link {
  width: 40px;
  height: 40px;
  justify-content: center;
  padding: 0;
}
.shelf-link {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 28px;
  padding: 0 8px;
  border-radius: var(--r-3);
  color: var(--text-muted);
  font-size: 12px;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.shelf-link:hover {
  background: var(--elevated);
  color: var(--text);
}
.shelf-link__label {
  flex: 1;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.shelf-link__count {
  font-family: var(--font-mono);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
}
.sidebar__foot {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
}
.storage {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0 8px;
}
.storage__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}
.storage__head .nav-label {
  padding: 0;
  margin: 0;
}
.storage__pct {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
}
.storage__bar {
  height: 2px;
  background: var(--line);
  overflow: hidden;
}
.storage__fill {
  display: block;
  height: 100%;
  background: var(--accent);
  transform-origin: left;
  transition: transform var(--dur-4) var(--ease);
}
.storage__meta {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.sidebar__people {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 8px;
}
.people {
  display: flex;
  gap: 4px;
}
.avatar {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: var(--r-pill);
  background: var(--elevated);
  border: 1px solid var(--line);
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-2);
}
.icon-link {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  margin-left: auto;
  border-radius: var(--r-3);
  color: var(--text-muted);
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.icon-link:hover,
.icon-link--active {
  background: var(--elevated);
  color: var(--text);
}
.sidebar__upload {
  width: 100%;
}
.is-collapsed .sidebar__upload {
  width: 40px;
  height: 40px;
  padding: 0;
}
.is-collapsed .sidebar__people {
  flex-direction: column;
  padding: 0;
}
.is-collapsed .icon-link {
  margin: 0;
}
</style>
