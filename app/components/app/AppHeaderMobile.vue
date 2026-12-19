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
      <div v-if="open" class="drawer-backdrop" @click.self="close">
        <aside
          ref="drawerEl"
          class="drawer"
          role="dialog"
          aria-modal="true"
          aria-label="Menu"
          @click="onDrawerClick"
        >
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
import { useRoute } from 'vue-router'
import { Menu, Search, X } from '@lucide/vue'

const open = ref(false)
const closeBtn = ref<HTMLButtonElement | null>(null)
const drawerEl = ref<HTMLElement | null>(null)
let opener: HTMLElement | null = null

const route = useRoute()
// A link inside the drawer navigates but the drawer is teleported out of the
// page, so it would stay over the new route unless it is closed here too.
watch(
  () => route.fullPath,
  () => {
    open.value = false
  },
)

const openSearch = () => {
  window.dispatchEvent(new CustomEvent('aa:open-search'))
}

const close = () => {
  open.value = false
}

// Only a navigation link dismisses the drawer on tap: a tap on labels or the
// storage card must leave it open. Route changes close it from the watcher.
const onDrawerClick = (event: MouseEvent) => {
  const target = event.target instanceof Element ? event.target : null
  if (target?.closest('a[href]')) close()
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

// The drawer is a modal surface: Tab must not walk into the page behind it.
const trapTab = (event: KeyboardEvent) => {
  if (event.key !== 'Tab') return
  const nodes = drawerEl.value?.querySelectorAll<HTMLElement>(FOCUSABLE)
  if (!nodes?.length) return
  const first = nodes[0]!
  const last = nodes[nodes.length - 1]!
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

const onKeydown = (event: KeyboardEvent) => {
  if (event.key === 'Escape') close()
  else trapTab(event)
}

watch(open, async (isOpen) => {
  if (!import.meta.client) return
  document.body.classList.toggle('is-locked', isOpen)
  if (isOpen) {
    opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    window.addEventListener('keydown', onKeydown)
    await nextTick()
    closeBtn.value?.focus()
  } else {
    window.removeEventListener('keydown', onKeydown)
    opener?.focus()
    opener = null
  }
})

onUnmounted(() => {
  if (!import.meta.client) return
  window.removeEventListener('keydown', onKeydown)
  document.body.classList.remove('is-locked')
})
</script>

<style scoped>
.mheader {
  display: flex;
  align-items: center;
  gap: 8px;
  height: calc(52px + env(safe-area-inset-top));
  padding: env(safe-area-inset-top) max(12px, env(safe-area-inset-right)) 0
    max(12px, env(safe-area-inset-left));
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
  flex-shrink: 0;
  margin-left: -8px;
  border: none;
  border-radius: var(--r-3);
  background: transparent;
  color: var(--text-2);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.mheader__btn:hover {
  background: var(--elevated);
  color: var(--text);
}
.mheader__btn:active {
  background: var(--raised);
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
  min-height: 44px;
}
.mheader__mark {
  width: 22px;
  height: 22px;
  flex-shrink: 0;
  object-fit: contain;
  border-radius: var(--r-1);
}
.mheader__title {
  min-width: 0;
  font-family: var(--font-display);
  font-size: 17px;
  font-weight: 600;
  letter-spacing: 0;
  /* Three 44px buttons plus the gutter leave ~140px at 320px: clip, never push. */
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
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
  padding-left: env(safe-area-inset-left);
  padding-bottom: env(safe-area-inset-bottom);
  background: var(--surface);
  border-right: 1px solid var(--line);
  overflow-y: auto;
  overscroll-behavior: contain;
  z-index: calc(var(--z-drawer) + 1);
}
.drawer__close {
  position: absolute;
  top: calc(12px + env(safe-area-inset-top));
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
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.drawer__close:hover {
  background: var(--elevated);
  color: var(--text);
}
.drawer :deep(.sidebar) {
  height: 100%;
  border-right: none;
  position: static;
  padding-top: calc(56px + env(safe-area-inset-top));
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
