<template>
  <div class="collections">
    <PageHeader
      kicker="Archive / Collections"
      title="Collections"
      :description="`${collections.length} shelves of cuts`"
    >
      <template #actions>
        <button v-if="signedIn" type="button" class="btn btn--primary" @click="openCreate">
          <Plus :size="16" />
          New collection
        </button>
      </template>
    </PageHeader>

    <div v-if="collectionsPending" class="grid-shell">
      <div class="col-grid">
        <LoadingSkeleton v-for="i in 6" :key="i" aspect-ratio="3 / 2" />
      </div>
    </div>
    <div v-else-if="collectionsFailed" class="state-panel">
      <EmptyState
        tone="error"
        title="Couldn’t load collections"
        description="The archive API did not answer. Your shelves are still there — try again in a moment."
      >
        <button type="button" class="btn btn--sm" @click="refetch()">
          <RefreshCw :size="14" />
          Try again
        </button>
      </EmptyState>
    </div>
    <div v-else-if="collections.length" class="grid-shell">
      <div class="col-grid">
        <CollectionCard v-for="c in collections" :key="c.id" :collection="c">
          <template v-if="signedIn" #actions>
            <button class="btn btn--sm btn--ghost" @click="startEdit(c)">
              <Pencil :size="14" />
              Edit
            </button>
            <button class="btn btn--sm btn--ghost btn--danger" @click="askDelete(c)">
              <Trash2 :size="14" />
              Delete
            </button>
          </template>
        </CollectionCard>
      </div>
    </div>
    <div v-else class="state-panel">
      <EmptyState
        title="No shelves yet"
        description="Group cuts by mood, arc or rewatch — a collection is just a named shelf."
      >
        <button v-if="signedIn" type="button" class="btn btn--primary btn--sm" @click="openCreate">
          <Plus :size="14" />
          New collection
        </button>
      </EmptyState>
    </div>

    <AppModal :open="showCreate" kicker="Collection" title="New collection" @close="closeCreate">
      <label class="form-row">
        <span class="form-label">Name</span>
        <input
          v-model="newName"
          class="field"
          placeholder="e.g. Quiet endings"
          :disabled="creating"
        />
      </label>
      <label class="form-row">
        <span class="form-label">Description</span>
        <textarea
          v-model="newDesc"
          class="field"
          rows="3"
          placeholder="What belongs on this shelf"
          :disabled="creating"
          @blur="newDesc = formatDescription(newDesc)"
        />
      </label>
      <CollectionVisibilityField
        v-model="newVisibility"
        :signed-in="signedIn"
        :disabled="creating"
      />
      <CollectionCoverField
        v-model="newCover"
        v-model:remove="newCoverRemove"
        existing-url=""
        :disabled="creating"
      />
      <p v-if="createError" class="form-error" role="alert">{{ createError }}</p>
      <template #actions>
        <button type="button" class="btn btn--ghost" :disabled="creating" @click="closeCreate">
          Cancel
        </button>
        <button
          type="button"
          class="btn btn--primary"
          :disabled="!newName.trim() || creating"
          @click="create"
        >
          {{ creating ? 'Creating…' : 'Create' }}
        </button>
      </template>
    </AppModal>

    <AppModal :open="!!editing" kicker="Collection" title="Edit collection" @close="closeEdit">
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
        :key="editing ?? 'edit'"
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
      :open="!!deleteTarget"
      title="Delete collection"
      :description="
        deleteTarget
          ? `“${deleteTarget.name}” will be removed. Its ${deleteTarget.screenshotIds.length} cuts stay in the archive.`
          : ''
      "
      confirm-label="Delete"
      @cancel="deleteTarget = null"
      @confirm="confirmDelete"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { Plus, Pencil, Trash2, RefreshCw } from '@lucide/vue'
import { api } from '~/services/api/client'
import { errorMessage } from '~/services/api/http'
import {
  invalidateCollectionData,
  queryKeys,
  useCollectionsQuery,
  useSessionQuery,
} from '~/services/api/queries'
import type {
  Collection,
  CollectionUpdateInput,
  CollectionVisibility,
} from '~/services/api/types'
import LoadingSkeleton from '~/components/ui/LoadingSkeleton.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'
import { formatDescription } from '~/utils/description'

const queryClient = useQueryClient()
const {
  data: collectionsData,
  isPending: collectionsPending,
  isError: collectionsFailed,
  refetch,
} = useCollectionsQuery()
const { data: sessionData } = useSessionQuery()
const signedIn = computed(() => Boolean(sessionData.value))
const collections = computed<Collection[]>(() => collectionsData.value ?? [])
const showCreate = ref(false)
const newName = ref('')
const newDesc = ref('')
const newVisibility = ref<CollectionVisibility>('shared')
const newCover = ref<File | null>(null)
const newCoverRemove = ref(false)
const creating = ref(false)
const createError = ref('')
const editing = ref<string | null>(null)
const editName = ref('')
const editDesc = ref('')
const editVisibility = ref<CollectionVisibility>('shared')
const editCoverUrl = ref('')
const editCover = ref<File | null>(null)
const editRemoveCover = ref(false)
const saving = ref(false)
const editError = ref('')
const deleteTarget = ref<Collection | null>(null)

const resetCreate = () => {
  newName.value = ''
  newDesc.value = ''
  newVisibility.value = 'shared'
  newCover.value = null
  newCoverRemove.value = false
  createError.value = ''
}
const openCreate = () => {
  if (!signedIn.value) return
  resetCreate()
  showCreate.value = true
}
const closeCreate = () => {
  if (creating.value) return
  showCreate.value = false
  resetCreate()
}
const create = async () => {
  if (!signedIn.value || !newName.value.trim() || creating.value) return
  creating.value = true
  createError.value = ''
  try {
    await api.createCollection({
      name: newName.value.trim(),
      description: newDesc.value,
      visibility: newVisibility.value,
      cover: newCover.value,
    })
    await queryClient.invalidateQueries({ queryKey: queryKeys.collections })
    resetCreate()
    showCreate.value = false
  } catch (error) {
    createError.value = errorMessage(error, 'Could not create the collection.')
  } finally {
    creating.value = false
  }
}
const resetEdit = () => {
  editing.value = null
  editName.value = ''
  editDesc.value = ''
  editVisibility.value = 'shared'
  editCoverUrl.value = ''
  editCover.value = null
  editRemoveCover.value = false
  editError.value = ''
}
const startEdit = (c: Collection) => {
  if (!signedIn.value) return
  editName.value = c.name
  editDesc.value = c.description ?? ''
  editVisibility.value = c.visibility ?? 'shared'
  editCoverUrl.value = c.coverUrl ?? ''
  editCover.value = null
  editRemoveCover.value = false
  editError.value = ''
  editing.value = c.id
}
const closeEdit = () => {
  if (saving.value) return
  resetEdit()
}
const saveEdit = async () => {
  if (!signedIn.value || !editing.value || !editName.value.trim() || saving.value) return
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
    const updated = await api.updateCollection(editing.value, payload)
    if (!updated) {
      editError.value = 'This collection is no longer available. It may have been deleted.'
      return
    }
    await queryClient.invalidateQueries({ queryKey: queryKeys.collections })
    resetEdit()
  } catch (error) {
    editError.value = errorMessage(error, 'Could not save the collection.')
  } finally {
    saving.value = false
  }
}
const askDelete = (c: Collection) => {
  if (!signedIn.value) return
  deleteTarget.value = c
}
const confirmDelete = async () => {
  if (!signedIn.value || !deleteTarget.value) return
  await api.deleteCollection(deleteTarget.value.id)
  await invalidateCollectionData(queryClient)
  deleteTarget.value = null
}
</script>

<style scoped>
/* Same content-driven tiers as the home collection grid: 1 column under 420px,
   2 from 420, 3 from 560, 4 from 1000 — so the column count never changes at the
   768 or 1024 shell boundaries. */
.grid-shell {
  container-type: inline-size;
}
.col-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
}
@container (min-width: 420px) {
  .col-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container (min-width: 560px) {
  .col-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 24px 20px;
  }
}
@container (min-width: 1000px) {
  .col-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}
.state-panel {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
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
