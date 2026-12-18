<template>
  <header class="mheader">
    <button class="mheader__btn" type="button" aria-label="Open menu" :aria-expanded="open" @click="open = true">
      <Menu :size="18" />
    </button>
    <NuxtLink to="/" class="mheader__brand">
      <img src="/logo.png" alt="" class="mheader__mark" />
      <span class="mheader__title">AnimeArchive</span>
    </NuxtLink>
    <button class="mheader__btn mheader__btn--end" type="button" aria-label="Search" @click="openSearch">
      <Search :size="18" />
    </button>
    <ThemeSwitcher />
  </header>

  <Teleport to="body">
    <Transition name="drawer">
      <div v-if="open" class="drawer-backdrop" @click="close" @keydown.esc="close">
        <aside class="drawer" role="dialog" aria-modal="true" aria-label="Menu" @click.stop>
          <button ref="closeBtn" class="drawer__close" type="button" aria-label="Close menu" @click="close">
            <X :size="16" />
          </button>
          <AppSidebar expanded />
        </aside>
      </div>
    </Transition>
  </Teleport>
</template>

<script setup lang="ts">
import { nextTick, onUnmounted, ref, watch } from 'vue'
import { Menu, Search, X } from '@lucide/vue'

const open = ref(false)
const closeBtn = ref<HTMLButtonElement | null>(null)
let opener: HTMLElement | null = null

const openSearch = () => {
  window.dispatchEvent(new CustomEvent('aa:open-search'))
}

const close = () => {
  open.value = false
}

watch(open, async (isOpen) => {
  if (import.meta.client) document.body.classList.toggle('is-locked', isOpen)
  if (isOpen) {
    opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    await nextTick()
    closeBtn.value?.focus()
  } else {
    opener?.focus()
    opener = null
  }
})

onUnmounted(() => {
  if (import.meta.client) document.body.classList.remove('is-locked')
})
</script>

<style scoped>
.mheader {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 52px;
  padding: 0 12px;
  border-bottom: 1px solid var(--line);
  background: var(--surface);
  position: sticky;
  top: 0;
  z-index: var(--z-header);
}
@media (min-width: 768px) {
  .mheader {
    display: none;
  }
}
.mheader__btn {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  margin-left: -8px;
  border: none;
  border-radius: var(--r-3);
  background: transparent;
  color: var(--text-2);
  cursor: pointer;
}
.mheader__btn:hover {
  background: var(--elevated);
  color: var(--text);
}
.mheader__btn--end {
  margin-left: 0;
}
.mheader__brand {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 0;
}
.mheader__mark {
  width: 22px;
  height: 22px;
  object-fit: contain;
  border-radius: var(--r-1);
}
.mheader__title {
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 600;
  letter-spacing: 0;
}
.drawer-backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--z-drawer);
  background: var(--scrim);
}
.drawer {
  position: fixed;
  top: 0;
  left: 0;
  bottom: 0;
  width: min(280px, 85vw);
  background: var(--surface);
  border-right: 1px solid var(--line);
  overflow-y: auto;
  z-index: calc(var(--z-drawer) + 1);
}
.drawer__close {
  position: absolute;
  top: 12px;
  right: 12px;
  z-index: 2;
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border: 1px solid var(--line);
  border-radius: var(--r-3);
  background: var(--surface);
  color: var(--text-2);
  cursor: pointer;
}
.drawer :deep(.sidebar) {
  height: 100%;
  border-right: none;
  position: static;
  padding-top: 56px;
}
.drawer-enter-active,
.drawer-leave-active {
  transition: opacity var(--dur-2) var(--ease);
}
.drawer-enter-active .drawer,
.drawer-leave-active .drawer {
  transition: transform var(--dur-3) var(--ease);
}
.drawer-enter-from,
.drawer-leave-to {
  opacity: 0;
}
.drawer-enter-from .drawer,
.drawer-leave-to .drawer {
  transform: translateX(-12px);
}
</style>
