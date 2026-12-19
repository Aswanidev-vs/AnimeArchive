<template>
  <div class="gallery">
    <PageHeader
      kicker="Archive / Gallery"
      title="Gallery"
      :description="`${items.length} cuts in the vault`"
    >
      <template v-if="selected.size" #actions>
        <div class="selection">
          <span class="selection__count">{{ selected.size }} selected</span>
          <button
            class="btn btn--sm btn--ghost btn--danger"
            type="button"
            :disabled="bulkDeleting"
            @click="confirmBulkDelete = true"
          >
            <Trash2 :size="14" />
            Delete
          </button>
          <button class="btn btn--sm btn--ghost" @click="clearSelection">Clear</button>
        </div>
      </template>
    </PageHeader>

    <p v-if="bulkError" class="gallery__error" role="alert">{{ bulkError }}</p>

    <div class="gallery__toolbar">
      <FilterBar
        :anime-list="animeList"
        :tags="tags"
        :mode="viewMode"
        @update:filters="onFilters"
        @update:mode="viewMode = $event as any"
      />
    </div>

    <div v-if="failed" class="state-panel">
      <EmptyState
        tone="error"
        title="Couldn't load the gallery"
        description="The archive API did not answer. Your cuts are still there — try again in a moment."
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
      :mode="viewMode"
      :selected="selected"
      @toggle-select="toggleSelect"
      @toggle-favourite="handleFav"
      @open="openViewer"
    />

    <ImageViewer
      v-if="viewerOpen"
      :items="items"
      :start-id="viewerStart"
      @close="viewerOpen = false"
      @deleted="onDeleted"
    />

    <ConfirmationDialog
      :open="confirmBulkDelete"
      title="Delete selected cuts"
      :description="`${selected.size} selected ${selected.size === 1 ? 'cut' : 'cuts'} will be removed from the archive — including any Drive files behind them. This cannot be undone.`"
      confirm-label="Delete"
      @cancel="confirmBulkDelete = false"
      @confirm="runBulkDelete"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { RefreshCw, Trash2 } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useGallery } from '~/composables/useGallery'
import { api } from '~/services/api/client'
import { errorMessage } from '~/services/api/http'
import { queryKeys, useAnimeQuery } from '~/services/api/queries'
import ConfirmationDialog from '~/components/ui/ConfirmationDialog.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'

const {
  items,
  loading,
  isError: failed,
  refetch,
  viewMode,
  selected,
  filters,
  toggleSelect,
  clearSelection,
  toggleFavourite,
} = useGallery()
const queryClient = useQueryClient()
const { data: animeData } = useAnimeQuery()
const animeList = computed(() => animeData.value ?? [])
const tags = computed(() => Array.from(new Set(items.value.flatMap((s) => s.tags))))
const viewerOpen = ref(false)
const viewerStart = ref('')
const confirmBulkDelete = ref(false)
const bulkDeleting = ref(false)
const bulkError = ref('')

const onFilters = (f: any) => {
  filters.value = f
}
const handleFav = async (id: string) => {
  await toggleFavourite(id)
}
const openViewer = (id: string) => {
  viewerStart.value = id
  viewerOpen.value = true
}
const onDeleted = (id: string) => {
  if (selected.value.has(id)) {
    selected.value.delete(id)
    selected.value = new Set(selected.value)
  }
  queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
}
watch(items, (list) => {
  if (viewerOpen.value && !list.length) viewerOpen.value = false
})

const runBulkDelete = async () => {
  const ids = [...selected.value]
  if (!ids.length || bulkDeleting.value) return
  bulkDeleting.value = true
  bulkError.value = ''
  try {
    const result = await api.bulkDeleteScreenshots(ids)
    const gone = new Set(result.deleted)
    selected.value = new Set([...selected.value].filter((id) => !gone.has(id)))
    await queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
    if (result.failed.length) {
      const first = result.failed[0]
      bulkError.value = `${result.failed.length} selected ${result.failed.length === 1 ? 'cut' : 'cuts'} could not be deleted: ${first?.message ?? 'unknown error'}`
    }
  } catch (error) {
    bulkError.value = errorMessage(error, 'Could not delete the selected cuts.')
  } finally {
    // Always close the dialog: an error shown behind the open modal (or a
    // success leaving it stuck) would be invisible to the member.
    confirmBulkDelete.value = false
    bulkDeleting.value = false
  }
}
</script>

<style scoped>
.gallery {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.gallery__toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.selection {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}
.selection__count {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
@media (hover: none) {
  .selection .btn {
    height: 44px;
  }
}
.gallery__error {
  padding: 10px 14px;
  border: 1px solid var(--line);
  border-left: 2px solid var(--danger);
  border-radius: var(--r-3);
  background: var(--surface);
  color: var(--danger);
  font-size: 12px;
  line-height: 17px;
}
.state-panel {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
</style>
