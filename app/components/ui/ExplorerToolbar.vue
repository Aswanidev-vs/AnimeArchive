<template>
  <div class="explorer">
    <div class="explorer__pair">
      <SortSelect v-model="sortField" :options="sortOptions" aria-label="Sort by" />
      <button
        type="button"
        class="explorer__dir"
        :aria-label="dirLabel"
        :title="dirLabel"
        @click="toggleDir"
      >
        <component :is="sortDir === 'asc' ? ArrowUp : ArrowDown" :size="15" aria-hidden="true" />
      </button>
    </div>
    <SortSelect v-model="groupBy" :options="groupOptions" icon="group" aria-label="Group by" />
  </div>
</template>

<script setup lang="ts" generic="S extends string, G extends string">
import { computed } from 'vue'
import { ArrowDown, ArrowUp } from '@lucide/vue'
import SortSelect from './SortSelect.vue'

defineProps<{
  sortOptions: readonly { value: S; label: string }[]
  groupOptions: readonly { value: G; label: string }[]
}>()

const sortField = defineModel<S>('sortField', { required: true })
const sortDir = defineModel<'asc' | 'desc'>('sortDir', { required: true })
const groupBy = defineModel<G>('groupBy', { required: true })

const dirLabel = computed(() => (sortDir.value === 'asc' ? 'Sort descending' : 'Sort ascending'))
const toggleDir = () => {
  sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'
}
</script>

<style scoped>
.explorer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  min-width: 0;
}
.explorer__pair {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.explorer__dir {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 40px;
  height: 40px;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-field);
  background: var(--surface);
  color: var(--text-muted);
  cursor: pointer;
  transition:
    border-color var(--dur-1) var(--ease),
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.explorer__dir:hover {
  border-color: var(--line-strong);
  background: var(--elevated);
  color: var(--text);
}
.explorer__dir:active {
  transform: translateY(1px);
}
@media (hover: none) {
  .explorer__dir {
    width: 44px;
    height: 44px;
  }
}
@media (max-width: 767px) {
  .explorer {
    width: 100%;
    justify-content: flex-start;
  }
  .explorer__pair {
    flex: 1 1 100%;
  }
  /* Phone: both selects share the row they sit in; the toolbar, not the
     select component, owns their width. */
  .explorer :deep(.sort-field) {
    flex: 1;
    min-width: 0;
  }
}
</style>
