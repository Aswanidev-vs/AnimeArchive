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
      <template v-for="(section, idx) in visibleSections" :key="section.id">
        <div v-if="isCollapsed && idx > 0" class="nav-divider" aria-hidden="true" />
        <div class="nav-group">
          <button
            v-if="!isCollapsed && section.collapsible"
            type="button"
            class="nav-label nav-label--toggle"
            :aria-expanded="isSectionOpen(section.id)"
            @click="toggleSection(section.id)"
          >
            <span>{{ section.label }}</span>
            <ChevronDown
              :size="14"
              class="nav-label__chevron"
              :class="{ 'is-open': isSectionOpen(section.id) }"
              aria-hidden="true"
            />
          </button>
          <p v-else-if="!isCollapsed" class="nav-label">{{ section.label }}</p>

          <template v-if="isCollapsed || !section.collapsible || isSectionOpen(section.id)">
            <NuxtLink
              v-for="item in section.items"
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
              <span v-if="!isCollapsed && itemBadge(item)" class="nav-link__count">{{ itemBadge(item) }}</span>
            </NuxtLink>
          </template>
        </div>
      </template>

      <div v-if="!isCollapsed && (collections.length || recentAnime.length)" class="nav-group">
        <button
          type="button"
          class="nav-label nav-label--toggle"
          :aria-expanded="isSectionOpen('shelves')"
          @click="toggleSection('shelves')"
        >
          <span>Shelves</span>
          <ChevronDown
            :size="14"
            class="nav-label__chevron"
            :class="{ 'is-open': isSectionOpen('shelves') }"
            aria-hidden="true"
          />
        </button>

        <template v-if="isSectionOpen('shelves')">
          <NuxtLink
            v-for="c in collections"
            :key="c.id"
            :to="`/collections/${c.id}`"
            class="shelf-link"
          >
            <FolderKanban :size="16" />
            <span class="shelf-link__label">{{ c.name }}</span>
            <span class="shelf-link__count">{{ c.screenshotIds.length }}</span>
          </NuxtLink>
          <NuxtLink
            v-for="a in recentAnime"
            :key="a.id"
            :to="`/anime/${a.id}`"
            class="shelf-link"
          >
            <Library :size="16" />
            <span class="shelf-link__label">{{ a.title }}</span>
            <span class="shelf-link__count">{{ a.screenshotCount }}</span>
          </NuxtLink>
        </template>
      </div>
    </nav>

    <div class="sidebar__foot">
      <div v-if="!isCollapsed && isStaff && storage" class="storage">
        <div class="storage__head">
          <span class="storage__meta">{{ formatBytes(storage.usedBytes) }} / {{ formatBytes(storage.totalBytes) }}</span>
          <span class="storage__pct">{{ usedPct }}%</span>
        </div>
        <div
          class="storage__bar"
          role="progressbar"
          aria-label="Storage"
          :aria-valuenow="usedPct"
          aria-valuemin="0"
          aria-valuemax="100"
        >
          <span class="storage__fill" :style="{ transform: `scaleX(${usedRatio})` }" />
        </div>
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
import { computed, reactive, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  ChevronDown,
  FolderKanban,
  Library,
  PanelLeft,
  Plus,
  Settings,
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
import { SIDEBAR_SECTIONS, type NavItem } from '~/utils/navigation'

const props = defineProps<{ expanded?: boolean }>()

const route = useRoute()
const { collapsed, toggle } = useSidebar()
const { isSignedIn, isStaff } = useAuth()
const isCollapsed = computed(() => !props.expanded && collapsed.value)

const openSections = reactive<Record<string, boolean>>({
  ...Object.fromEntries(
    SIDEBAR_SECTIONS.filter((section) => section.collapsible).map((section) => [
      section.id,
      section.defaultOpen ?? false,
    ]),
  ),
  // Locally-rendered group below the registry sections.
  shelves: false,
})

const isSectionOpen = (id: string) => Boolean(openSections[id])
const toggleSection = (id: string) => {
  openSections[id] = !openSections[id]
}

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

const visibleSections = computed(() =>
  SIDEBAR_SECTIONS
    .filter((section) => !section.requiresStaff || isStaff.value)
    .map((section) => ({
      ...section,
      items: section.items.filter(
        (item) =>
          (!item.requiresAuth || isSignedIn.value) &&
          (!item.requiresStaff || isStaff.value),
      ),
    }))
    .filter((section) => section.items.length > 0),
)

const itemBadge = (item: NavItem) => {
  if (item.badgeKey === 'favourites' && favCount.value > 0) return favCount.value
  return undefined
}

const isActive = (to: string) =>
  to === '/' ? route.path === '/' : route.path === to || route.path.startsWith(to + '/')

// Never hide the current page: if the active route lives inside a collapsed
// section, open that section (initial load and every navigation).
watch(
  () => route.path,
  (path) => {
    for (const section of SIDEBAR_SECTIONS) {
      if (!section.collapsible) continue
      if (section.items.some((item) => isActive(item.to))) {
        openSections[section.id] = true
      }
    }
    if (
      path.startsWith('/collections/') ||
      path.startsWith('/anime/')
    ) {
      openSections.shelves = true
    }
  },
  { immediate: true },
)
</script>

<style scoped>
.sidebar {
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: 100%;
  height: calc(100vh - 92px);
  height: calc(100dvh - 92px);
  position: sticky;
  top: 64px;
  overflow-y: auto;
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
  padding: 12px 8px 12px;
  gap: 6px;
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
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  justify-content: center;
  padding: 0;
  margin: 0 auto;
  border-color: var(--line);
  background: var(--elevated);
}

.sidebar__nav {
  display: flex;
  flex-direction: column;
  gap: 14px;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  scrollbar-width: none;
}
.sidebar__nav::-webkit-scrollbar {
  display: none;
}
.is-collapsed .sidebar__nav {
  gap: 4px;
  padding-top: 2px;
}
.nav-divider {
  width: 24px;
  height: 1px;
  margin: 2px auto;
  background: var(--line);
  flex-shrink: 0;
}
.nav-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.nav-label {
  font-size: 11px;
  font-weight: 600;
  line-height: 16px;
  color: var(--text-muted);
  padding: 0 12px;
  margin-bottom: 4px;
}
.nav-label--toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  height: 28px;
  border: 0;
  border-radius: var(--r-2);
  background: transparent;
  cursor: pointer;
  text-align: left;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.nav-label--toggle:hover {
  background: var(--elevated);
  color: var(--text);
}
.nav-label__chevron {
  transition: transform var(--dur-1) var(--ease);
  transform: rotate(-90deg);
}
.nav-label__chevron.is-open {
  transform: rotate(0deg);
}
.nav-link {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 38px;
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
  width: 40px;
  height: 40px;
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
  gap: 8px;
  flex-shrink: 0;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}
.storage {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 2px 12px 6px;
}
.storage__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.storage__meta {
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.storage__pct {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
}
.storage__bar {
  height: 4px;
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

.settings-link {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 38px;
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
.is-collapsed .sidebar__foot {
  gap: 6px;
  padding-top: 8px;
  flex-shrink: 0;
}
.is-collapsed .settings-link {
  width: 40px;
  height: 40px;
  margin: 0 auto;
  justify-content: center;
  padding: 0;
}

.sidebar__upload {
  width: 100%;
  height: 38px;
  padding: 0 12px;
  justify-content: flex-start;
  flex-shrink: 0;
}
.is-collapsed .sidebar__upload {
  width: 40px;
  height: 40px;
  margin: 0 auto;
  padding: 0;
  justify-content: center;
  border-radius: var(--r-pill);
}

@media (hover: none) {
  .sidebar__collapse,
  .nav-label--toggle,
  .nav-link,
  .shelf-link,
  .settings-link,
  .sidebar__upload {
    height: 44px;
  }
  /* Collapsed rail: keep the established 44px square touch targets. These
     two-class selectors (0,2,0) beat the one-class .is-collapsed rules. */
  .is-collapsed .sidebar__collapse,
  .is-collapsed .nav-link,
  .is-collapsed .settings-link,
  .is-collapsed .sidebar__upload {
    width: 44px;
    height: 44px;
  }
}
</style>
