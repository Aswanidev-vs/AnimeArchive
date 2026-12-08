<template>
  <div class="app-shell" :class="{ 'is-collapsed': collapsed }">
    <AppSidebar class="app-shell__sidebar" />
    <div class="app-shell__main">
      <AppHeaderMobile />
      <AppHeader />
      <main class="app-shell__content">
        <slot />
      </main>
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
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  min-height: 100vh;
  background: var(--bg);
  color: var(--text);
}
.app-shell.is-collapsed {
  grid-template-columns: 64px minmax(0, 1fr);
}
.app-shell__sidebar {
  display: none;
}
.app-shell__main {
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.app-shell__content {
  width: 100%;
  max-width: 1440px;
  margin: 0 auto;
  padding: 24px 32px 48px;
}
@media (min-width: 768px) {
  .app-shell__sidebar {
    display: block;
  }
}
@media (max-width: 767px) {
  .app-shell {
    grid-template-columns: minmax(0, 1fr);
  }
  .app-shell__content {
    padding: 16px 16px 88px;
  }
}
</style>
