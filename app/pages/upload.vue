<template>
  <div class="upload">
    <PageHeader
      kicker="Archive / Upload"
      title="Upload"
      description="Add screenshots to the archive. Metadata is indexed as you go."
    />

    <div
      class="dropzone"
      :class="{ 'is-dragging': dragging }"
      role="button"
      tabindex="0"
      @click="pick"
      @keydown.enter="pick"
      @keydown.space.prevent="pick"
      @dragover.prevent="dragging = true"
      @dragleave="dragging = false"
      @drop.prevent="onDrop"
    >
      <input ref="fileInput" type="file" multiple accept="image/*" hidden @change="onPick" />
      <Upload :size="24" class="dropzone__icon" />
      <p class="dropzone__title">Drop images here or browse</p>
      <p class="dropzone__hint">Images up to 50 MB each</p>
    </div>

    <div v-if="selectionError" class="upload__error" role="alert">{{ selectionError }}</div>
    <div v-if="animeLoadError" class="upload__error" role="alert">{{ animeLoadError }}</div>

    <section v-if="queue.length" class="queue">
      <div class="section-head">
        <h2 class="section-title">Queue</h2>
        <span class="code">{{ queue.length }} files</span>
      </div>

      <div v-for="item in queue" :key="item.id" class="queue__item">
        <img :src="item.previewUrl" alt="" class="queue__thumb" />
        <div class="queue__info">
          <div class="queue__name">{{ item.file.name }}</div>
          <div class="queue__size">{{ (item.file.size / 1024 / 1024).toFixed(2) }} MB</div>
          <div class="queue__bar">
            <span
              class="queue__fill"
              :class="item.status"
              :style="{ transform: `scaleX(${item.progress / 100})` }"
            />
          </div>
          <div class="queue__status">{{ statusLabel(item.status) }}</div>
          <div v-if="item.error" class="queue__error" role="alert">{{ item.error }}</div>
        </div>

        <div class="queue__meta">
          <label class="queue__field">
            <span class="queue__label">Series</span>
            <select v-model="item.metadata.animeId" class="field">
              <option v-for="a in animeList" :key="a.id" :value="a.id">{{ a.title }}</option>
            </select>
          </label>
          <label class="queue__field">
            <span class="queue__label">Episode</span>
            <input
              v-model.number="item.metadata.episodeNumber"
              type="number"
              min="1"
              :max="episodeMax(item.metadata.animeId)"
              class="field"
              placeholder="1"
            />
          </label>
          <label class="queue__field">
            <span class="queue__label">Tags</span>
            <input v-model="item.metadata.tags" class="field" placeholder="rain, night" />
          </label>
        </div>

        <button
          v-if="item.status !== 'uploading'"
          class="btn btn--sm btn--ghost btn--danger queue__remove"
          @click="remove(item.id)"
        >
          Remove
        </button>
      </div>
    </section>

    <div v-if="queue.length" class="upload__actions">
      <button class="btn btn--ghost" :disabled="uploading" @click="clearAll">Clear queue</button>
      <button class="btn btn--primary" :disabled="uploading || !pendingCount" @click="startUpload">
        <Upload :size="16" />
        {{ uploading ? 'Uploading' : `Upload ${pendingCount} ${pendingCount === 1 ? 'cut' : 'cuts'}` }}
      </button>
    </div>

    <div v-if="successCount" class="success" role="status">
      <Check :size="14" />
      {{ successCount }} {{ successCount === 1 ? 'cut' : 'cuts' }} added to the archive
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Upload, Check } from '@lucide/vue'
import { api } from '~/services/api/client'
import type { UploadItem, Anime } from '~/services/api/types'

const runtimeConfig = useRuntimeConfig()
const MAX_UPLOAD_SIZE_MB = Number(runtimeConfig.public.maxUploadSizeMb) || 50
const MAX_UPLOAD_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024
const fileInput = ref<HTMLInputElement | null>(null)
const dragging = ref(false)
const queue = ref<UploadItem[]>([])
const animeList = ref<Anime[]>([])
const uploading = ref(false)
const successCount = ref(0)
const selectionError = ref('')
const animeLoadError = ref('')
const pendingCount = computed(() => queue.value.filter((item) => item.status === 'queued').length)

const statusLabel = (status: UploadItem['status']) =>
  ({ queued: 'Queued', uploading: 'Uploading', done: 'Done', error: 'Error' })[status]

// The form cannot know a series' episode count on its own, so cap the field at
// the selected series' real count rather than letting an unreachable reel be typed.
const episodeMax = (animeId?: string) =>
  animeList.value.find((a) => a.id === animeId)?.episodeCount ?? 1

const pick = () => fileInput.value?.click()

const onPick = (e: Event) => {
  const input = e.target as HTMLInputElement
  const files = input.files
  if (files) addFiles(Array.from(files))
  // Selecting the same file again must still emit a change event after a
  // failed upload or a rejected selection.
  input.value = ''
}

const onDrop = (e: DragEvent) => {
  dragging.value = false
  const files = e.dataTransfer?.files
  if (files) addFiles(Array.from(files))
}

const addFiles = (files: File[]) => {
  selectionError.value = ''
  if (!animeList.value.length) {
    selectionError.value = animeLoadError.value || 'Load a series before adding images.'
    return
  }
  const defaultAnimeId = animeList.value[0]?.id
  if (!defaultAnimeId) {
    selectionError.value = 'Select a series before adding images.'
    return
  }

  const rejected: string[] = []
  const accepted: File[] = []
  for (const file of files) {
    if (!file.type.startsWith('image/')) {
      rejected.push(`${file.name}: not an image`)
    } else if (file.size > MAX_UPLOAD_BYTES) {
      rejected.push(`${file.name}: larger than ${MAX_UPLOAD_SIZE_MB} MB`)
    } else {
      accepted.push(file)
    }
  }

  if (rejected.length) {
    selectionError.value = `Skipped ${rejected.join('; ')}.`
  }

  for (const f of accepted) {
    const previewUrl = URL.createObjectURL(f)
    queue.value.push({
      id: `q${Date.now()}-${Math.random()}`,
      file: f,
      previewUrl,
      progress: 0,
      status: 'queued',
      metadata: { animeId: defaultAnimeId, episodeNumber: 1, tags: '' },
    })
  }
}

const remove = (id: string) => {
  const item = queue.value.find((q) => q.id === id)
  if (item) URL.revokeObjectURL(item.previewUrl)
  queue.value = queue.value.filter((q) => q.id !== id)
}

const clearAll = () => {
  for (const item of queue.value) URL.revokeObjectURL(item.previewUrl)
  queue.value = []
}

const startUpload = async () => {
  uploading.value = true
  successCount.value = 0
  for (const item of queue.value) {
    if (item.status !== 'queued') continue
    item.status = 'uploading'
    try {
      await api.upload(item)
      item.progress = 100
      item.status = 'done'
      successCount.value++
    } catch (error) {
      item.status = 'error'
      item.error = error instanceof Error ? error.message : 'Upload failed'
    }
  }
  uploading.value = false
  // clear done after a short delay
  setTimeout(() => {
    for (const item of queue.value.filter((q) => q.status === 'done')) URL.revokeObjectURL(item.previewUrl)
    queue.value = queue.value.filter((q) => q.status !== 'done')
  }, 1500)
}

onMounted(async () => {
  try {
    animeList.value = await api.listAnime()
    if (!animeList.value.length) {
      animeLoadError.value = 'Create a series before uploading screenshots.'
    }
  } catch (error) {
    animeLoadError.value = error instanceof Error ? error.message : 'Could not load series.'
  }
})
</script>

<style scoped>
.upload {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.dropzone {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 48px 24px;
  border: 1px dashed var(--line-strong);
  border-radius: var(--radius-panel);
  background: transparent;
  text-align: center;
  color: var(--text-2);
  cursor: pointer;
  transition:
    border-color var(--dur-2) var(--ease),
    background-color var(--dur-2) var(--ease);
}
.dropzone:hover,
.dropzone:focus-visible {
  border-color: var(--text-muted);
}
.dropzone.is-dragging {
  border-color: var(--accent);
  background: var(--surface);
}
.dropzone__icon {
  color: var(--text-muted);
  margin-bottom: 4px;
}
.dropzone__title {
  font-family: var(--font-display);
  font-size: 20px;
  line-height: 26px;
  font-weight: 600;
  color: var(--text);
}
.dropzone__hint {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
}
.queue {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.queue__item {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr) 280px auto;
  gap: 14px;
  align-items: center;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--surface);
}
.queue__thumb {
  width: 64px;
  height: 64px;
  object-fit: cover;
  border-radius: var(--r-2);
  border: 1px solid var(--line);
}
.queue__info {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.queue__name {
  font-size: 13px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.queue__size {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.queue__bar {
  height: 4px;
  border-radius: var(--r-pill);
  margin-top: 6px;
  background: var(--raised);
  overflow: hidden;
}
.queue__fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--accent);
  transform-origin: left;
  transition: transform 120ms linear;
}
.queue__fill.done {
  background: var(--positive);
}
.queue__fill.error {
  background: var(--danger);
}
.queue__status {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  margin-top: 3px;
}
.queue__error,
.upload__error {
  color: var(--danger);
  font-size: 11px;
  line-height: 15px;
}
.upload__error {
  padding: 10px 14px;
  border: 1px solid var(--line);
  border-left: 2px solid var(--danger);
  border-radius: var(--r-3);
  background: var(--surface);
}
.queue__meta {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.queue__field {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.queue__label {
  font-size: 11px;
  font-weight: 500;
  line-height: 14px;
  color: var(--text-muted);
}
.queue__field .field {
  height: 36px;
  font-size: 12px;
}
.upload__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
.success {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border: 1px solid var(--line);
  border-left: 2px solid var(--positive);
  border-radius: var(--r-3);
  background: var(--surface);
  color: var(--text-2);
  font-size: 13px;
}
@media (max-width: 767px) {
  .queue__item {
    grid-template-columns: 56px minmax(0, 1fr);
  }
  .queue__thumb {
    width: 56px;
    height: 56px;
  }
  .queue__meta {
    grid-column: 1 / -1;
  }
  .queue__remove {
    grid-column: 1 / -1;
    justify-self: start;
  }
}
</style>
