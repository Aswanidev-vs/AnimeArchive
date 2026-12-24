<template>
  <button
    class="theme-switch"
    type="button"
    :aria-label="`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`"
    :title="`${modeLabel} theme — switch to ${theme === 'dark' ? 'light' : 'dark'}`"
    @click="toggle"
  >
    <Sun v-if="theme === 'dark'" :size="16" />
    <Moon v-else :size="16" />
  </button>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Sun, Moon } from '@lucide/vue'

const { theme, mode, toggle } = useTheme()
const modeLabel = computed(() => mode.value[0]!.toUpperCase() + mode.value.slice(1))
</script>

<style scoped>
.theme-switch {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  border: 1px solid var(--line);
  border-radius: var(--r-3);
  background: transparent;
  color: var(--text-2);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.theme-switch:hover {
  background: var(--elevated);
  border-color: var(--line-strong);
  color: var(--text);
}
.theme-switch:active {
  background: var(--raised);
}
/* Phones and touch tablets alike: 44px, without loosening the desktop header. */
@media (max-width: 899px), (hover: none) {
  .theme-switch {
    width: 44px;
    height: 44px;
  }
}
</style>
