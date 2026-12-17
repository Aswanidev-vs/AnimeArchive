<template>
  <div class="fav">
    <PageHeader
      kicker="Archive / Favourites"
      title="Favourites"
      :description="`${items.length} kept cuts`"
    />
    <GalleryGrid :items="items" :loading="loading" mode="masonry" :selected="new Set()" @open="openViewer" />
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
const onDeleted = (id: string) => {
  items.value = items.value.filter((s) => s.id !== id)
  if (!items.value.length) viewerOpen.value = false
}
onMounted(async () => {
  items.value = await api.listScreenshots({ favourite: true })
  loading.value = false
})
</script>

<style scoped>
.fav {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
</style>
