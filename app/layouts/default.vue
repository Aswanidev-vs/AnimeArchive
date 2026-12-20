<template>
  <div class="app-shell" :class="{ 'is-collapsed': collapsed }">
    <div class="app-window">
      <AppHeader />
      <div class="app-window__body">
        <AppSidebar class="app-window__sidebar" />
        <main class="app-window__content">
          <AppHeaderMobile />
          <div class="app-window__page">
            <div v-if="apiDownMessage" class="api-banner" role="alert">
              <TriangleAlert :size="16" class="api-banner__icon" />
              <p class="api-banner__text">{{ apiDownMessage }}</p>
              <button type="button" class="btn btn--sm api-banner__reload" @click="reload">
                <RefreshCw :size="14" />
                Reload
              </button>
            </div>
            <slot />
          </div>
        </main>
      </div>
    </div>
    <MobileNav />
    <SearchCommand />
  </div>
</template>

<script setup lang="ts">
import { TriangleAlert, RefreshCw } from '@lucide/vue'

const { collapsed, init } = useSidebar()
// Resolved in setup, before the first paint: waiting for onMounted paints the
// expanded rail for a frame and then snaps it shut on tablets.
init()

// Registered in setup (not onMounted): children mount and fetch before the
// layout's onMounted would run, and the outage event fires only once.
const apiDownMessage = ref('')
const onApiDown = (event: Event) => {
  apiDownMessage.value = (event as CustomEvent<string>).detail
}
window.addEventListener('aa:api-unreachable', onApiDown)
onUnmounted(() => window.removeEventListener('aa:api-unreachable', onApiDown))

const reload = () => window.location.reload()
</script>

<style scoped>
.app-shell {
  /* Keeps the floating window clear of notches and the home indicator at any
     width — an iPhone in landscape is wide enough to land in the desktop shell. */
  --shell-bottom: max(14px, env(safe-area-inset-bottom));
  min-height: 100vh;
  min-height: 100dvh;
  padding: 14px max(14px, env(safe-area-inset-right)) var(--shell-bottom)
    max(14px, env(safe-area-inset-left));
  background: var(--bg);
}

/* The whole app is a floating window, with the header spanning its full width */
.app-window {
  display: flex;
  flex-direction: column;
  min-height: calc(100vh - 14px - var(--shell-bottom));
  min-height: calc(100dvh - 14px - var(--shell-bottom));
  /* clip (not hidden): keeps the rounded corners without becoming a scrollport,
     which would neutralise the sticky header and sidebar inside it. */
  overflow: clip;
  border: 1px solid var(--line);
  border-radius: var(--radius-window);
  background: var(--surface);
  box-shadow: var(--shadow-window);
}

.app-window__body {
  display: grid;
  grid-template-columns: 208px minmax(0, 1fr);
  flex: 1;
  min-height: 0;
}

.app-window__sidebar {
  display: none;
  min-width: 0;
}

/* The mobile header is full-bleed, so horizontal padding lives on the page
   wrapper inside it rather than on the scroll column itself. */
.app-window__content {
  min-width: 0;
  padding: 0;
}
.app-window__page {
  padding: 24px 28px 56px;
}

.api-banner {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  margin-bottom: 20px;
  border: 1px solid var(--line-strong);
  border-left: 3px solid var(--danger);
  border-radius: var(--radius-panel);
  background: var(--elevated);
}
.api-banner__icon {
  color: var(--danger);
  flex-shrink: 0;
}
.api-banner__text {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  line-height: 19px;
  color: var(--text-2);
}
.api-banner__reload {
  flex-shrink: 0;
}

@media (min-width: 900px) {
  .app-window__sidebar {
    display: block;
  }
  /* Collapsed rail only applies where the sidebar exists: on phones the
     stored collapsed state must never reserve a first grid track. */
  .app-shell.is-collapsed .app-window__body {
    grid-template-columns: 72px minmax(0, 1fr);
  }
}

/* Tablet: the 208px rail plus 28px gutters leaves too little for content. */
/* Tight gutters until the sidebar expands at 1080: the page keeps the width the
   1023 rail had, so crossing 1024 does not pull the content in. */
@media (min-width: 900px) and (max-width: 1079px) {
  .app-window__page {
    padding: 24px 12px 48px;
  }
}

@media (max-width: 899px) {
  .app-shell {
    padding: 0;
  }
  .app-window {
    min-height: 100vh;
    min-height: 100dvh;
    border: none;
    border-radius: 0;
    box-shadow: none;
  }
  .app-window__body {
    grid-template-columns: minmax(0, 1fr);
  }
  /* Full-bleed shell: the page gutter clears notches, and the bottom padding
     clears the fixed nav plus the home indicator. */
  .app-window__page {
    padding: 14px max(14px, env(safe-area-inset-right)) calc(92px + env(safe-area-inset-bottom))
      max(14px, env(safe-area-inset-left));
  }
}
</style>
