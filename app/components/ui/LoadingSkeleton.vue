<template>
  <div class="skeleton shimmer" aria-hidden="true" :style="{ aspectRatio }" />
</template>

<script setup lang="ts">
defineProps<{ aspectRatio?: string }>()
</script>

<style scoped>
.skeleton {
  /* Fills its grid cell instead of collapsing when the caller sets no width. */
  display: block;
  width: 100%;
  min-width: 0;
  border-radius: var(--radius-plate);
  border: 1px solid var(--line);
}
</style>
