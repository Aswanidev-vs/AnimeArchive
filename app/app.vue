<template>
  <NuxtLayout>
    <NuxtPage />
  </NuxtLayout>
</template>

<script setup lang="ts">
const { init } = useTheme()
// Resolved in setup so the switcher's icon matches the theme the inline head
// script already painted, instead of flipping a frame later.
init()
</script>
