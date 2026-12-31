<template>
  <div class="gallery">
    <PageHeader
      kicker="Archive / Gallery"
      title="Gallery"
      :description="`${total || items.length} cuts in the vault`"
    >
      <template v-if="isSignedIn && (selected.size || items.length)" #actions>
        <div class="selection">
          <template v-if="selected.size">
            <span class="selection__count">{{ selected.size }} selected</span>
            <button
              class="btn btn--sm btn--ghost"
              type="button"
              :disabled="bulkFavouriting"
              @click="runBulkFavourite"
            >
              <Star :size="14" :fill="allSelectedFavourite ? 'currentColor' : 'none'" />
              {{ allSelectedFavourite ? 'Unfavourite' : 'Favourite' }}
            </button>
            <button class="btn btn--sm btn--ghost" type="button" @click="openTagModal">
              <Tag :size="14" />
              Tag
            </button>
            <button
              class="btn btn--sm btn--ghost btn--danger"
              type="button"
              :disabled="bulkDeleting"
              @click="confirmBulkDelete = true"
            >
              <Trash2 :size="14" />
              Delete
            </button>
            <button class="btn btn--sm btn--ghost" @click="resetSelection">Clear</button>
          </template>
          <!-- Touch enters bulk selection here: the resting mobile card keeps no
               corner boxes, so the mode makes the whole card a toggle. -->
          <button
            class="btn btn--sm btn--ghost select-toggle"
            :class="{ 'btn--primary': selectionMode }"
            type="button"
            :aria-pressed="selectionMode"
            @click="toggleSelectionMode"
          >
            <SquareCheck :size="14" />
            {{ selectionMode ? 'Done' : 'Select' }}
          </button>
        </div>
      </template>
    </PageHeader>

    <p v-if="bulkNotice" class="gallery__notice" role="status">{{ bulkNotice }}</p>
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
      :selectable="isSignedIn"
      :editable="isSignedIn"
      :selecting="selectionMode"
      @toggle-select="toggleSelect"
      @toggle-favourite="handleFav"
      @open="openViewer"
    />

    <div v-if="!failed" ref="sentinel" class="gallery__sentinel" aria-hidden="true" />
    <p v-if="isFetchingNextPage" class="gallery__more-note" role="status">Loading more cuts…</p>
    <p v-else-if="!failed && items.length && !hasNextPage" class="gallery__more-note">
      End of the vault — {{ items.length }} cuts
    </p>

    <ImageViewer
      v-if="viewerOpen"
      :key="viewerStart"
      :items="viewerOverride ?? items"
      :start-id="viewerStart"
      :has-more="!viewerOverride && hasNextPage"
      @close="closeViewer"
      @deleted="onDeleted"
      @near-end="loadMore"
    />

    <ConfirmationDialog
      :open="confirmBulkDelete"
      title="Delete selected cuts"
      :description="`${selected.size} selected ${selected.size === 1 ? 'cut' : 'cuts'} will be removed from the archive — including any Drive files behind them. This cannot be undone.`"
      confirm-label="Delete"
      @cancel="confirmBulkDelete = false"
      @confirm="runBulkDelete"
    />

    <AppModal
      :open="tagModalOpen"
      kicker="Bulk action"
      title="Tag selected cuts"
      @close="closeTagModal"
    >
      <p class="tag-modal__summary">
        {{ selected.size }} selected {{ selected.size === 1 ? 'cut' : 'cuts' }} — the tags apply to every one of them.
      </p>
      <div class="tag-modal__mode" role="group" aria-label="Tag action">
        <button
          type="button"
          class="btn btn--sm"
          :class="tagMode === 'add' ? 'btn--primary' : 'btn--ghost'"
          :aria-pressed="tagMode === 'add'"
          :disabled="tagSaving"
          @click="tagMode = 'add'"
        >
          Add tags
        </button>
        <button
          type="button"
          class="btn btn--sm"
          :class="tagMode === 'remove' ? 'btn--primary' : 'btn--ghost'"
          :aria-pressed="tagMode === 'remove'"
          :disabled="tagSaving"
          @click="tagMode = 'remove'"
        >
          Remove tags
        </button>
      </div>
      <label class="tag-modal__field">
        <span class="label">Tags</span>
        <input
          v-model="tagInput"
          class="field"
          type="text"
          name="bulk-tags"
          placeholder="night, rain, favourite"
          autocomplete="off"
          :disabled="tagSaving"
          @keydown.enter.prevent="runBulkTag"
        />
      </label>
      <p
        v-if="parsedTagNames.length"
        class="tag-modal__preview"
        role="group"
        aria-label="Tags to apply"
      >
        <span v-for="name in parsedTagNames" :key="name" class="tag">{{ name }}</span>
      </p>
      <p v-if="tagError" class="form-error" role="alert">{{ tagError }}</p>
      <template #actions>
        <button type="button" class="btn btn--ghost" :disabled="tagSaving" @click="closeTagModal">
          Cancel
        </button>
        <button
          type="button"
          class="btn btn--primary"
          :disabled="!parsedTagNames.length || tagSaving"
          @click="runBulkTag"
        >
          {{ tagSubmitLabel }}
        </button>
      </template>
    </AppModal>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { RefreshCw, SquareCheck, Star, Tag, Trash2 } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useGallery } from '~/composables/useGallery'
import { useAuth } from '~/composables/useAuth'
import { api } from '~/services/api/client'
import { errorMessage } from '~/services/api/http'
import { queryKeys, useAnimeQuery } from '~/services/api/queries'
import type { BulkTagMode, Screenshot } from '~/services/api/types'
import AppModal from '~/components/ui/AppModal.vue'
import ConfirmationDialog from '~/components/ui/ConfirmationDialog.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'

const {
  items,
  total,
  hasNextPage,
  isFetchingNextPage,
  loadMore,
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
const { isSignedIn } = useAuth()
const { data: animeData } = useAnimeQuery()
const animeList = computed(() => animeData.value ?? [])
const tags = computed(() => Array.from(new Set(items.value.flatMap((s) => s.tags))))

// Infinite scroll: fetch the next page shortly before the sentinel enters
// the viewport; the viewer emits `near-end` for the same prefetch.
const sentinel = ref<HTMLElement | null>(null)
const sentinelVisible = ref(false)
let sentinelObserver: IntersectionObserver | null = null
onMounted(() => {
  sentinelObserver = new IntersectionObserver(
    (entries) => {
      sentinelVisible.value = entries.some((entry) => entry.isIntersecting)
      if (sentinelVisible.value) loadMore()
    },
    { rootMargin: '600px' },
  )
  if (sentinel.value) sentinelObserver.observe(sentinel.value)
})
watch(sentinel, (el) => {
  if (el) sentinelObserver?.observe(el)
})
// The observer only fires on crossing changes: if a short page leaves the
// sentinel still intersecting when its fetch finishes, keep loading instead
// of stalling until the next scroll or resize.
watch(isFetchingNextPage, (fetching, wasFetching) => {
  if (wasFetching && !fetching && sentinelVisible.value) loadMore()
})
onBeforeUnmount(() => sentinelObserver?.disconnect())
const viewerOpen = ref(false)
const viewerStart = ref('')
const confirmBulkDelete = ref(false)
const bulkDeleting = ref(false)
const bulkFavouriting = ref(false)
const bulkError = ref('')
const bulkNotice = ref('')

const selectedItems = computed(() => items.value.filter((cut) => selected.value.has(cut.id)))
const allSelectedFavourite = computed(
  () => selectedItems.value.length > 0 && selectedItems.value.every((cut) => cut.favourite),
)

const tagModalOpen = ref(false)
const tagMode = ref<BulkTagMode>('add')
const tagInput = ref('')
const tagSaving = ref(false)
const tagError = ref('')
const parsedTagNames = computed(() =>
  Array.from(new Set(tagInput.value.split(',').map((name) => name.trim()).filter(Boolean))),
)
const tagSubmitLabel = computed(() => {
  if (tagSaving.value) return 'Saving…'
  const count = parsedTagNames.value.length
  const noun = count === 1 ? 'tag' : 'tags'
  if (!count) return tagMode.value === 'add' ? 'Add tags' : 'Remove tags'
  return `${tagMode.value === 'add' ? 'Add' : 'Remove'} ${count} ${noun}`
})

const cutNoun = (count: number) => (count === 1 ? 'cut' : 'cuts')
const missingNote = (count: number) =>
  ` ${count} ${count === 1 ? 'cut no longer exists' : 'cuts no longer exist'}.`

const resetSelection = () => {
  clearSelection()
  bulkError.value = ''
  bulkNotice.value = ''
}

const selectionMode = ref(false)
const toggleSelectionMode = () => {
  selectionMode.value = !selectionMode.value
  if (!selectionMode.value) resetSelection()
}

const onFilters = (f: any) => {
  filters.value = f
}
const handleFav = async (id: string) => {
  if (!isSignedIn.value) return
  await toggleFavourite(id)
}
const openViewer = (id: string) => {
  viewerStart.value = id
  viewerOpen.value = true
}
const route = useRoute()
const router = useRouter()
const viewerOverride = ref<Screenshot[] | null>(null)
const handledCutId = ref('')
const closeViewer = () => {
  viewerOpen.value = false
  viewerOverride.value = null
  handledCutId.value = ''
}
// Search palette deep-links screenshot results as /gallery?cut=<id>: open
// that cut in the viewer (fetching it solo when filters hide it from the
// list), then consume the param so refresh/back do not reopen it.
const openCutFromQuery = async () => {
  const raw = route.query.cut
  const cutId = typeof raw === 'string' ? raw.trim() : ''
  if (!cutId) {
    handledCutId.value = ''
    return
  }
  if (cutId === handledCutId.value || loading.value) return
  handledCutId.value = cutId
  if (items.value.some((shot) => shot.id === cutId)) {
    viewerOverride.value = null
    openViewer(cutId)
  } else {
    try {
      const shot = await api.getScreenshot(cutId)
      if (shot && typeof shot === 'object' && String(shot.id) === cutId) {
        viewerOverride.value = [shot]
        openViewer(cutId)
      }
    } catch {
      // Unknown or deleted cut: stay on the gallery untouched.
    }
  }
  void router.replace({ query: { ...route.query, cut: undefined } })
}
watch(() => route.query.cut, () => void openCutFromQuery(), { immediate: true })
watch(items, () => void openCutFromQuery())
const onDeleted = (id: string) => {
  if (selected.value.has(id)) {
    selected.value.delete(id)
    selected.value = new Set(selected.value)
  }
  queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
}
watch(items, (list) => {
  if (viewerOpen.value && !viewerOverride.value && !list.length) viewerOpen.value = false
})
watch(
  () => selected.value.size,
  (size) => {
    if (!size) tagModalOpen.value = false
  },
)

const runBulkDelete = async () => {
  if (!isSignedIn.value) return
  const ids = [...selected.value]
  if (!ids.length || bulkDeleting.value) return
  bulkDeleting.value = true
  bulkError.value = ''
  bulkNotice.value = ''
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

const runBulkFavourite = async () => {
  if (!isSignedIn.value) return
  const ids = [...selected.value]
  if (!ids.length || bulkFavouriting.value) return
  const next = !allSelectedFavourite.value
  bulkFavouriting.value = true
  bulkError.value = ''
  bulkNotice.value = ''
  try {
    const result = await api.bulkFavouriteScreenshots(ids, next)
    await queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
    let notice = `${result.updated.length} ${cutNoun(result.updated.length)} ${next ? 'added to' : 'removed from'} favourites.`
    if (result.missing.length) notice += missingNote(result.missing.length)
    bulkNotice.value = notice
  } catch (error) {
    bulkError.value = errorMessage(error, 'Could not update the selected cuts.')
  } finally {
    bulkFavouriting.value = false
  }
}

const openTagModal = () => {
  tagMode.value = 'add'
  tagInput.value = ''
  tagError.value = ''
  tagModalOpen.value = true
}

const closeTagModal = () => {
  if (tagSaving.value) return
  tagModalOpen.value = false
  tagError.value = ''
}

const runBulkTag = async () => {
  if (!isSignedIn.value) return
  const ids = [...selected.value]
  const names = parsedTagNames.value
  if (!ids.length || !names.length || tagSaving.value) return
  tagSaving.value = true
  tagError.value = ''
  bulkError.value = ''
  bulkNotice.value = ''
  const mode = tagMode.value
  try {
    const result = await api.bulkTagScreenshots(ids, names, mode)
    await queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
    const applied = result.tags.join(', ')
    let notice = mode === 'add'
      ? `Tagged ${result.updated.length} ${cutNoun(result.updated.length)} with ${applied}.`
      : `Removed ${applied} from ${result.updated.length} ${cutNoun(result.updated.length)}.`
    if (result.missing.length) notice += missingNote(result.missing.length)
    bulkNotice.value = notice
    tagModalOpen.value = false
  } catch (error) {
    tagError.value = errorMessage(error, 'Could not update the tags.')
  } finally {
    tagSaving.value = false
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
.gallery__sentinel {
  height: 1px;
}
.gallery__more-note {
  margin: 0;
  text-align: center;
  font-size: 12px;
  color: var(--text-2, #9aa4b2);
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
/* Fine-pointer devices already get the hover/focus checkbox on the card, so the
   explicit selection toggle stays a touch-only affordance. */
@media (hover: hover) and (pointer: fine) {
  .select-toggle {
    display: none;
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
.gallery__notice {
  padding: 10px 14px;
  border: 1px solid var(--line);
  border-left: 2px solid var(--positive);
  border-radius: var(--r-3);
  background: var(--surface);
  color: var(--positive);
  font-size: 12px;
  line-height: 17px;
}
.tag-modal__summary {
  font-size: 13px;
  line-height: 19px;
  color: var(--text-2);
}
.tag-modal__mode {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.tag-modal__field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.tag-modal__field .field {
  width: 100%;
}
.tag-modal__preview {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
}
.tag-modal__preview .tag {
  overflow-wrap: anywhere;
}
.form-error {
  font-size: 12px;
  line-height: 17px;
  color: var(--danger);
}
.state-panel {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
</style>
