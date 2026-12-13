<template>
  <div class="app-shell" :class="{ 'is-collapsed': collapsed }">
    <div class="app-window">
      <AppHeader />
      <div class="app-window__body">
        <AppSidebar class="app-window__sidebar" />
        <main class="app-window__content">
          <AppHeaderMobile />
          <slot />
        </main>
      </div>
    </div>
    <MobileNav />
    <SearchCommand />
  </div>
</template>

<script setup lang="ts">
const { collapsed, init } = useSidebar()
onMounted(init)
</script>

<style scoped>
.app-shell {
  min-height: 100vh;
  padding: 14px;
  background: var(--bg);
}

/* The whole app is a floating window, with the header spanning its full width */
.app-window {
  display: flex;
  flex-direction: column;
  min-height: calc(100vh - 28px);
  overflow: hidden;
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
.app-shell.is-collapsed .app-window__body {
  grid-template-columns: 72px minmax(0, 1fr);
}

.app-window__sidebar {
  display: none;
  min-width: 0;
}

.app-window__content {
  min-width: 0;
  padding: 24px 28px 56px;
}

@media (min-width: 768px) {
  .app-window__sidebar {
    display: block;
  }
}

@media (max-width: 767px) {
  .app-shell {
    padding: 0;
  }
  .app-window {
    min-height: 100vh;
    border: none;
    border-radius: 0;
    box-shadow: none;
  }
  .app-window__body {
    grid-template-columns: minmax(0, 1fr);
  }
  .app-window__content {
    padding: 14px 14px 92px;
  }
}
</style>
