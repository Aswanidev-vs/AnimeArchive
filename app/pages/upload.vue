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
      <p class="dropzone__hint">Images up to {{ MAX_UPLOAD_SIZE_MB }} MB each</p>
    </div>

    <div v-if="selectionError" class="upload__error" role="alert">{{ selectionError }}</div>
    <div v-if="animeLoadError" class="upload__error" role="alert">{{ animeLoadError }}</div>

    <datalist id="series-options">
      <option v-for="a in animeList" :key="a.id" :value="a.title" />
    </datalist>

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
            <span class="queue__label">Title <span class="req">*</span></span>
            <input
              v-model.trim="item.metadata.title"
              class="field"
              placeholder="Name this cut"
            />
          </label>

          <label class="queue__field">
            <span class="queue__label">Series Name <span class="req">*</span></span>
            <input
              v-model.trim="item.metadata.seriesName"
              class="field"
              list="series-options"
              placeholder="Pick a series or type a new name"
              autocomplete="off"
            />
          </label>

          <div class="queue__row">
            <label class="queue__field">
              <span class="queue__label">Season <span class="req">*</span></span>
              <input
                v-model.number="item.metadata.season"
                type="number"
                min="1"
                class="field"
                placeholder="1"
              />
            </label>
            <label class="queue__field">
              <span class="queue__label">Episode <span class="req">*</span></span>
              <input
                v-model.number="item.metadata.episodeNumber"
                type="number"
                min="1"
                class="field"
                placeholder="1"
              />
            </label>
          </div>

          <label class="queue__field">
            <span class="queue__label">Tags <span class="req">*</span></span>
            <div class="tags-input" @click="focusTagInput(item.id)">
              <span v-for="t in tagList(item)" :key="t" class="tag-capsule">
                {{ t }}
                <button
                  type="button"
                  class="tag-capsule__x"
                  :aria-label="`Remove tag ${t}`"
                  @click.stop="removeTag(item, t)"
                >×</button>
              </span>
              <input
                :id="`tag-input-${item.id}`"
                v-model="tagDrafts[item.id]"
                class="tags-input__field"
                placeholder="rain, night"
                @keydown="onTagKeydown(item, $event)"
                @blur="commitTags(item)"
              />
            </div>
          </label>

          <label class="queue__field">
            <span class="queue__label">Timestamp</span>
            <input
              v-model.trim="item.metadata.timecode"
              class="field"
              placeholder="12:34 (optional)"
            />
          </label>

          <p v-if="item.status === 'queued' && missingFields(item).length" class="queue__error">
            Required: {{ missingFields(item).join(', ') }}
          </p>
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
      <span v-if="invalidCount" class="upload__hint">
        Complete the fields marked * for every queued cut.
      </span>
      <button class="btn btn--ghost" :disabled="uploading" @click="clearAll">Clear queue</button>
      <button
        class="btn btn--primary"
        :disabled="uploading || !pendingCount || invalidCount > 0"
        @click="startUpload"
      >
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
// Uncommitted text per queue item while its tags are being typed.
const tagDrafts = ref<Record<string, string>>({})
const pendingCount = computed(() => queue.value.filter((item) => item.status === 'queued').length)

const statusLabel = (status: UploadItem['status']) =>
  ({ queued: 'Queued', uploading: 'Uploading', done: 'Done', error: 'Error' })[status]

const tagList = (item: UploadItem): string[] =>
  Array.isArray(item.metadata.tags) ? item.metadata.tags : []

const commitTags = (item: UploadItem) => {
  const draft = (tagDrafts.value[item.id] ?? '').trim()
  if (!draft) return
  const tags = [...tagList(item)]
  for (const raw of draft.split(',')) {
    const name = raw.trim()
    if (name && !tags.includes(name)) tags.push(name)
  }
  item.metadata.tags = tags
  tagDrafts.value[item.id] = ''
}

const onTagKeydown = (item: UploadItem, event: KeyboardEvent) => {
  if (event.key === ',' || event.key === 'Enter') {
    event.preventDefault()
    commitTags(item)
    return
  }
  if (event.key === 'Backspace' && !(tagDrafts.value[item.id] ?? '')) {
    const tags = tagList(item)
    if (tags.length) item.metadata.tags = tags.slice(0, -1)
  }
}

const removeTag = (item: UploadItem, name: string) => {
  item.metadata.tags = tagList(item).filter((t) => t !== name)
}

const focusTagInput = (id: string) => {
  const el = document.getElementById(`tag-input-${id}`) as HTMLInputElement | null
  el?.focus()
}

const missingFields = (item: UploadItem): string[] => {
  const meta = item.metadata
  const missing: string[] = []
  if (!(meta.title ?? '').trim()) missing.push('Title')
  if (!(meta.seriesName ?? '').trim()) missing.push('Series Name')
  if (!Number.isInteger(Number(meta.season)) || Number(meta.season) < 1) missing.push('Season')
  if (!Number.isInteger(Number(meta.episodeNumber)) || Number(meta.episodeNumber) < 1) {
    missing.push('Episode')
  }
  if (!tagList(item).length && !(tagDrafts.value[item.id] ?? '').trim()) missing.push('Tags')
  return missing
}

const invalidCount = computed(
  () => queue.value.filter((item) => item.status === 'queued' && missingFields(item).length).length,
)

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

  const defaultSeries = animeList.value[0]?.title ?? ''
  for (const f of accepted) {
    const id = `q${Date.now()}-${Math.random()}`
    const previewUrl = URL.createObjectURL(f)
    queue.value.push({
      id,
      file: f,
      previewUrl,
      progress: 0,
      status: 'queued',
      metadata: {
        title: '',
        seriesName: defaultSeries,
        season: 1,
        episodeNumber: 1,
        tags: [],
        timecode: '',
      },
    })
    tagDrafts.value[id] = ''
  }
}

const remove = (id: string) => {
  const item = queue.value.find((q) => q.id === id)
  if (item) URL.revokeObjectURL(item.previewUrl)
  queue.value = queue.value.filter((q) => q.id !== id)
  delete tagDrafts.value[id]
}

const clearAll = () => {
  for (const item of queue.value) URL.revokeObjectURL(item.previewUrl)
  queue.value = []
  tagDrafts.value = {}
}

const startUpload = async () => {
  uploading.value = true
  successCount.value = 0
  for (const item of queue.value) {
    if (item.status !== 'queued') continue
    commitTags(item)
    if (missingFields(item).length) continue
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
  // A newly typed series must show up in the dropdown for the next upload.
  try {
    animeList.value = await api.listAnime()
  } catch {
    /* best-effort refresh; the queue keeps working */
  }
  // clear done after a short delay
  setTimeout(() => {
    for (const item of queue.value.filter((q) => q.status === 'done')) URL.revokeObjectURL(item.previewUrl)
    queue.value = queue.value.filter((q) => q.status !== 'done')
  }, 1500)
}

onMounted(async () => {
  try {
    animeList.value = await api.listAnime()
  } catch (error) {
    animeLoadError.value =
      error instanceof Error ? error.message : 'Could not load series — type a new name instead.'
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
  grid-template-columns: 64px minmax(0, 1fr) 340px auto;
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
.queue__row {
  display: grid;
  grid-template-columns: 1fr 1fr;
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
.req {
  color: var(--danger);
}
.queue__field .field {
  height: 36px;
  font-size: 12px;
}
.tags-input {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  min-height: 36px;
  padding: 3px 6px;
  border: 1px solid var(--line);
  border-radius: var(--radius-field);
  background: var(--elevated);
  cursor: text;
  transition:
    border-color var(--dur-1) var(--ease),
    box-shadow var(--dur-1) var(--ease);
}
.tags-input:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 22%, transparent);
}
.tags-input__field {
  flex: 1 1 90px;
  min-width: 90px;
  height: 26px;
  border: 0;
  outline: none;
  background: transparent;
  color: var(--text);
  font-size: 12px;
  font-family: inherit;
  padding: 0;
}
.tags-input__field::placeholder {
  color: var(--text-muted);
}
.tag-capsule {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 4px 2px 8px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--accent-soft);
  color: var(--text);
  font-size: 11px;
  font-weight: 500;
  white-space: nowrap;
}
.tag-capsule__x {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  padding: 0;
  border: 0;
  border-radius: var(--r-pill);
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1;
  cursor: pointer;
}
.tag-capsule__x:hover,
.tag-capsule__x:focus-visible {
  color: var(--text);
  background: var(--line-strong);
}
.upload__actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}
.upload__hint {
  margin-right: auto;
  font-size: 11px;
  color: var(--text-muted);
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
@media (max-width: 1180px) {
  /* Tablet: the 340px metadata column plus the actions no longer fit beside
     the thumbnail, so the fields take a full-width row of their own. */
  .queue__item {
    grid-template-columns: 64px minmax(0, 1fr);
  }
  .queue__meta {
    grid-column: 1 / -1;
  }
  .queue__remove {
    grid-column: 1 / -1;
    justify-self: start;
  }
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
