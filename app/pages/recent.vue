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
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useScreenshotsQuery } from '~/services/api/queries'
import type { Screenshot } from '~/services/api/types'

const { data, isPending } = useScreenshotsQuery()
const loading = isPending
const items = computed<Screenshot[]>(() =>
  [...(data.value ?? [])]
    .sort((a, b) => +new Date(b.uploadedAt) - +new Date(a.uploadedAt))
    .slice(0, 12),
)
const viewerOpen = ref(false)
const viewerStart = ref('')
const openViewer = (id: string) => {
  viewerStart.value = id
  viewerOpen.value = true
}
</script>

<style scoped>
.recent {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
</style>
