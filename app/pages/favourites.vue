<template>
  <div class="fav">
    <PageHeader
      kicker="Archive / Favourites"
      title="Favourites"
      :description="`${items.length} kept cuts`"
    />
    <div v-if="failed" class="state-panel">
      <EmptyState
        tone="error"
        title="Couldn’t load favourites"
        description="The archive API did not answer. Your kept cuts are still there — try again in a moment."
      >
        <button type="button" class="btn btn--sm" @click="refetch()">
          <RefreshCw :size="14" />
          Try again
        </button>
      </EmptyState>
    </div>
    <GalleryGrid
      v-else
      :items="items"
      :loading="loading"
      mode="masonry"
      :selected="emptySelection"
      :selectable="false"
      :editable="isSignedIn"
      empty-title="No favourites yet"
      empty-description="Open any cut and tap the heart to keep it here."
      @open="openViewer"
      @toggle-favourite="handleFav"
    >
      <template #empty-action>
        <NuxtLink to="/gallery" class="btn btn--primary btn--sm">Browse the gallery</NuxtLink>
      </template>
    </GalleryGrid>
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
import { useQueryClient } from '@tanstack/vue-query'
import { RefreshCw } from '@lucide/vue'
import { api } from '~/services/api/client'
import { queryKeys, useScreenshotsQuery } from '~/services/api/queries'
import type { Screenshot } from '~/services/api/types'
import EmptyState from '~/components/gallery/EmptyState.vue'
import { useAuth } from '~/composables/useAuth'

const queryClient = useQueryClient()
const { isSignedIn } = useAuth()
const { data, isPending, isError, refetch } = useScreenshotsQuery({ favourite: true })
const loading = isPending
const failed = isError
const emptySelection = new Set<string>()
const items = computed<Screenshot[]>(() => data.value ?? [])
const viewerOpen = ref(false)
const viewerStart = ref('')
const openViewer = (id: string) => {
  viewerStart.value = id
  viewerOpen.value = true
}
const handleFav = async (id: string) => {
  if (!isSignedIn.value) return
  await api.toggleFavourite(id)
  await queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
}
</script>

<style scoped>
.fav {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.state-panel {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
</style>
