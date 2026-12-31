<template>
  <nav class="mnav" aria-label="Primary">
    <NuxtLink
      v-for="item in nav"
      :key="item.to"
      :to="item.to"
      class="mnav__item"
      :class="{ 'is-active': isActive(item.to) }"
      :aria-current="isActive(item.to) ? 'page' : undefined"
    >
      <component :is="item.icon" :size="20" />
      <span>{{ item.label }}</span>
    </NuxtLink>
  </nav>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { Home, Images, Library, FolderKanban, Upload, Film } from '@lucide/vue'
import { useAuth } from '~/composables/useAuth'

const route = useRoute()
const { isSignedIn } = useAuth()
const nav = computed(() => [
  { to: '/', label: 'Home', icon: Home },
  { to: '/gallery', label: 'Gallery', icon: Images },
  { to: '/multimedia', label: 'Media', icon: Film },
  { to: '/anime', label: 'Anime', icon: Library },
  { to: '/collections', label: 'Collections', icon: FolderKanban },
  ...(isSignedIn.value ? [{ to: '/upload', label: 'Upload', icon: Upload }] : []),
])
const isActive = (to: string) =>
  to === '/' ? route.path === '/' : route.path === to || route.path.startsWith(to + '/')
</script>

<style scoped>
.mnav {
  position: fixed;
  bottom: 0;
  left: 0;
  right: 0;
  display: flex;
  justify-content: space-around;
  padding: 6px max(4px, env(safe-area-inset-right)) calc(6px + env(safe-area-inset-bottom))
    max(4px, env(safe-area-inset-left));
  background: var(--surface);
  border-top: 1px solid var(--line);
  z-index: var(--z-nav);
}
.mnav__item {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  min-width: 44px;
  min-height: 44px;
  padding: 4px 8px;
  border-radius: var(--r-2);
  font-size: 11px;
  font-weight: 500;
  line-height: 13px;
  color: var(--text-muted);
  transition: color var(--dur-1) var(--ease);
}
.mnav__item span {
  white-space: nowrap;
}
.mnav__item.is-active {
  color: var(--accent);
}
.mnav__item.is-active::before {
  content: '';
  position: absolute;
  top: -7px;
  width: 20px;
  height: 2px;
  border-radius: var(--r-pill);
  background: var(--accent);
}
/* Five nowrap labels have to share a 320px screen: tighten the gutters. */
@media (max-width: 429px) {
  .mnav {
    padding-left: env(safe-area-inset-left);
    padding-right: env(safe-area-inset-right);
  }
  .mnav__item {
    padding: 4px 3px;
    font-size: 10px;
    line-height: 12px;
  }
}
@media (min-width: 900px) {
  .mnav {
    display: none;
  }
}
</style>
