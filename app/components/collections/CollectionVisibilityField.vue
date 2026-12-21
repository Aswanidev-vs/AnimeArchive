<template>
  <div class="vis-field">
    <span class="vis-field__label">Visibility</span>
    <div class="vis-field__options" role="group" aria-label="Collection visibility">
      <button
        type="button"
        class="btn btn--sm"
        :class="modelValue === 'shared' ? 'btn--primary' : 'btn--ghost'"
        :aria-pressed="modelValue === 'shared'"
        :disabled="disabled"
        @click="emit('update:modelValue', 'shared')"
      >
        <Users :size="14" aria-hidden="true" />
        Shared
      </button>
      <button
        type="button"
        class="btn btn--sm"
        :class="modelValue === 'private' ? 'btn--primary' : 'btn--ghost'"
        :aria-pressed="modelValue === 'private'"
        :disabled="disabled || !signedIn"
        @click="emit('update:modelValue', 'private')"
      >
        <Lock :size="14" aria-hidden="true" />
        Private
      </button>
    </div>
    <p class="vis-field__hint">
      <template v-if="modelValue === 'private'">
        Only you can see and edit this collection while signed in.
      </template>
      <template v-else-if="!signedIn">
        Everyone sees shared collections.
        <NuxtLink to="/settings" class="section-link">Sign in</NuxtLink>
        to make a collection private.
      </template>
      <template v-else>
        Both members see shared collections; private ones stay visible only to you.
      </template>
    </p>
  </div>
</template>

<script setup lang="ts">
import { Lock, Users } from '@lucide/vue'
import type { CollectionVisibility } from '~/services/api/types'

defineProps<{ modelValue: CollectionVisibility; signedIn: boolean; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: CollectionVisibility] }>()
</script>

<style scoped>
.vis-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.vis-field__label {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-2);
}
.vis-field__options {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.vis-field__hint {
  font-size: 11px;
  line-height: 16px;
  color: var(--text-muted);
}
</style>
