<template>
  <div class="collections">
    <PageHeader
      kicker="Archive / Collections"
      title="Collections"
      :description="`${collections.length} shelves of cuts`"
    >
      <template #actions>
        <button class="btn btn--primary" @click="showCreate = true">
          <Plus :size="16" />
          New collection
        </button>
      </template>
    </PageHeader>

    <div class="col-grid">
      <CollectionCard v-for="c in collections" :key="c.id" :collection="c">
        <template #actions>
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

    <AppModal :open="showCreate" kicker="Collection" title="New collection" @close="showCreate = false">
      <label class="form-row">
        <span class="form-label">Name</span>
        <input v-model="newName" class="field" placeholder="e.g. Quiet endings" />
      </label>
      <label class="form-row">
        <span class="form-label">Description</span>
        <textarea v-model="newDesc" class="field" rows="3" placeholder="What belongs on this shelf" />
      </label>
      <template #actions>
        <button class="btn btn--ghost" @click="showCreate = false">Cancel</button>
        <button class="btn btn--primary" :disabled="!newName.trim()" @click="create">Create</button>
      </template>
    </AppModal>

    <AppModal :open="!!editing" kicker="Collection" title="Edit collection" @close="editing = null">
      <label class="form-row">
        <span class="form-label">Name</span>
        <input v-model="editName" class="field" />
      </label>
      <label class="form-row">
        <span class="form-label">Description</span>
        <textarea v-model="editDesc" class="field" rows="3" />
      </label>
      <template #actions>
        <button class="btn btn--ghost" @click="editing = null">Cancel</button>
        <button class="btn btn--primary" :disabled="!editName.trim()" @click="saveEdit">Save</button>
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
import { Plus, Pencil, Trash2 } from '@lucide/vue'
import { api } from '~/services/api/client'
import {
  invalidateCollectionData,
  queryKeys,
  useCollectionsQuery,
} from '~/services/api/queries'
import type { Collection } from '~/services/api/types'

const queryClient = useQueryClient()
const { data: collectionsData } = useCollectionsQuery()
const collections = computed<Collection[]>(() => collectionsData.value ?? [])
const showCreate = ref(false)
const newName = ref('')
const newDesc = ref('')
const editing = ref<string | null>(null)
const editName = ref('')
const editDesc = ref('')
const deleteTarget = ref<Collection | null>(null)

const create = async () => {
  if (!newName.value.trim()) return
  await api.createCollection({ name: newName.value, description: newDesc.value })
  await queryClient.invalidateQueries({ queryKey: queryKeys.collections })
  newName.value = ''
  newDesc.value = ''
  showCreate.value = false
}
const startEdit = (c: Collection) => {
  editing.value = c.id
  editName.value = c.name
  editDesc.value = c.description ?? ''
}
const saveEdit = async () => {
  if (!editing.value) return
  await api.updateCollection(editing.value, { name: editName.value, description: editDesc.value })
  await queryClient.invalidateQueries({ queryKey: queryKeys.collections })
  editing.value = null
}
const askDelete = (c: Collection) => {
  deleteTarget.value = c
}
const confirmDelete = async () => {
  if (!deleteTarget.value) return
  await api.deleteCollection(deleteTarget.value.id)
  await invalidateCollectionData(queryClient)
  deleteTarget.value = null
}
</script>

<style scoped>
.col-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 24px;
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
