<template>
  <div class="media-page">
    <PageHeader
      kicker="Archive / Multimedia"
      title="Multimedia"
      :description="description"
    >
      <template v-if="isSignedIn" #actions>
        <NuxtLink :to="`/upload?segment=${tab}`" class="btn btn--primary btn--sm">
          <Plus :size="15" />
          {{ tab === 'video' ? 'Upload video' : 'Upload audio' }}
        </NuxtLink>
      </template>
    </PageHeader>

    <div class="media-tabs" role="group" aria-label="Media type">
      <button
        type="button"
        class="media-tab"
        :class="{ 'is-active': tab === 'video' }"
        :aria-pressed="tab === 'video'"
        @click="tab = 'video'"
      >
        <Film :size="15" />
        Videos
      </button>
      <button
        type="button"
        class="media-tab"
        :class="{ 'is-active': tab === 'audio' }"
        :aria-pressed="tab === 'audio'"
        @click="tab = 'audio'"
      >
        <Music :size="15" />
        Audio
      </button>
    </div>

    <div v-if="failed" class="state-panel">
      <EmptyState
        tone="error"
        title="Couldn’t load multimedia"
        description="The archive API did not answer. Your media is still there — try again in a moment."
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
      use-custom-cover
      :empty-title="emptyTitle"
      :empty-description="emptyDescription"
      @open="openViewer"
      @toggle-favourite="handleFav"
    >
      <template #empty-action>
        <NuxtLink v-if="isSignedIn" to="/upload" class="btn btn--primary btn--sm">Upload media</NuxtLink>
        <NuxtLink v-else to="/gallery" class="btn btn--primary btn--sm">Browse screenshots</NuxtLink>
      </template>
    </GalleryGrid>
    <ImageViewer
      v-if="viewerOpen"
      :items="items"
      :start-id="viewerStart"
      from-multimedia
      @close="viewerOpen = false"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { RefreshCw, Film, Music, Plus } from '@lucide/vue'
import { api } from '~/services/api/client'
import { queryKeys, useScreenshotsQuery } from '~/services/api/queries'
import type { Screenshot } from '~/services/api/types'
import EmptyState from '~/components/gallery/EmptyState.vue'
import { useAuth } from '~/composables/useAuth'

const queryClient = useQueryClient()
const { isSignedIn } = useAuth()
const tab = ref<'video' | 'audio'>('video')
const { data, isPending, isError, refetch } = useScreenshotsQuery(
  computed(() => ({ media: tab.value })),
)
const loading = isPending
const failed = isError
const emptySelection = new Set<string>()
const items = computed<Screenshot[]>(() => data.value ?? [])
const description = computed(() => {
  if (isPending.value) return 'Loading the vault…'
  if (isError.value) return ''
  const noun =
    tab.value === 'video'
      ? items.value.length === 1
        ? 'video'
        : 'videos'
      : items.value.length === 1
        ? 'audio clip'
        : 'audio clips'
  return `${items.value.length} ${noun} in the vault`
})
const emptyTitle = computed(() => (tab.value === 'video' ? 'No videos yet' : 'No audio yet'))
const emptyDescription = computed(() =>
  tab.value === 'video'
    ? 'Upload a clip and it will show up here with its poster frame.'
    : 'Upload a track and it will show up here.',
)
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
.media-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.media-tabs {
  display: inline-flex;
  align-self: flex-start;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--elevated);
}
.media-tab {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 16px;
  border: 0;
  border-radius: var(--r-pill);
  background: transparent;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-muted);
  cursor: pointer;
  transition:
    color var(--dur-1) var(--ease),
    background var(--dur-1) var(--ease);
}
.media-tab:hover {
  color: var(--text-2);
}
.media-tab.is-active {
  background: var(--raised);
  color: var(--text);
  font-weight: 600;
}
@media (hover: none) {
  .media-tab {
    min-height: 44px;
  }
}
.state-panel {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
</style>
