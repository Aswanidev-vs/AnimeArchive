<template>
  <div class="skeleton shimmer" :style="{ aspectRatio }" />
</template>

<script setup lang="ts">
defineProps<{ aspectRatio?: string }>()
</script>

<style scoped>
.skeleton {
  border-radius: var(--radius-plate);
  border: 1px solid var(--line);
}
</style>
