<template>
  <AppModal :open="open" :title="title" kicker="Confirm" @close="emit('cancel')">
    <p class="confirm__desc">{{ description }}</p>
    <template #actions>
      <button class="btn btn--ghost" @click="emit('cancel')">Cancel</button>
      <button
        class="btn"
        :class="confirmTone === 'primary' ? 'btn--primary' : 'btn--danger'"
        @click="emit('confirm')"
      >
        {{ confirmLabel }}
      </button>
    </template>
  </AppModal>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    open: boolean
    title: string
    description?: string
    confirmLabel?: string
    /** 'danger' (default) for destructive actions; 'primary' otherwise. */
    confirmTone?: 'danger' | 'primary'
  }>(),
  { confirmLabel: 'Confirm', confirmTone: 'danger' },
)
const emit = defineEmits<{ confirm: []; cancel: [] }>()
</script>

<style scoped>
.confirm__desc {
  font-size: 13px;
  color: var(--text-2);
  line-height: 20px;
}
</style>
