<template>
  <div class="collection-detail">
    <NuxtLink to="/collections" class="back-link">
      <ArrowLeft :size="15" />
      All collections
    </NuxtLink>

    <template v-if="collection">
      <PageHeader
        kicker="Archive / Collections"
        :title="collection.name"
        :description="formatDescription(collection.description) || `${shots.length} cuts on this shelf`"
      >
        <template #actions>
          <span v-if="collection.visibility === 'private'" class="chip shelf-private">
            <Lock :size="12" aria-hidden="true" />
            Private
          </span>
          <span v-if="signedIn && selected.size" class="selection">
            <span class="selection__count">{{ selected.size }} selected</span>
            <button type="button" class="btn btn--sm btn--danger" :disabled="removing" @click="removeSelected">
              Remove from shelf
            </button>
            <button type="button" class="btn btn--sm btn--ghost" @click="clearSelection">Clear</button>
          </span>
          <!-- Touch enters bulk selection here: the resting mobile card keeps no
               corner boxes, so the mode makes the whole card a toggle. -->
          <button
            v-if="signedIn && shots.length"
            type="button"
            class="btn btn--sm btn--ghost select-toggle"
            :class="{ 'btn--primary': selectionMode }"
            :aria-pressed="selectionMode"
            @click="toggleSelectionMode"
          >
            <SquareCheck :size="14" />
            {{ selectionMode ? 'Done' : 'Select' }}
          </button>
          <button v-if="signedIn" type="button" class="btn btn--sm btn--ghost" @click="startEdit">
            <Pencil :size="14" />
            Edit
          </button>
          <button v-if="signedIn" type="button" class="btn btn--sm btn--ghost btn--danger" @click="askDelete">
            <Trash2 :size="14" />
            Delete shelf
          </button>
        </template>
      </PageHeader>

      <div v-if="shotsFailed" class="empty-shelf">
        <EmptyState
          tone="error"
          title="Couldn’t load these cuts"
          description="The archive API did not answer, so this shelf’s cuts could not be read."
        >
          <button type="button" class="btn btn--sm" @click="refetchShots()">
            <RefreshCw :size="14" />
            Try again
          </button>
        </EmptyState>
      </div>
      <GalleryGrid
        v-else-if="shots.length || loading"
        :items="shots"
        :loading="loading"
        mode="masonry"
        :selected="selected"
        :selectable="signedIn"
        :editable="signedIn"
        :selecting="selectionMode"
        @toggle-select="toggleSelect"
        @toggle-favourite="handleFav"
        @open="openViewer"
      />
      <div v-else class="empty-shelf">
        <EmptyState
          title="Nothing on this shelf yet"
          description="Open a cut and add it to this collection from the viewer, or upload something new."
        >
          <NuxtLink to="/gallery" class="btn btn--primary btn--sm">Browse gallery</NuxtLink>
        </EmptyState>
      </div>
    </template>

    <div v-else-if="loading" class="detail-loading">
      <LoadingSkeleton aspect-ratio="5 / 1" />
      <LoadingSkeleton aspect-ratio="4 / 3" />
    </div>

    <div v-else-if="collectionFailed" class="missing">
      <EmptyState
        tone="error"
        title="Couldn’t load this shelf"
        description="The archive API did not answer, so the shelf could not be read."
      >
        <button type="button" class="btn btn--sm" @click="refetch()">
          <RefreshCw :size="14" />
          Try again
        </button>
      </EmptyState>
    </div>

    <div v-else class="missing">
      <h2 class="missing__title">Shelf not found</h2>
      <p class="missing__text">This collection may have been deleted.</p>
      <NuxtLink to="/collections" class="btn btn--sm">Back to collections</NuxtLink>
    </div>

    <AppModal :open="showEdit" kicker="Collection" title="Edit collection" @close="closeEdit">
      <label class="form-row">
        <span class="form-label">Name</span>
        <input v-model="editName" class="field" :disabled="saving" />
      </label>
      <label class="form-row">
        <span class="form-label">Description</span>
        <textarea v-model="editDesc" class="field" rows="3" :disabled="saving" @blur="editDesc = formatDescription(editDesc)" />
      </label>
      <CollectionVisibilityField
        v-model="editVisibility"
        :signed-in="signedIn"
        :disabled="saving"
      />
      <CollectionCoverField
        :key="collection?.id ?? 'edit'"
        v-model="editCover"
        v-model:remove="editRemoveCover"
        :existing-url="editCoverUrl"
        :disabled="saving"
      />
      <p v-if="editError" class="form-error" role="alert">{{ editError }}</p>
      <template #actions>
        <button type="button" class="btn btn--ghost" :disabled="saving" @click="closeEdit">
          Cancel
        </button>
        <button
          type="button"
          class="btn btn--primary"
          :disabled="!editName.trim() || saving"
          @click="saveEdit"
        >
          {{ saving ? 'Saving…' : 'Save' }}
        </button>
      </template>
    </AppModal>

    <ConfirmationDialog
      :open="showDelete"
      title="Delete collection"
      :description="collection ? `“${collection.name}” will be removed. Its ${collection.screenshotIds.length} cuts stay in the archive.` : ''"
      confirm-label="Delete"
      @cancel="showDelete = false"
      @confirm="confirmDelete"
    />

    <ImageViewer
      v-if="viewerOpen"
      :items="shots"
      :start-id="viewerStart"
      @close="viewerOpen = false"
      @deleted="onDeleted"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import { ArrowLeft, Lock, Pencil, SquareCheck, Trash2, RefreshCw } from '@lucide/vue'
import { api } from '~/services/api/client'
import { errorMessage } from '~/services/api/http'
import {
  invalidateCollectionData,
  queryKeys,
  toggleFavouriteAndInvalidate,
  useCollectionQuery,
  useScreenshotsQuery,
  useSessionQuery,
} from '~/services/api/queries'
import type {
  Collection,
  CollectionUpdateInput,
  CollectionVisibility,
  Screenshot,
} from '~/services/api/types'
import GalleryGrid from '~/components/gallery/GalleryGrid.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'
import ImageViewer from '~/components/viewer/ImageViewer.vue'
import ConfirmationDialog from '~/components/ui/ConfirmationDialog.vue'
import LoadingSkeleton from '~/components/ui/LoadingSkeleton.vue'
import { formatDescription } from '~/utils/description'

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const collectionId = String(route.params.id)

const {
  data: collectionData,
  isPending: collectionPending,
  isError: collectionFailed,
  refetch,
} = useCollectionQuery(collectionId)
const {
  data: shotsData,
  isPending: shotsPending,
  isError: shotsFailed,
  refetch: refetchShots,
} = useScreenshotsQuery({ collectionId })
const collection = computed<Collection | null>(() => collectionData.value ?? null)
const { data: sessionData } = useSessionQuery()
const signedIn = computed(() => Boolean(sessionData.value))
const shots = computed<Screenshot[]>(() => shotsData.value ?? [])
const loading = computed(() => collectionPending.value || shotsPending.value)
const selected = ref<Set<string>>(new Set())
const removing = ref(false)
const viewerOpen = ref(false)
const viewerStart = ref('')
const showEdit = ref(false)
const editName = ref('')
const editDesc = ref('')
const editVisibility = ref<CollectionVisibility>('shared')
const editCoverUrl = ref('')
const editCover = ref<File | null>(null)
const editRemoveCover = ref(false)
const editError = ref('')
const saving = ref(false)
const showDelete = ref(false)

const toggleSelect = (id: string) => {
  if (!signedIn.value) return
  const next = new Set(selected.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selected.value = next
}
const clearSelection = () => {
  selected.value = new Set()
}
const selectionMode = ref(false)
const toggleSelectionMode = () => {
  selectionMode.value = !selectionMode.value
  if (!selectionMode.value) clearSelection()
}

const handleFav = async (id: string) => {
  if (!signedIn.value) return
  await toggleFavouriteAndInvalidate(queryClient, id)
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
}

const removeSelected = async () => {
  if (!signedIn.value || !collection.value || !selected.value.size || removing.value) return
  removing.value = true
  try {
    for (const shotId of selected.value) {
      await api.removeFromCollection(collection.value.id, shotId)
    }
    clearSelection()
    await invalidateCollectionData(queryClient)
  } finally {
    removing.value = false
  }
}

const resetEdit = () => {
  editName.value = ''
  editDesc.value = ''
  editVisibility.value = 'shared'
  editCoverUrl.value = ''
  editCover.value = null
  editRemoveCover.value = false
  editError.value = ''
}

const startEdit = () => {
  if (!signedIn.value || !collection.value) return
  editName.value = collection.value.name
  editDesc.value = collection.value.description ?? ''
  editVisibility.value = collection.value.visibility ?? 'shared'
  editCoverUrl.value = collection.value.coverUrl ?? ''
  editCover.value = null
  editRemoveCover.value = false
  editError.value = ''
  showEdit.value = true
}

const closeEdit = () => {
  if (saving.value) return
  showEdit.value = false
  resetEdit()
}

const saveEdit = async () => {
  if (!signedIn.value || !collection.value || !editName.value.trim() || saving.value) return
  saving.value = true
  editError.value = ''
  try {
    const payload: CollectionUpdateInput = {
      name: editName.value.trim(),
      description: editDesc.value,
      visibility: editVisibility.value,
      ...(editCover.value ? { cover: editCover.value } : {}),
      ...(!editCover.value && editRemoveCover.value ? { removeCover: true } : {}),
    }
    const updated = await api.updateCollection(collection.value.id, payload)
    if (!updated) {
      editError.value = 'This shelf is no longer available. It may have been deleted.'
      return
    }
    showEdit.value = false
    resetEdit()
    await queryClient.invalidateQueries({ queryKey: queryKeys.collections })
  } catch (error) {
    editError.value = errorMessage(error, 'Could not save the collection.')
  } finally {
    saving.value = false
  }
}

const askDelete = () => {
  if (!signedIn.value) return
  showDelete.value = true
}

const confirmDelete = async () => {
  if (!signedIn.value || !collection.value) return
  showDelete.value = false
  await api.deleteCollection(collection.value.id)
  await invalidateCollectionData(queryClient)
  await router.push('/collections')
}
</script>

<style scoped>
.collection-detail {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.back-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  align-self: flex-start;
  margin-left: -6px;
  padding: 6px;
  border-radius: var(--r-2);
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
  transition:
    color var(--dur-1) var(--ease),
    background-color var(--dur-1) var(--ease);
}
.back-link:hover {
  color: var(--accent);
  background: var(--elevated);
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
.detail-loading {
  display: flex;
  flex-direction: column;
  gap: 16px;
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
  padding: 16px;
}
/* User-written shelf names and descriptions flow through PageHeader. */
.collection-detail :deep(.page-sub) {
  overflow-wrap: anywhere;
  white-space: pre-line;
}
@media (hover: none) {
  .back-link {
    min-height: 44px;
  }
  .page-actions .btn {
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
.empty-shelf {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
.missing {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  padding: 40px 24px;
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
.missing__title {
  font-family: var(--font-display);
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.01em;
}
.missing__text {
  font-size: 13px;
  color: var(--text-muted);
  margin-bottom: 8px;
}
.form-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.form-label {
  font-size: 11px;
  font-weight: 500;
  line-height: 14px;
  color: var(--text-muted);
}
.form-error {
  padding: 10px 14px;
  border: 1px solid var(--line);
  border-left: 2px solid var(--danger);
  border-radius: var(--r-3);
  background: var(--surface);
  color: var(--danger);
  font-size: 12px;
  line-height: 16px;
}
</style>
