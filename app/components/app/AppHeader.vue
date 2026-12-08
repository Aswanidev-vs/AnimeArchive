<template>
  <header class="appheader">
    <nav class="crumbs" aria-label="Breadcrumb">
      <span class="crumbs__root">AA</span>
      <span class="crumbs__sep" aria-hidden="true">/</span>
      <span class="crumbs__current" aria-current="page">{{ section }}</span>
    </nav>

    <button class="search-trigger" type="button" @click="openSearch">
      <Search :size="14" />
      <span class="search-trigger__label">Search</span>
      <kbd>Ctrl K</kbd>
    </button>

    <div class="appheader__right">
      <ThemeSwitcher />
      <NuxtLink to="/upload" class="btn btn--primary btn--sm">Upload</NuxtLink>
      <div class="avatars" aria-label="Collaborators">
        <span class="avatar" title="Haruki">H</span>
        <span class="avatar" title="Miyu">M</span>
      </div>
    </div>
  </header>
</template>

<script setup lang="ts">
import { Search } from '@lucide/vue'
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

const section = computed(() => {
  const path = route.path
  if (path === '/') return 'Home'
  if (path.startsWith('/anime/')) return 'Anime library'
  if (path.startsWith('/anime')) return 'Anime library'
  if (path.startsWith('/gallery')) return 'Gallery'
  if (path.startsWith('/collections')) return 'Collections'
  if (path.startsWith('/favourites')) return 'Favourites'
  if (path.startsWith('/recent')) return 'Recently added'
  if (path.startsWith('/upload')) return 'Upload'
  if (path.startsWith('/settings')) return 'Settings'
  return 'Archive'
})

const openSearch = () => {
  window.dispatchEvent(new CustomEvent('aa:open-search'))
}
</script>

<style scoped>
.appheader {
  display: none;
  align-items: center;
  gap: 16px;
  height: 56px;
  padding: 0 24px;
  border-bottom: 1px solid var(--line);
  background: var(--bg);
  position: sticky;
  top: 0;
  z-index: var(--z-header);
}
@media (min-width: 768px) {
  .appheader {
    display: flex;
  }
}
.crumbs {
  display: flex;
  align-items: center;
  gap: 6px;
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 14px;
  white-space: nowrap;
}
.crumbs__root,
.crumbs__sep {
  color: var(--text-muted);
}
.crumbs__current {
  color: var(--text-2);
}
.search-trigger {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  max-width: 320px;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: var(--r-3);
  background: var(--surface);
  color: var(--text-muted);
  font-size: 13px;
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease);
}
.search-trigger:hover {
  border-color: var(--line-strong);
}
.search-trigger__label {
  flex: 1;
  text-align: left;
}
.search-trigger kbd {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  border: 1px solid var(--line);
  border-radius: var(--r-1);
  padding: 1px 5px;
}
.appheader__right {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}
.avatars {
  display: flex;
  gap: 4px;
  margin-left: 4px;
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
</style>
