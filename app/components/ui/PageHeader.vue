<template>
  <header class="page-head">
    <div class="page-head__lead">
      <p v-if="kicker" class="page-kicker">{{ kicker }}</p>
      <h1 class="page-title">{{ title }}</h1>
      <p v-if="description" class="page-sub">{{ description }}</p>
    </div>
    <div v-if="$slots.actions" class="page-actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<script setup lang="ts">
defineProps<{ kicker?: string; title: string; description?: string }>()
</script>

<style scoped>
.page-head__lead {
  min-width: 0;
}
.page-actions {
  flex-wrap: wrap;
}
@media (max-width: 767px) {
  .page-head {
    align-items: flex-start;
  }
  .page-title {
    font-size: 28px;
  }
}
</style>
