<template>
  <div class="skeleton shimmer" :style="{ aspectRatio }" />
</template>

<script setup lang="ts">
defineProps<{ aspectRatio?: string }>()
</script>

<style scoped>
.skeleton {
  border-radius: var(--r-2);
  border: 1px solid var(--line);
}
</style>
