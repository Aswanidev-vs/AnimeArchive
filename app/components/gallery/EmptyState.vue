<template>
  <div class="empty">
    <TriangleAlert v-if="tone === 'error'" :size="24" class="empty__icon empty__icon--error" />
    <Film v-else :size="24" class="empty__icon" />
    <h3 class="empty__title">{{ title }}</h3>
    <p v-if="description" class="empty__desc">{{ description }}</p>
    <div v-if="$slots.default" class="empty__action">
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
import { Film, TriangleAlert } from '@lucide/vue'
withDefaults(defineProps<{ title: string; description?: string; tone?: 'empty' | 'error' }>(), {
  tone: 'empty',
})
</script>

<style scoped>
.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 6px;
  padding: 56px 20px;
  color: var(--text-2);
}
.empty__icon {
  color: var(--text-muted);
  margin-bottom: 6px;
}
.empty__icon--error {
  color: var(--danger);
}
.empty__title {
  font-family: var(--font-display);
  font-size: 20px;
  line-height: 26px;
  font-weight: 600;
  color: var(--text);
  overflow-wrap: anywhere;
}
.empty__desc {
  font-size: 13px;
  color: var(--text-2);
  max-width: 38ch;
  overflow-wrap: anywhere;
}
.empty__action {
  margin-top: 10px;
}
@media (max-width: 599px) {
  .empty {
    padding: 40px 16px;
  }
  .empty__title {
    font-size: 18px;
  }
}
</style>
