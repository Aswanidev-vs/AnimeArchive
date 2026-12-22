<template>
  <aside class="sidebar" :class="{ 'is-collapsed': isCollapsed }">
    <button
      v-if="!expanded"
      class="sidebar__collapse"
      type="button"
      :aria-label="isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'"
      :aria-expanded="!isCollapsed"
      @click="toggle"
    >
      <PanelLeft :size="18" />
      <span v-if="!isCollapsed">Collapse</span>
    </button>

    <nav class="sidebar__nav" aria-label="Archive">
      <div class="nav-group">
        <p v-if="!isCollapsed" class="nav-label">Browse</p>
        <NuxtLink
          v-for="item in primaryNav"
          :key="item.to"
          :to="item.to"
          class="nav-link"
          :class="{ 'is-active': isActive(item.to) }"
          :aria-current="isActive(item.to) ? 'page' : undefined"
          :aria-label="isCollapsed ? item.label : undefined"
          :title="isCollapsed ? item.label : undefined"
        >
          <component :is="item.icon" :size="18" />
          <span v-if="!isCollapsed" class="nav-link__label">{{ item.label }}</span>
        </NuxtLink>
      </div>

      <div class="nav-group">
        <p v-if="!isCollapsed" class="nav-label">Your archive</p>
        <NuxtLink
          v-for="item in indexNav"
          :key="item.to"
          :to="item.to"
          class="nav-link"
          :class="{ 'is-active': isActive(item.to) }"
          :aria-current="isActive(item.to) ? 'page' : undefined"
          :aria-label="isCollapsed ? item.label : undefined"
          :title="isCollapsed ? item.label : undefined"
        >
          <component :is="item.icon" :size="18" />
          <span v-if="!isCollapsed" class="nav-link__label">{{ item.label }}</span>
          <span v-if="!isCollapsed && item.to === '/favourites' && favCount" class="nav-link__count">{{ favCount }}</span>
        </NuxtLink>
      </div>

      <div v-if="!isCollapsed && (collections.length || recentAnime.length)" class="nav-group">
        <p class="nav-label">Shelves</p>
        <NuxtLink
          v-for="c in collections"
          :key="c.id"
          :to="`/collections/${c.id}`"
          class="shelf-link"
        >
          <FolderKanban :size="18" />
          <span class="shelf-link__label">{{ c.name }}</span>
          <span class="shelf-link__count">{{ c.screenshotIds.length }}</span>
        </NuxtLink>
        <NuxtLink
          v-for="a in recentAnime"
          :key="a.id"
          :to="`/anime/${a.id}`"
          class="shelf-link"
        >
          <Library :size="18" />
          <span class="shelf-link__label">{{ a.title }}</span>
          <span class="shelf-link__count">{{ a.screenshotCount }}</span>
        </NuxtLink>
      </div>

      <div v-if="isStaff" class="nav-group">
        <p v-if="!isCollapsed" class="nav-label">Admin</p>
        <NuxtLink
          to="/admin"
          class="nav-link"
          :class="{ 'is-active': isActive('/admin') }"
          :aria-current="isActive('/admin') ? 'page' : undefined"
          :aria-label="isCollapsed ? 'Admin overview' : undefined"
          :title="isCollapsed ? 'Admin overview' : undefined"
        >
          <ShieldCheck :size="18" />
          <span v-if="!isCollapsed" class="nav-link__label">Admin overview</span>
        </NuxtLink>
        <NuxtLink
          to="/status"
          class="nav-link"
          :class="{ 'is-active': isActive('/status') }"
          :aria-current="isActive('/status') ? 'page' : undefined"
          :aria-label="isCollapsed ? 'System status' : undefined"
          :title="isCollapsed ? 'System status' : undefined"
        >
          <HeartPulse :size="18" />
          <span v-if="!isCollapsed" class="nav-link__label">System status</span>
        </NuxtLink>
        <NuxtLink
          to="/log"
          class="nav-link"
          :class="{ 'is-active': isActive('/log') }"
          :aria-current="isActive('/log') ? 'page' : undefined"
          :aria-label="isCollapsed ? 'Activity log' : undefined"
          :title="isCollapsed ? 'Activity log' : undefined"
        >
          <ScrollText :size="18" />
          <span v-if="!isCollapsed" class="nav-link__label">Activity log</span>
        </NuxtLink>
      </div>
    </nav>

    <div class="sidebar__foot">
      <div v-if="!isCollapsed && isStaff && storage" class="storage">
        <div class="storage__head">
          <span class="storage__title">Storage</span>
          <span class="storage__pct">{{ usedPct }}%</span>
        </div>
        <div class="storage__bar">
          <span class="storage__fill" :style="{ transform: `scaleX(${usedRatio})` }" />
        </div>
        <p class="storage__meta">{{ formatBytes(storage.usedBytes) }} of {{ formatBytes(storage.totalBytes) }}</p>
      </div>

      <NuxtLink
        to="/settings"
        class="settings-link"
        :class="{ 'settings-link--active': isActive('/settings') }"
        :aria-label="isSignedIn ? 'Settings' : 'Sign in'"
        :title="isCollapsed ? (isSignedIn ? 'Settings' : 'Sign in') : undefined"
      >
        <Settings :size="18" />
        <span v-if="!isCollapsed">{{ isSignedIn ? 'Settings' : 'Sign in' }}</span>
      </NuxtLink>

      <NuxtLink
        v-if="isSignedIn"
        to="/upload"
        class="btn btn--primary sidebar__upload"
        :aria-label="isCollapsed ? 'Upload screenshots' : undefined"
        :title="isCollapsed ? 'Upload screenshots' : undefined"
      >
        <Plus :size="18" />
        <span v-if="!isCollapsed">Upload screenshots</span>
      </NuxtLink>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import {
  Home,
  Images,
  Library,
  FolderKanban,
  Heart,
  HeartPulse,
  Clock,
  ScrollText,
  Settings,
  PanelLeft,
  Plus,
  ShieldCheck,
} from '@lucide/vue'
import {
  useAnimeQuery,
  useCollectionsQuery,
  useScreenshotsQuery,
  useStorageQuery,
} from '~/services/api/queries'
import { useSidebar } from '~/composables/useSidebar'
import { useAuth } from '~/composables/useAuth'
import { formatBytes } from '~/utils/catalog'

const props = defineProps<{ expanded?: boolean }>()

const route = useRoute()
const { collapsed, toggle } = useSidebar()
const { isSignedIn, isStaff } = useAuth()
const isCollapsed = computed(() => !props.expanded && collapsed.value)

const { data: collectionsData } = useCollectionsQuery()
const { data: animeData } = useAnimeQuery()
const { data: storageData } = useStorageQuery(isStaff)
const { data: favouritesData } = useScreenshotsQuery({ favourite: true })
const collections = computed(() => (collectionsData.value ?? []).slice(0, 4))
const recentAnime = computed(() => (animeData.value ?? []).slice(0, 3))
const storage = computed(() => storageData.value ?? null)
const favCount = computed(() => (favouritesData.value ?? []).length)

const usedRatio = computed(() => {
  if (!storage.value || storage.value.totalBytes <= 0) return 0
  return Math.min(1, storage.value.usedBytes / storage.value.totalBytes)
})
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
</script>

<style scoped>
.sidebar {
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: 100%;
  /* Sticks below the 64px app header; 92px = header + the 28px shell inset
     that the floating window keeps, so a short page never gains scroll. */
  height: calc(100vh - 92px);
  height: calc(100dvh - 92px);
  position: sticky;
  top: 64px;
  overflow-y: auto;
  /* The rail is one column: never let a focus ring or a long label widen it. */
  overflow-x: hidden;
  overscroll-behavior: contain;
  padding: 18px 12px 16px;
  background: var(--surface);
  border-right: 1px solid var(--line);
  scrollbar-width: none;
}
.sidebar::-webkit-scrollbar {
  display: none;
}
.sidebar.is-collapsed {
  /* 8px gutters leave room for a 44px rail button's 4px focus ring inside the
     72px column, so the ring never clips against the rail edge. */
  padding: 18px 8px 16px;
  /* Keep the collapse control on the same 4px rhythm as the icon rows below. */
  gap: 4px;
}

.sidebar__collapse {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  height: 36px;
  padding: 0 12px;
  border: 1px solid transparent;
  border-radius: var(--r-3);
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.sidebar__collapse:hover {
  background: var(--elevated);
  border-color: var(--line);
  color: var(--text);
}
.is-collapsed .sidebar__collapse {
  width: 44px;
  height: 44px;
  justify-content: center;
  padding: 0;
  margin: 0 auto;
  border-color: var(--line);
  background: var(--elevated);
}

.sidebar__nav {
  display: flex;
  flex-direction: column;
  /* Same 12px as label-to-item spacing, so sections sit at the same rhythm as rows */
  gap: 12px;
  flex: 1;
}
.is-collapsed .sidebar__nav {
  /* No labels when collapsed: every row gets the same gap as inside a group */
  gap: 4px;
  /* Preserve the visual break left by the hidden Browse label. */
  padding-top: 8px;
}
.nav-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.nav-label {
  font-size: 12px;
  font-weight: 600;
  line-height: 16px;
  color: var(--text-muted);
  /* Align section labels with the nav text; icons sit in the left gutter */
  padding: 0 12px 0 38px;
  margin-bottom: 8px;
}
.nav-link {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 40px;
  padding: 0 12px;
  border-radius: var(--r-3);
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 500;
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
  font-weight: 600;
}
.nav-link__label {
  flex: 1;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.nav-link__count {
  flex-shrink: 0;
  font-family: var(--font-mono);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: inherit;
  opacity: 0.75;
}
.is-collapsed .nav-link {
  width: 44px;
  height: 44px;
  margin: 0 auto;
  justify-content: center;
  padding: 0;
}

.shelf-link {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 32px;
  padding: 0 12px;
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
  flex-shrink: 0;
  font-family: var(--font-mono);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.sidebar__foot {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
}
.storage {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: var(--r-4);
  background: var(--elevated);
}
.storage__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}
.storage__title {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-2);
}
.storage__pct {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
}
.storage__bar {
  height: 6px;
  border-radius: var(--r-pill);
  background: var(--raised);
  overflow: hidden;
}
.storage__fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--accent-fill);
  transform-origin: left;
  transition: transform var(--dur-4) var(--ease);
}
.storage__meta {
  font-size: 11px;
  color: var(--text-muted);
}

.settings-link {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 40px;
  padding: 0 12px;
  border-radius: var(--r-3);
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 500;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.settings-link:hover,
.settings-link--active {
  background: var(--elevated);
  color: var(--text);
}
.is-collapsed .settings-link {
  width: 44px;
  height: 44px;
  margin: 0 auto;
  justify-content: center;
  padding: 0;
}

.sidebar__upload {
  width: 100%;
  /* Same 40px row height as the nav links it sits under. */
  height: 40px;
  /* Match the nav text column: same padding, icon size and left alignment as .nav-link */
  padding: 0 12px;
  justify-content: flex-start;
}
.is-collapsed .sidebar__upload {
  width: 44px;
  height: 44px;
  margin: 0 auto;
  padding: 0;
  /* Center the + in the circle; expanded keeps the left-aligned text column */
  justify-content: center;
  border-radius: var(--r-pill);
}

/* Touch: every row is a tap target, so they all grow to 44px. The collapsed
   rail is already 44px and keeps its own sizing by specificity. */
@media (hover: none) {
  .sidebar__collapse,
  .nav-link,
  .shelf-link,
  .settings-link {
    height: 44px;
  }
  .sidebar__upload {
    height: 44px;
  }
}
</style>
