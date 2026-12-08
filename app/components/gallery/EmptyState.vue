<template>
  <div class="empty">
    <Film :size="24" class="empty__icon" />
    <h3 class="empty__title">{{ title }}</h3>
    <p v-if="description" class="empty__desc">{{ description }}</p>
    <div v-if="$slots.default" class="empty__action">
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
import { Film } from '@lucide/vue'
defineProps<{ title: string; description?: string }>()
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
.empty__title {
  font-family: var(--font-display);
  font-size: 20px;
  line-height: 26px;
  font-weight: 500;
  color: var(--text);
}
.empty__desc {
  font-size: 13px;
  color: var(--text-muted);
  max-width: 38ch;
}
.empty__action {
  margin-top: 10px;
}
</style>
