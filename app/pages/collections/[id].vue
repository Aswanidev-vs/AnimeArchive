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
        :description="collection.description || `${shots.length} cuts on this shelf`"
      >
        <template #actions>
          <span v-if="selected.size" class="selection">
            <span class="selection__count">{{ selected.size }} selected</span>
            <button type="button" class="btn btn--sm btn--danger" :disabled="removing" @click="removeSelected">
              Remove from shelf
            </button>
            <button type="button" class="btn btn--sm btn--ghost" @click="clearSelection">Clear</button>
          </span>
          <button type="button" class="btn btn--sm btn--ghost" @click="startEdit">
            <Pencil :size="14" />
            Edit
          </button>
          <button type="button" class="btn btn--sm btn--ghost btn--danger" @click="askDelete">
            <Trash2 :size="14" />
            Delete shelf
          </button>
        </template>
      </PageHeader>

      <GalleryGrid
        v-if="shots.length || loading"
        :items="shots"
        :loading="loading"
        mode="masonry"
        :selected="selected"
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

    <div v-else-if="!loading" class="missing">
      <h2 class="missing__title">Shelf not found</h2>
      <p class="missing__text">This collection may have been deleted.</p>
      <NuxtLink to="/collections" class="btn btn--sm">Back to collections</NuxtLink>
    </div>

    <AppModal :open="showEdit" kicker="Collection" title="Edit collection" @close="showEdit = false">
      <label class="form-row">
        <span class="form-label">Name</span>
        <input v-model="editName" class="field" />
      </label>
      <label class="form-row">
        <span class="form-label">Description</span>
        <textarea v-model="editDesc" class="field" rows="3" />
      </label>
      <template #actions>
        <button type="button" class="btn btn--ghost" @click="showEdit = false">Cancel</button>
        <button type="button" class="btn btn--primary" :disabled="!editName.trim() || saving" @click="saveEdit">Save</button>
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
import { useRouter } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import { ArrowLeft, Pencil, Trash2 } from '@lucide/vue'
import { api } from '~/services/api/client'
import {
  invalidateCollectionData,
  queryKeys,
  toggleFavouriteAndInvalidate,
  useCollectionQuery,
  useScreenshotsQuery,
} from '~/services/api/queries'
import type { Collection, Screenshot } from '~/services/api/types'
import GalleryGrid from '~/components/gallery/GalleryGrid.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'
import ImageViewer from '~/components/viewer/ImageViewer.vue'
import ConfirmationDialog from '~/components/ui/ConfirmationDialog.vue'

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const collectionId = String(route.params.id)

const { data: collectionData, isPending: collectionPending } = useCollectionQuery(collectionId)
const { data: shotsData, isPending: shotsPending } = useScreenshotsQuery({ collectionId })
const collection = computed<Collection | null>(() => collectionData.value ?? null)
const shots = computed<Screenshot[]>(() => shotsData.value ?? [])
const loading = computed(() => collectionPending.value || shotsPending.value)
const selected = ref<Set<string>>(new Set())
const removing = ref(false)
const viewerOpen = ref(false)
const viewerStart = ref('')
const showEdit = ref(false)
const editName = ref('')
const editDesc = ref('')
const saving = ref(false)
const showDelete = ref(false)

const toggleSelect = (id: string) => {
  const next = new Set(selected.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selected.value = next
}
const clearSelection = () => {
  selected.value = new Set()
}

const handleFav = async (id: string) => {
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
  if (!collection.value || !selected.value.size || removing.value) return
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

const startEdit = () => {
  if (!collection.value) return
  editName.value = collection.value.name
  editDesc.value = collection.value.description ?? ''
  showEdit.value = true
}

const saveEdit = async () => {
  if (!collection.value || !editName.value.trim() || saving.value) return
  saving.value = true
  try {
    await api.updateCollection(collection.value.id, {
      name: editName.value,
      description: editDesc.value,
    })
    showEdit.value = false
    await queryClient.invalidateQueries({ queryKey: queryKeys.collections })
  } finally {
    saving.value = false
  }
}

const askDelete = () => {
  showDelete.value = true
}

const confirmDelete = async () => {
  if (!collection.value) return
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
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
  transition: color var(--dur-1) var(--ease);
}
.back-link:hover {
  color: var(--accent);
}
.selection {
  display: flex;
  align-items: center;
  gap: 8px;
}
.selection__count {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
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
</style>
