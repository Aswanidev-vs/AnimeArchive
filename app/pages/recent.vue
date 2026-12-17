<template>
  <div class="recent">
    <PageHeader
      kicker="Archive / Recently added"
      title="Recently added"
      description="The last twelve additions, newest first"
    />
    <GalleryGrid :items="items" :loading="loading" mode="compact" :selected="new Set()" @open="openViewer" />
    <ImageViewer
      v-if="viewerOpen"
      :items="items"
      :start-id="viewerStart"
      @close="viewerOpen = false"
      @deleted="onDeleted"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { api } from '~/services/api/client'
import type { Screenshot } from '~/services/api/types'

const items = ref<Screenshot[]>([])
const loading = ref(true)
const viewerOpen = ref(false)
const viewerStart = ref('')
const openViewer = (id: string) => {
  viewerStart.value = id
  viewerOpen.value = true
}
const load = async () => {
  const all = await api.listScreenshots()
  items.value = [...all]
    .sort((a, b) => +new Date(b.uploadedAt) - +new Date(a.uploadedAt))
    .slice(0, 12)
}
const onDeleted = async (id: string) => {
  items.value = items.value.filter((s) => s.id !== id)
  if (!items.value.length) viewerOpen.value = false
  // Refill the "last twelve" window so a deletion does not leave eleven.
  await load()
}
onMounted(async () => {
  await load()
  loading.value = false
})
</script>

<style scoped>
.recent {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
</style>
