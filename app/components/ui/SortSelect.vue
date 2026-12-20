<template>
  <label class="sort-field">
    <component :is="icon === 'group' ? Layers : ArrowUpDown" :size="14" aria-hidden="true" />
    <select v-bind="$attrs" v-model="model" class="sort-field__select">
      <option v-for="option in options" :key="option.value" :value="option.value">
        {{ option.label }}
      </option>
    </select>
  </label>
</template>

<script setup lang="ts" generic="T extends string">
import { ArrowUpDown, Layers } from '@lucide/vue'

// Attributes such as aria-label belong on the select itself, not the wrapper.
defineOptions({ inheritAttrs: false })

withDefaults(
  defineProps<{
    options: readonly { value: T; label: string }[]
    icon?: 'sort' | 'group'
  }>(),
  { icon: 'sort' },
)

const model = defineModel<T>({ required: true })
</script>

<style scoped>
.sort-field {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 40px;
  padding: 0 12px;
  flex-shrink: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-field);
  background: var(--surface);
  color: var(--text-muted);
  transition: border-color var(--dur-1) var(--ease);
}
.sort-field:focus-within {
  border-color: var(--accent);
}
.sort-field__select {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
@media (hover: none) {
  .sort-field {
    height: 44px;
  }
}
@media (max-width: 767px) {
  .sort-field {
    width: 100%;
    min-width: 0;
  }
}
</style>
