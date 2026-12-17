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
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useScreenshotsQuery } from '~/services/api/queries'
import type { Screenshot } from '~/services/api/types'

const { data, isPending } = useScreenshotsQuery({ favourite: true })
const loading = isPending
const items = computed<Screenshot[]>(() => data.value ?? [])
const viewerOpen = ref(false)
const viewerStart = ref('')
const openViewer = (id: string) => {
  viewerStart.value = id
  viewerOpen.value = true
}
</script>

<style scoped>
.fav {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
</style>
