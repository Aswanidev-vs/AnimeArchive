<template>
  <div class="upload">
    <PageHeader
      kicker="Archive / Upload"
      title="Upload"
      description="Add episode screenshots or artworks to the archive. Metadata is indexed as you go."
    />

    <template v-if="isSignedIn">
    <!-- Uploads run in a pool, so the button label alone cannot carry progress. -->
    <p class="sr-only" role="status" aria-live="polite">{{ uploadAnnouncement }}</p>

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
      <input ref="fileInput" type="file" multiple :accept="acceptedMimeTypes" hidden @change="onPick" />
      <Upload :size="24" class="dropzone__icon" />
      <p class="dropzone__title">
        {{
          audioOnly
            ? 'Drop audio here or browse'
            : uploadKind === 'artwork'
              ? 'Drop images here or browse'
              : screenshotOnly
                ? 'Drop images here or browse'
                : 'Drop images and video here or browse'
        }}
      </p>
      <p class="dropzone__hint">
        {{
          audioOnly
            ? 'Audio up to'
            : uploadKind === 'artwork' || screenshotOnly
              ? 'Images up to'
              : 'Images and video up to'
        }}
        {{ MAX_UPLOAD_SIZE_MB }} MB each
      </p>
    </div>

    <div class="up-segment" role="group" aria-label="Upload type">
      <button
        type="button"
        class="up-segment__btn"
        :class="{ 'is-active': !audioOnly && screenshotOnly && uploadKind !== 'artwork' }"
        :aria-pressed="!audioOnly && screenshotOnly && uploadKind !== 'artwork'"
        @click="selectSegment('screenshots')"
      >
        Screenshots
      </button>
      <button
        type="button"
        class="up-segment__btn"
        :class="{ 'is-active': !audioOnly && !screenshotOnly && uploadKind !== 'artwork' }"
        :aria-pressed="!audioOnly && !screenshotOnly && uploadKind !== 'artwork'"
        @click="selectSegment('clips')"
      >
        Episode clips
      </button>
      <button
        type="button"
        class="up-segment__btn"
        :class="{ 'is-active': audioOnly }"
        :aria-pressed="audioOnly"
        @click="selectSegment('audio')"
      >
        Episode audio
      </button>
      <button
        type="button"
        class="up-segment__btn"
        :class="{ 'is-active': uploadKind === 'artwork' }"
        :aria-pressed="uploadKind === 'artwork'"
        @click="setUploadKind('artwork')"
      >
        Artwork
      </button>
    </div>

    <div v-if="selectionError" class="upload__error" role="alert">{{ selectionError }}</div>
    <div v-if="animeLoadError" class="upload__error" role="alert">{{ animeLoadError }}</div>

    <div v-if="queue.length && !modalOpen" class="up-summary">
      <span>{{ queue.length }} {{ itemNoun(queue.length) }} queued</span>
      <button type="button" class="btn btn--sm" @click="modalOpen = true">Review queue</button>
    </div>

    <div v-if="successCount" class="success">
      <Check :size="14" aria-hidden="true" />
      {{ successCount }} {{ nounFor(successKind, successCount) }} added to the archive
    </div>

    <AppModal
      :open="modalOpen"
      :title="audioOnly ? 'Upload audio' : uploadKind === 'artwork' ? 'Upload artworks' : 'Upload cuts'"
      :kicker="`${queue.length} in queue`"
      wide
      @close="closeModal"
    >
      <div class="up-kind" role="group" aria-label="Upload type">
        <button
          type="button"
          class="up-kind__btn"
          :class="{ 'is-active': !audioOnly && screenshotOnly && uploadKind !== 'artwork' }"
          :aria-pressed="!audioOnly && screenshotOnly && uploadKind !== 'artwork'"
          :disabled="uploading"
          @click="selectSegment('screenshots')"
        >
          Screenshots
        </button>
        <button
          type="button"
          class="up-kind__btn"
          :class="{ 'is-active': !audioOnly && !screenshotOnly && uploadKind !== 'artwork' }"
          :aria-pressed="!audioOnly && !screenshotOnly && uploadKind !== 'artwork'"
          :disabled="uploading"
          @click="selectSegment('clips')"
        >
          Episode clips
        </button>
        <button
          type="button"
          class="up-kind__btn"
          :class="{ 'is-active': audioOnly }"
          :aria-pressed="audioOnly"
          :disabled="uploading"
          @click="selectSegment('audio')"
        >
          Episode audio
        </button>
        <button
          type="button"
          class="up-kind__btn"
          :class="{ 'is-active': uploadKind === 'artwork' }"
          :aria-pressed="uploadKind === 'artwork'"
          :disabled="uploading"
          @click="setUploadKind('artwork')"
        >
          Artwork
        </button>
      </div>

      <div v-if="activeItem" class="up-grid">
        <div class="up-preview-col">
          <div class="up-preview">
            <img v-if="activeItem.file.type.startsWith('image/')" :src="activeItem.previewUrl" :alt="activeItem.file.name" />
            <video v-else-if="activeItem.file.type.startsWith('video/')" :src="activeItem.previewUrl" class="up-preview-media" muted playsinline preload="metadata" />
            <div v-else class="up-preview-media up-preview-audio" aria-hidden="true"><Music :size="40" /></div>
          </div>
          <div class="queue__info">
            <div class="queue__name">{{ activeItem.file.name }}</div>
            <div class="queue__size">{{ (activeItem.file.size / 1024 / 1024).toFixed(2) }} MB</div>
            <div class="queue__bar">
              <span
                class="queue__fill"
                :class="activeItem.status"
                :style="{ transform: `scaleX(${activeItem.progress / 100})` }"
              />
            </div>
            <div class="queue__status">{{ activeItem.transcoding ? 'Transcoding…' : statusLabel(activeItem.status) }}</div>
            <div v-if="activeItem.error" class="queue__error" role="alert">{{ activeItem.error }}</div>
          </div>
          <button
            v-if="activeItem.status !== 'uploading'"
            type="button"
            class="btn btn--sm btn--ghost btn--danger up-remove"
            @click="remove(activeItem.id)"
          >
            Remove
          </button>
        </div>

        <div class="queue__meta">
          <label class="queue__field">
            <span class="queue__label">Title <span class="req">*</span></span>
            <input
              :id="titleFieldId(activeItem.id)"
              v-model.trim="activeItem.metadata.title"
              class="field"
              :placeholder="uploadKind === 'artwork' ? 'Name this artwork' : 'Name this cut'"
            />
          </label>

          <SeriesAutocomplete
            :key="activeItem.id"
            :item-id="activeItem.id"
            :model-value="activeItem.metadata.seriesName ?? ''"
            @update:model-value="onSeriesInput(activeItem, $event)"
            @select="onSeriesSelect(activeItem, $event)"
          />

          <label class="queue__field">
            <span class="queue__label">Type</span>
            <select v-model="activeItem.metadata.mediaType" class="field">
              <option v-for="o in MEDIA_TYPE_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</option>
            </select>
          </label>

          <template v-if="activeItem.metadata.kind !== 'artwork'">
            <div class="queue__row">
              <label class="queue__field">
                <span class="queue__label">Season <span class="req">*</span></span>
                <input
                  v-model.number="activeItem.metadata.season"
                  type="number"
                  min="1"
                  class="field"
                  placeholder="1"
                  @change="episodeTitleAutofill.scheduleRefresh()"
                />
              </label>
              <label class="queue__field">
                <span class="queue__label">Episode <span class="req">*</span></span>
                <input
                  v-model.number="activeItem.metadata.episodeNumber"
                  type="number"
                  min="1"
                  class="field"
                  placeholder="1"
                  @change="episodeTitleAutofill.scheduleRefresh()"
                />
              </label>
            </div>

            <label class="queue__field">
              <span class="queue__label">Episode title <span class="queue__optional">(optional)</span></span>
              <input
                :value="activeItem.metadata.episodeTitle ?? ''"
                class="field"
                maxlength="255"
                placeholder="Optional — auto-filled when found"
                aria-describedby="episode-title-hint"
                :aria-invalid="itemHasEpisodeTitleConflict(activeItem)"
                @input="onEpisodeTitleInput(activeItem, $event)"
                @change="episodeTitleAutofill.scheduleRefresh()"
              />
              <span id="episode-title-hint" class="queue__hint">
                Leave blank to keep this episode's current title; enter a name to title a new or untitled episode.
              </span>
              <span v-if="episodeTitleAutofill.hint.value" class="queue__hint">
                {{ episodeTitleAutofill.hint.value }}
              </span>
              <p v-if="itemHasEpisodeTitleConflict(activeItem)" class="queue__error" role="alert">
                Another queued cut for this episode has a different title — make them match before uploading.
              </p>
            </label>
          </template>

          <label class="queue__field">
            <span class="queue__label">Tags <span class="req">*</span></span>
            <div class="tags-input" @click="focusTagInput(activeItem.id)">
              <span v-for="t in tagList(activeItem)" :key="t" class="tag-capsule">
                {{ t }}
                <button
                  type="button"
                  class="tag-capsule__x"
                  :aria-label="`Remove tag ${t}`"
                  @click.stop="removeTag(activeItem, t)"
                >×</button>
              </span>
              <input
                :id="`tag-input-${activeItem.id}`"
                v-model="tagDrafts[activeItem.id]"
                class="tags-input__field"
                placeholder="rain, night"
                @keydown="onTagKeydown(activeItem, $event)"
                @blur="commitTags(activeItem)"
              />
            </div>
          </label>

          <label v-if="activeItem.metadata.kind !== 'artwork'" class="queue__field">
            <span class="queue__label">Timestamp</span>
            <input
              v-model.trim="activeItem.metadata.timecode"
              class="field"
              placeholder="12:34 (optional)"
            />
          </label>

          <label v-if="activeItem.file.type.startsWith('audio/')" class="queue__field">
            <span class="queue__label">Audio type <span class="queue__optional">(optional)</span></span>
            <select v-model="activeItem.metadata.audioType" class="field">
              <option value="">Not sure</option>
              <option value="op">OP — opening</option>
              <option value="ed">ED — ending</option>
              <option value="theme">Theme</option>
              <option value="ost">OST</option>
            </select>
          </label>

          <label v-if="activeItem.file.type.startsWith('audio/')" class="queue__field">
            <span class="queue__label">Cover image <span class="queue__optional">(optional)</span></span>
            <div class="up-cover">
              <img v-if="activeItem.coverPreviewUrl" :src="activeItem.coverPreviewUrl" alt="" class="up-cover__img" />
              <div class="up-cover__actions">
                <button type="button" class="btn btn--sm btn--ghost" @click="pickCover">
                  {{ activeItem.coverFile ? 'Change cover' : 'Upload cover' }}
                </button>
                <button
                  v-if="activeItem.coverFile"
                  type="button"
                  class="btn btn--sm btn--ghost btn--danger"
                  @click="removeCover(activeItem.id)"
                >
                  Remove
                </button>
              </div>
            </div>
            <span class="queue__hint">PNG, JPEG, WebP or GIF, up to 5 MB. Falls back to the series cover if left empty.</span>
            <p v-if="activeItem.coverError" class="queue__error" role="alert">{{ activeItem.coverError }}</p>
            <input ref="coverInput" type="file" accept="image/png,image/jpeg,image/webp,image/gif" class="sr-only" aria-label="Choose a cover image" @change="onCoverFile" />
          </label>

          <label class="queue__field">
            <span class="queue__label">Characters <span class="queue__optional">(optional)</span></span>
            <input
              v-model="activeItem.metadata.characters"
              class="field"
              placeholder="Ren, Yuki"
              aria-describedby="characters-hint"
            />
            <span id="characters-hint" class="queue__hint">Separate characters with commas.</span>
          </label>

          <label class="queue__field">
            <span class="queue__label">Notes <span class="queue__optional">(optional)</span></span>
            <textarea
              v-model="activeItem.metadata.notes"
              class="field"
              rows="3"
              placeholder="Anything else about this frame"
            />
          </label>

          <p v-if="activeItem.status === 'queued' && missingFields(activeItem).length" class="queue__error">
            Required: {{ missingFields(activeItem).join(', ') }}
          </p>
        </div>
      </div>

      <template #actions>
        <div class="up-foot">
          <div v-if="queue.length" class="up-strip-row">
            <div class="up-strip" role="group" :aria-label="audioOnly ? 'Queued audio' : uploadKind === 'artwork' ? 'Queued artworks' : screenshotOnly ? 'Queued screenshots' : 'Queued cuts'">
              <div
                v-for="item in queue"
                :key="item.id"
                class="up-slot"
                :class="{
                  'is-active': item.id === activeId,
                  'is-dragging': item.id === draggingQueueId,
                  'is-drop-target': item.id === dragOverQueueId && item.id !== draggingQueueId,
                }"
                :data-queue-id="item.id"
                title="Drag, or press the arrow keys, to reorder"
                @pointerdown="onQueuePointerDown(item, $event)"
              >
                <button
                  type="button"
                  class="up-thumb"
                  :class="{ [`is-${item.status}`]: true }"
                  :aria-pressed="item.id === activeId"
                  :aria-label="`Edit ${item.file.name} (drag or use left and right arrow keys to reorder)`"
                  @click="selectQueueItem(item)"
                  @keydown.left.prevent="moveQueueItem(item.id, -1)"
                  @keydown.right.prevent="moveQueueItem(item.id, 1)"
                >
                  <img v-if="item.file.type.startsWith('image/')" :src="item.previewUrl" alt="" draggable="false" />
                  <video v-else-if="item.file.type.startsWith('video/')" :src="item.previewUrl" muted playsinline preload="metadata" />
                  <span v-else class="up-thumb__audio" aria-hidden="true"><Music :size="18" /></span>
                  <span v-if="item.status === 'done'" class="up-thumb__check"><Check :size="12" /></span>
                </button>
                <button
                  type="button"
                  class="up-thumb__remove"
                  :disabled="item.status === 'uploading'"
                  :aria-label="`Remove ${item.file.name} from queue`"
                  title="Remove from queue"
                  @pointerdown.stop
                  @click.stop="remove(item.id)"
                >
                  <X :size="11" />
                </button>
              </div>
            </div>
            <!-- Sits outside the scrolling strip so a long queue can still take
                 another image without closing the modal to reach the dropzone. -->
            <button
              type="button"
              class="up-add"
              aria-label="Add more images"
              title="Add more images"
              @click="pick"
            >
              <Plus :size="18" aria-hidden="true" />
            </button>
          </div>

          <div class="up-foot__actions">
            <span v-if="hasEpisodeTitleConflicts" class="upload__hint">
              Align episode titles for queued cuts of the same episode before uploading.
            </span>
            <span v-else-if="invalidCount" class="upload__hint">
              Complete the fields marked * for every queued {{ uploadKind === 'artwork' ? 'artwork' : 'cut' }}.
            </span>
            <button type="button" class="btn btn--ghost" :disabled="uploading" @click="clearAll">Clear queue</button>
            <button
              v-if="uploading || pendingCount"
              type="button"
              class="btn btn--primary"
              :disabled="uploading || invalidCount > 0 || hasEpisodeTitleConflicts"
              :aria-busy="uploading"
              @click="startUpload"
            >
              <Upload :size="16" />
              {{ uploading ? 'Uploading…' : `Upload ${pendingCount} ${itemNoun(pendingCount)}` }}
            </button>
            <button v-else type="button" class="btn btn--primary" @click="closeModal">Done</button>
          </div>
        </div>
      </template>
    </AppModal>
    </template>

    <EmptyState
      v-else-if="!sessionPending"
      title="Sign in to upload"
      description="Uploading and editing need a member account. Anyone can browse the archive read-only."
    >
      <NuxtLink to="/settings" class="btn btn--primary btn--sm">Sign in</NuxtLink>
    </EmptyState>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { Upload, Check, Plus, X, Music } from '@lucide/vue'
import SeriesAutocomplete from '~/components/upload/SeriesAutocomplete.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'
import { useAuth } from '~/composables/useAuth'
import { api } from '~/services/api/client'
import { useRoute } from 'vue-router'
import { transcodeMedia } from '~/services/media/transcode'
import { invalidateUploadData, useAnimeQuery } from '~/services/api/queries'
import type { ImageKind, MediaType, UploadItem } from '~/services/api/types'
import type { AnimeSeriesSuggestion } from '~/services/anilist'
import {
  useEpisodeTitleAutofill,
  type EpisodeTitleAutofillSnapshot,
} from '~/composables/useEpisodeTitleAutofill'

const MEDIA_TYPE_OPTIONS: { value: MediaType; label: string }[] = [
  { value: 'series', label: 'Series' },
  { value: 'movie', label: 'Movie' },
  { value: 'ova', label: 'OVA' },
  { value: 'ona', label: 'ONA' },
]

const runtimeConfig = useRuntimeConfig()
const { isSignedIn, isPending: sessionPending } = useAuth()
const MAX_UPLOAD_SIZE_MB = Number(runtimeConfig.public.maxUploadSizeMb) || 50
const MAX_UPLOAD_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024
const fileInput = ref<HTMLInputElement | null>(null)
const coverInput = ref<HTMLInputElement | null>(null)
const dragging = ref(false)
const queue = ref<UploadItem[]>([])
// Modal-level mode: new files and all queued (not yet uploading) entries take
// this kind. Episode screenshots remain the default.
const uploadKind = ref<ImageKind>('screenshot')
const nounFor = (kind: ImageKind, count: number) =>
  kind === 'artwork'
    ? count === 1 ? 'artwork' : 'artworks'
    : count === 1 ? 'cut' : 'cuts'
const itemNoun = (count: number) => nounFor(uploadKind.value, count)
const successKind = ref<ImageKind>('screenshot')
const audioOnly = ref(false)
// Screenshots mode keeps the upload to still images, mirroring the original
// two-toggle upload page; clips mode (the multimedia default) also takes video.
const screenshotOnly = ref(true)
const acceptedMimeTypes = computed(() => {
  if (audioOnly.value) return 'audio/*'
  if (uploadKind.value === 'artwork') return 'image/*'
  if (screenshotOnly.value) return 'image/*'
  return 'image/*,video/*'
})
const allowedInCurrentMode = (file: File) => {
  if (audioOnly.value) return file.type.startsWith('audio/')
  if (uploadKind.value === 'artwork') return file.type.startsWith('image/')
  if (screenshotOnly.value) return file.type.startsWith('image/')
  return file.type.startsWith('image/') || file.type.startsWith('video/')
}
// Switching modes must not leave queued cuts that the new mode can no longer
// accept: drop them and report how many went, so the gate cannot be bypassed
// by reordering or by switching after queueing.
const pruneQueueForCurrentMode = () => {
  const removed = queue.value.filter(
    (item) => item.status === 'queued' && !allowedInCurrentMode(item.file),
  )
  if (!removed.length) return
  for (const item of removed) {
    URL.revokeObjectURL(item.previewUrl)
    delete tagDrafts.value[item.id]
    const refs = { ...episodeSeriesRefs.value }
    delete refs[item.id]
    episodeSeriesRefs.value = refs
    const snaps = { ...episodeTitleSnapshots.value }
    delete snaps[item.id]
    episodeTitleSnapshots.value = snaps
  }
  queue.value = queue.value.filter(
    (item) => !(item.status === 'queued' && !allowedInCurrentMode(item.file)),
  )
  if (activeId.value && !queue.value.some((q) => q.id === activeId.value)) {
    activeId.value = queue.value[0]?.id ?? ''
  }
  if (!queue.value.length) modalOpen.value = false
  selectionError.value = `${removed.length} queued ${removed.length === 1 ? 'cut' : 'cuts'} removed — not allowed in this upload mode.`
}
const setUploadKind = (kind: ImageKind) => {
  uploadKind.value = kind
  if (kind === 'artwork') {
    audioOnly.value = false
    screenshotOnly.value = false
  }
  for (const item of queue.value) {
    if (item.status === 'queued' && item.file.type.startsWith('image/')) item.metadata.kind = kind
  }
  if (kind === 'artwork') episodeTitleAutofill.reset()
  pruneQueueForCurrentMode()
}
// Episode clips (images + video), Episode audio and Screenshots all store the
// screenshot kind backend-side; the segment preselects the label/defaults and
// gates which file types may be queued in that mode.
const selectSegment = (segment: 'screenshots' | 'clips' | 'audio') => {
  if (segment === 'audio') {
    audioOnly.value = true
    screenshotOnly.value = false
  } else {
    audioOnly.value = false
    screenshotOnly.value = segment === 'screenshots'
  }
  setUploadKind('screenshot')
  pruneQueueForCurrentMode()
}
// Deep links from the Multimedia page preselect the matching segment
// (/upload?segment=audio); anything else defaults to Screenshots.
const route = useRoute()
if (route.query.segment === 'audio') selectSegment('audio')
else if (route.query.segment === 'screenshots') selectSegment('screenshots')
else if (route.query.segment === 'video' || route.query.segment === 'clips') selectSegment('clips')
const queryClient = useQueryClient()
const { data: animeData, isError: animeLoadFailed } = useAnimeQuery()
const animeList = computed(() => animeData.value ?? [])
const uploading = ref(false)
const successCount = ref(0)
const selectionError = ref('')
const animeLoadError = computed(() =>
  animeLoadFailed.value ? 'Could not load series — type a new name instead.' : '',
)
// Uncommitted text per queue item while its tags are being typed.
const tagDrafts = ref<Record<string, string>>({})
const modalOpen = ref(false)
const activeId = ref('')
const pendingCount = computed(() => queue.value.filter((item) => item.status === 'queued').length)
const activeItem = computed(() => queue.value.find((item) => item.id === activeId.value) ?? queue.value[0] ?? null)

const normalizeSeriesTitle = (value?: string | null) => (value ?? '').trim().toLowerCase()

// Cuts that resolve to the same episode share one title: edits mirror onto the
// other queued cuts of that episode, and conflicting values block uploading.
const episodeGroupKey = (item: UploadItem): string => {
  if (item.metadata.kind === 'artwork') return ''
  const series = normalizeSeriesTitle(item.metadata.seriesName)
  const season = Number(item.metadata.season)
  const number = Number(item.metadata.episodeNumber)
  if (!series || !Number.isInteger(season) || season < 1) return ''
  if (!Number.isInteger(number) || number < 1) return ''
  return `${series}|${season}|${number}`
}

const applyEpisodeTitle = (item: UploadItem, value: string) => {
  if (item.metadata.kind === 'artwork') return
  item.metadata.episodeTitle = value
  const key = episodeGroupKey(item)
  if (!key) return
  for (const other of queue.value) {
    if (other.id === item.id || other.status === 'uploading' || other.status === 'done') continue
    if (episodeGroupKey(other) === key && other.metadata.episodeTitle !== value) {
      other.metadata.episodeTitle = value
    }
  }
}

// Episode-title lookup ids are session sidecar state, never uploaded:
// the suggestion that supplied them may not be the typed series name.
const episodeSeriesRefs = ref<Record<string, { malId: number | null; anilistId: number | null }>>({})
const episodeTitleSnapshots = ref<Record<string, EpisodeTitleAutofillSnapshot>>({})
const activeIsArtwork = () => activeItem.value?.metadata.kind === 'artwork'
const episodeTitleAutofill = useEpisodeTitleAutofill({
  getValue: () => (activeIsArtwork() ? '' : activeItem.value?.metadata.episodeTitle ?? ''),
  setValue: (value) => {
    if (activeItem.value && !activeIsArtwork()) applyEpisodeTitle(activeItem.value, value)
  },
  getContext: () => ({
    malId: activeItem.value ? (episodeSeriesRefs.value[activeItem.value.id]?.malId ?? null) : null,
    anilistId: activeItem.value
      ? (episodeSeriesRefs.value[activeItem.value.id]?.anilistId ?? null)
      : null,
    seriesName: activeItem.value?.metadata.seriesName ?? '',
    season: activeItem.value?.metadata.season ?? 1,
    episodeNumber: activeIsArtwork() ? null : activeItem.value?.metadata.episodeNumber ?? null,
  }),
})
watch(activeId, (nextId, prevId) => {
  if (prevId && queue.value.some((q) => q.id === prevId)) {
    episodeTitleSnapshots.value = {
      ...episodeTitleSnapshots.value,
      [prevId]: episodeTitleAutofill.snapshot(),
    }
  }
  const next = queue.value.find((q) => q.id === nextId) ?? queue.value[0] ?? null
  episodeTitleAutofill.prime(next?.metadata.episodeTitle ?? '')
  const saved = next ? episodeTitleSnapshots.value[next.id] : undefined
  if (saved) episodeTitleAutofill.restore(saved)
})

const statusLabel = (status: UploadItem['status']) =>
  ({ queued: 'Queued', uploading: 'Uploading', done: 'Done', error: 'Error' })[status]

// The pool uploads several cuts at once, so the button label alone cannot tell
// a screen reader where the queue is; one persistent region reports it.
const uploadAnnouncement = computed(() => {
  const total = queue.value.length
  if (!total) return ''
  const done = queue.value.filter((item) => item.status === 'done').length
  const failed = queue.value.filter((item) => item.status === 'error').length
  const nouns = nounFor(queue.value[0]?.metadata.kind ?? uploadKind.value, total)
  if (uploading.value) {
    return `Uploading ${total} ${nouns} — ${done} of ${total} done${failed ? `, ${failed} failed` : ''}.`
  }
  if (failed) return `${failed} of ${total} ${nouns} could not be uploaded.`
  if (done) return `${done} ${nouns} added to the archive.`
  return ''
})

const titleFieldId = (id: string) => `queue-title-${id}`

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

const onEpisodeTitleInput = (item: UploadItem, event: Event) => {
  episodeTitleAutofill.onManualInput()
  applyEpisodeTitle(item, (event.target as HTMLInputElement).value)
}

const episodeTitleConflicts = computed(() => {
  const groups = new Map<string, Set<string>>()
  for (const item of queue.value) {
    const key = episodeGroupKey(item)
    const title = (item.metadata.episodeTitle ?? '').trim().toLowerCase()
    if (!key || !title) continue
    const titles = groups.get(key) ?? new Set<string>()
    titles.add(title)
    groups.set(key, titles)
  }
  return new Set(
    [...groups.entries()]
      .filter(([, titles]) => titles.size > 1)
      .map(([key]) => key),
  )
})

const hasEpisodeTitleConflicts = computed(() => episodeTitleConflicts.value.size > 0)

const itemHasEpisodeTitleConflict = (item: UploadItem): boolean => {
  const key = episodeGroupKey(item)
  return Boolean(
    key
      && (item.metadata.episodeTitle ?? '').trim()
      && episodeTitleConflicts.value.has(key),
  )
}

const archiveSeriesForSuggestion = (suggestion: AnimeSeriesSuggestion) => {
  const titles = new Set(
    [
      suggestion.title,
      suggestion.english,
      suggestion.romaji,
      suggestion.native,
      ...suggestion.synonyms,
    ]
      .map(normalizeSeriesTitle)
      .filter(Boolean),
  )
  return animeList.value.find((anime) => {
    if (titles.has(normalizeSeriesTitle(anime.title))) return true
    return Boolean(anime.altTitle && titles.has(normalizeSeriesTitle(anime.altTitle)))
  })
}

// Picking an existing series from the suggestions adopts its stored type;
// typing a brand-new name keeps whatever the dropdown currently says.
const syncTypeFromSeries = (item: UploadItem) => {
  const name = normalizeSeriesTitle(item.metadata.seriesName)
  if (!name) return
  const match = animeList.value.find(
    (a) =>
      normalizeSeriesTitle(a.title) === name ||
      Boolean(a.altTitle && normalizeSeriesTitle(a.altTitle) === name),
  )
  if (match?.mediaType) item.metadata.mediaType = match.mediaType
}

const onSeriesInput = (item: UploadItem, value: string) => {
  item.metadata.seriesName = value
  item.metadata.coverUrl = undefined
  episodeSeriesRefs.value = {
    ...episodeSeriesRefs.value,
    [item.id]: { malId: null, anilistId: null },
  }
  syncTypeFromSeries(item)
  episodeTitleAutofill.scheduleRefresh()
}

const onSeriesSelect = (item: UploadItem, suggestion: AnimeSeriesSuggestion) => {
  const existing = archiveSeriesForSuggestion(suggestion)
  item.metadata.seriesName = existing?.title ?? suggestion.title
  item.metadata.coverUrl = existing?.coverUrl || suggestion.coverUrl || undefined
  if (existing?.mediaType) item.metadata.mediaType = existing.mediaType
  else if (suggestion.mediaType) item.metadata.mediaType = suggestion.mediaType
  episodeSeriesRefs.value = {
    ...episodeSeriesRefs.value,
    [item.id]: { malId: suggestion.malId, anilistId: suggestion.id },
  }
  episodeTitleAutofill.scheduleRefresh()
}

const missingFields = (item: UploadItem): string[] => {
  const meta = item.metadata
  const missing: string[] = []
  if (!(meta.title ?? '').trim()) missing.push('Title')
  if (!(meta.seriesName ?? '').trim()) missing.push('Series Name')
  if (meta.kind !== 'artwork') {
    if (!Number.isInteger(Number(meta.season)) || Number(meta.season) < 1) missing.push('Season')
    if (!Number.isInteger(Number(meta.episodeNumber)) || Number(meta.episodeNumber) < 1) {
      missing.push('Episode')
    }
  }
  if (!tagList(item).length && !(tagDrafts.value[item.id] ?? '').trim()) missing.push('Tags')
  return missing
}

const invalidCount = computed(
  () => queue.value.filter((item) => item.status === 'queued' && missingFields(item).length).length,
)

const closeModal = () => {
  if (uploading.value) return
  modalOpen.value = false
}

const pick = () => fileInput.value?.click()
const pickCover = () => coverInput.value?.click()
const onCoverFile = (e: Event) => {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  input.value = ''
  const item = activeItem.value
  if (!item || !file) return
  const allowedCoverTypes = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif'])
  if (!allowedCoverTypes.has(file.type.toLowerCase()) || file.size > 5 * 1024 * 1024) {
    item.coverError = 'Cover must be a PNG, JPEG, WebP or GIF up to 5 MB.'
    return
  }
  item.coverError = undefined
  if (item.coverPreviewUrl) URL.revokeObjectURL(item.coverPreviewUrl)
  item.coverFile = file
  item.coverPreviewUrl = URL.createObjectURL(file)
}
const removeCover = (id: string) => {
  const item = queue.value.find((q) => q.id === id)
  if (!item) return
  if (item.coverPreviewUrl) URL.revokeObjectURL(item.coverPreviewUrl)
  item.coverFile = undefined
  item.coverPreviewUrl = undefined
  item.coverError = undefined
}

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
    const isImage = file.type.startsWith('image/')
    const isAudio = file.type.startsWith('audio/')
    const isVideo = file.type.startsWith('video/')
    const allowed =
      audioOnly.value
        ? isAudio
        : uploadKind.value === 'artwork'
          ? isImage
          : screenshotOnly.value
            ? isImage
            : isImage || isVideo
    if (!allowed) {
      rejected.push(`${file.name}: not allowed in this upload mode`)
    } else if (file.size > MAX_UPLOAD_BYTES) {
      rejected.push(`${file.name}: larger than ${MAX_UPLOAD_SIZE_MB} MB`)
    } else {
      accepted.push(file)
    }
  }

  if (rejected.length) {
    selectionError.value = `Skipped ${rejected.join('; ')}.`
  }

  const addedIds: string[] = []
  for (const f of accepted) {
    const id = `q${Date.now()}-${Math.random()}`
    const previewUrl = URL.createObjectURL(f)
    queue.value.push({
      id,
      file: f,
      previewUrl,
      progress: 0,
      status: 'queued',
      coverFile: undefined,
      coverPreviewUrl: undefined,
      metadata: {
        // Media is never artwork: only still images follow the kind toggle.
        kind: f.type.startsWith('image/') ? uploadKind.value : 'screenshot',
        title: '',
        seriesName: '',
        mediaType: 'series',
        season: 1,
        episodeNumber: 1,
        episodeTitle: '',
        characters: '',
        tags: [],
        timecode: '',
        notes: '',
      },
    })
    tagDrafts.value[id] = ''
    addedIds.push(id)
  }

  if (addedIds.length) {
    // Land on the first cut of the batch just added, so appending to a queue
    // opens the new image instead of yanking back to the oldest queued one.
    activeId.value = addedIds[0] ?? activeId.value
    modalOpen.value = true
  }
}

const remove = (id: string) => {
  const item = queue.value.find((q) => q.id === id)
  if (item?.status === 'uploading') return
  if (item) URL.revokeObjectURL(item.previewUrl)
  if (item?.coverPreviewUrl) URL.revokeObjectURL(item.coverPreviewUrl)
  queue.value = queue.value.filter((q) => q.id !== id)
  delete tagDrafts.value[id]
  const refs = { ...episodeSeriesRefs.value }
  delete refs[id]
  episodeSeriesRefs.value = refs
  const snaps = { ...episodeTitleSnapshots.value }
  delete snaps[id]
  episodeTitleSnapshots.value = snaps
  if (activeId.value === id) activeId.value = queue.value[0]?.id ?? ''
  if (!queue.value.length) {
    modalOpen.value = false
    return
  }
  // The Remove button unmounts with its cut; land focus on the cut that takes
  // its place instead of dropping the keyboard user on the document body.
  void nextTick(() => document.getElementById(titleFieldId(activeId.value))?.focus())
}

// --- Queue reordering ------------------------------------------------------
// The strip is the upload order: drag a thumbnail onto another to move it,
// move it with the left/right arrows when it has focus, and the x on each
// thumbnail drops that cut from the queue individually.
const draggingQueueId = ref('')
const dragOverQueueId = ref('')

// The press itself is not rendered from, so it stays out of reactivity; the
// window listeners below drive the classes instead.
type QueuePress = {
  id: string
  pointerId: number
  startX: number
  startY: number
  moved: boolean
}
let queuePress: QueuePress | null = null
// A completed drag still emits a click on the moved thumbnail; swallow that
// one click so reordering never changes the active editing cut.
let suppressQueueClick = false

const DRAG_THRESHOLD_PX = 6

const selectQueueItem = (item: UploadItem) => {
  if (suppressQueueClick) {
    suppressQueueClick = false
    return
  }
  activeId.value = item.id
}

const reorderQueue = (sourceId: string, targetId: string) => {
  const from = queue.value.findIndex((q) => q.id === sourceId)
  const to = queue.value.findIndex((q) => q.id === targetId)
  if (from < 0 || to < 0 || from === to) return
  const source = queue.value[from]
  const target = queue.value[to]
  // Keep an in-flight cut's position stable for both pointer and keyboard moves.
  if (source?.status === 'uploading' || target?.status === 'uploading') return
  const next = [...queue.value]
  const [moved] = next.splice(from, 1)
  if (!moved) return
  next.splice(to, 0, moved)
  queue.value = next
}

const moveQueueItem = (id: string, delta: number) => {
  const from = queue.value.findIndex((q) => q.id === id)
  const to = from + delta
  if (from < 0 || to < 0 || to >= queue.value.length) return
  const source = queue.value[from]
  const neighbour = queue.value[to]
  if (source?.status === 'uploading' || neighbour?.status === 'uploading') return
  const next = [...queue.value]
  next.splice(from, 1)
  if (source) next.splice(to, 0, source)
  queue.value = next
}

function endQueuePress() {
  window.removeEventListener('pointermove', onQueuePointerMove)
  window.removeEventListener('pointerup', endQueuePress)
  window.removeEventListener('pointercancel', endQueuePress)
  window.removeEventListener('blur', endQueuePress)
  if (queuePress?.moved) {
    suppressQueueClick = true
    // Fallback for gestures that end without a click (e.g. pointercancel).
    window.setTimeout(() => {
      suppressQueueClick = false
    }, 0)
  }
  queuePress = null
  draggingQueueId.value = ''
  dragOverQueueId.value = ''
}

function onQueuePointerMove(event: PointerEvent) {
  const press = queuePress
  if (!press || event.pointerId !== press.pointerId) return
  if (!press.moved) {
    const dx = event.clientX - press.startX
    const dy = event.clientY - press.startY
    if (dx * dx + dy * dy < DRAG_THRESHOLD_PX * DRAG_THRESHOLD_PX) return
    press.moved = true
    draggingQueueId.value = press.id
    dragOverQueueId.value = press.id
  }
  // Below the threshold the press is still a tap; past it the strip owns the
  // gesture, so the browser must not pan or select.
  event.preventDefault()
  const slot = document.elementFromPoint(event.clientX, event.clientY)?.closest('.up-slot')
  const targetId = slot instanceof HTMLElement ? slot.dataset.queueId : undefined
  if (!targetId || targetId === press.id) return
  reorderQueue(press.id, targetId)
  dragOverQueueId.value = targetId
}

const onQueuePointerDown = (item: UploadItem, event: PointerEvent) => {
  if (item.status === 'uploading') return
  if (event.button !== 0) return
  if (event.target instanceof Element && event.target.closest('.up-thumb__remove')) return
  queuePress = {
    id: item.id,
    pointerId: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    moved: false,
  }
  window.addEventListener('pointermove', onQueuePointerMove)
  window.addEventListener('pointerup', endQueuePress)
  window.addEventListener('pointercancel', endQueuePress)
  window.addEventListener('blur', endQueuePress)
}

// A press that outlives the strip (modal closed, cut removed) would otherwise
// leave window listeners and the dragging classes behind.
onUnmounted(endQueuePress)

const clearAll = () => {
  for (const item of queue.value) URL.revokeObjectURL(item.previewUrl)
  for (const item of queue.value) if (item.coverPreviewUrl) URL.revokeObjectURL(item.coverPreviewUrl)
  queue.value = []
  tagDrafts.value = {}
  episodeSeriesRefs.value = {}
  episodeTitleSnapshots.value = {}
  episodeTitleAutofill.reset()
  uploadKind.value = 'screenshot'
  audioOnly.value = false
  screenshotOnly.value = true
  selectionError.value = ''
  activeId.value = ''
  modalOpen.value = false
}

// Several uploads in flight at once: each request is an AVIF encode plus a
// storage write on the API, so a small pool keeps the queue moving without
// flooding the server.
const UPLOAD_CONCURRENCY = 3

const uploadOne = async (item: UploadItem) => {
  item.status = 'uploading'
  try {
    const audioTag = item.metadata.audioType?.trim().toLowerCase()
    if (audioTag && item.file.type.startsWith('audio/')) {
      const tags = Array.isArray(item.metadata.tags) ? item.metadata.tags : []
      if (!tags.includes(audioTag)) item.metadata.tags = [...tags, audioTag]
    }
    if (item.file.type.startsWith('video/') || item.file.type.startsWith('audio/')) {
      // Encode in the browser first (the server cannot transcode media);
      // the progress bar shows encode progress, then upload progress.
      item.transcoding = true
      try {
        const encoded = await transcodeMedia(item.file, (progress) => {
          item.progress = Math.round(progress * 100)
        })
        item.file = encoded.file
        item.poster = encoded.poster
        item.durationSeconds = encoded.durationSeconds
        item.width = encoded.width
        item.height = encoded.height
        item.progress = 0
      } finally {
        item.transcoding = false
      }
    }
    const uploaded = await api.upload(item)
    item.progress = 100
    if (item.coverFile) {
      try {
        await api.uploadCustomCover(uploaded.id, item.coverFile)
      } catch (error) {
        item.status = 'error'
        item.error = error instanceof Error ? error.message : 'Cover upload failed'
        item.coverError = item.error
        return
      }
    }
    item.status = 'done'
    successCount.value++
  } catch (error) {
    item.status = 'error'
    item.error = error instanceof Error ? error.message : 'Upload failed'
  }
}

const startUpload = async () => {
  if (uploading.value || hasEpisodeTitleConflicts.value) return
  const work = queue.value
    .filter((item) => item.status === 'queued')
    .map((item) => {
      commitTags(item)
      return item
    })
    .filter((item) => !missingFields(item).length)
  if (!work.length) return

  uploading.value = true
  successCount.value = 0
  successKind.value = work[0]?.metadata.kind ?? uploadKind.value

  // Bounded worker pool: each worker pulls the next queued cut until the list
  // drains, so uploads overlap instead of waiting one after another.
  let cursor = 0
  const worker = async () => {
    while (cursor < work.length) {
      const item = work[cursor]
      cursor += 1
      // The cut may have been dropped from the queue while earlier ones ran.
      if (!item || !queue.value.some((q) => q.id === item.id)) continue
      await uploadOne(item)
    }
  }
  await Promise.all(
    Array.from({ length: Math.min(UPLOAD_CONCURRENCY, work.length) }, () => worker()),
  )
  uploading.value = false
  // A newly typed series must show up in the dropdown and gallery queries.
  if (successCount.value) {
    await invalidateUploadData(queryClient)
  }
  const hasError = queue.value.some((item) => item.status === 'error')
  if (!hasError && successCount.value) {
    // Cuts can be queued from the strip while the upload runs, so the queued
    // check has to happen when the timer fires, not when it is scheduled.
    setTimeout(() => {
      if (uploading.value) return
      if (queue.value.some((item) => item.status === 'queued')) return
      modalOpen.value = false
    }, 900)
  }
  // clear done after a short delay
  setTimeout(() => {
    for (const item of queue.value.filter((q) => q.status === 'done')) URL.revokeObjectURL(item.previewUrl)
    queue.value = queue.value.filter((q) => q.status !== 'done')
    if (!queue.value.length) activeId.value = ''
  }, 1500)
}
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

.up-segment {
  display: inline-flex;
  flex-wrap: wrap;
  max-width: 100%;
  align-self: flex-start;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--elevated);
  box-sizing: border-box;
}
.up-segment__btn {
  padding: 6px 14px;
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
.up-segment__btn:hover {
  color: var(--text-2);
}
.up-segment__btn.is-active {
  background: var(--raised);
  color: var(--text);
  font-weight: 600;
}
@media (hover: none) {
  .up-segment__btn {
    min-height: 44px;
  }
}
.dropzone__hint {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
}
.up-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--surface);
  font-size: 13px;
  color: var(--text-2);
}

.up-kind {
  display: inline-flex;
  flex-wrap: wrap;
  max-width: 100%;
  align-self: flex-start;
  gap: 2px;
  padding: 2px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--surface);
  box-sizing: border-box;
}
.up-kind__btn {
  padding: 6px 12px;
  border: 0;
  border-radius: var(--r-pill);
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: 12px;
  font-weight: 600;
  line-height: 16px;
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.up-kind__btn:hover {
  color: var(--text);
}
.up-kind__btn.is-active {
  background: var(--accent-fill);
  color: var(--accent-ink);
}
.up-kind__btn:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

/* Modal body: preview left, entry form right. Keep natural height inside the
   scrollable modal body so a short viewport scrolls it instead of squashing
   the preview/form grid. */
.up-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(280px, 1fr);
  gap: 20px;
  flex-shrink: 0;
}
.up-preview-col {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}
.up-preview {
  display: grid;
  /* Definite tracks so a portrait cut's max-height resolves against the box
     instead of an auto row sized by the image itself. */
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  place-items: center;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius-plate);
  background: var(--elevated);
}
.up-preview img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}
.up-preview video {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}
.up-preview-audio {
  display: grid;
  place-items: center;
  width: 100%;
  height: 100%;
  color: var(--text-muted);
}
.up-remove {
  align-self: flex-start;
}
.up-cover {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.up-cover__img {
  width: 56px;
  height: 56px;
  flex: 0 0 auto;
  object-fit: cover;
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  background: var(--elevated);
}
.up-cover__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}
.up-foot {
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 100%;
  min-width: 0;
}
.up-foot__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}
.up-strip-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
}
.up-strip {
  display: flex;
  flex: 1 1 auto;
  min-width: 0;
  gap: 12px;
  overflow-x: auto;
  /* The per-thumb x hangs outside the thumb box, so the scroll container needs
     its own room or it clips the button and the first drop-target ring. */
  padding: 8px 8px 4px 2px;
}
/* Same 56px box as a queue thumbnail, and outside the scrolling strip so it
   stays reachable however many cuts are queued. */
.up-add {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 56px;
  height: 56px;
  /* Lines up with the thumbnails under the strip's top padding. */
  margin-top: 8px;
  padding: 0;
  border: 1px dashed var(--line-strong);
  border-radius: var(--r-2);
  background: transparent;
  color: var(--text-2);
  cursor: pointer;
  transition:
    border-color var(--dur-1) var(--ease),
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.up-add:hover,
.up-add:focus-visible {
  border-color: var(--text-muted);
  background: var(--elevated);
  color: var(--text);
}
.up-slot {
  position: relative;
  width: 56px;
  height: 56px;
  flex: 0 0 auto;
  border-radius: var(--r-2);
  cursor: grab;
  /* Pointer reordering needs the vertical pan too, otherwise a touch drag
     scrolls the page instead of picking the thumbnail up. */
  touch-action: none;
  transition: opacity var(--dur-1) var(--ease);
}
.up-slot.is-dragging {
  opacity: 0.45;
  cursor: grabbing;
}
.up-slot.is-drop-target::after {
  content: '';
  position: absolute;
  inset: -3px;
  border: 1px dashed var(--accent);
  border-radius: calc(var(--r-2) + 2px);
  pointer-events: none;
}
.up-thumb {
  position: relative;
  width: 100%;
  height: 100%;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  background: var(--elevated);
  overflow: hidden;
  cursor: grab;
}
.up-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  pointer-events: none;
}
.up-thumb video {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  pointer-events: none;
}
.up-thumb__audio {
  display: grid;
  place-items: center;
  width: 100%;
  height: 100%;
  color: var(--text-muted);
}
.up-slot.is-active .up-thumb {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}
.up-thumb.is-error {
  border-color: var(--danger);
}
.up-thumb__check {
  position: absolute;
  bottom: 2px;
  right: 2px;
  display: grid;
  place-items: center;
  width: 18px;
  height: 18px;
  border-radius: var(--r-pill);
  background: var(--positive);
  color: #06110a;
}
.up-thumb__remove {
  position: absolute;
  top: -6px;
  right: -6px;
  z-index: 2;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 1px solid var(--line-strong);
  border-radius: var(--r-pill);
  background: var(--surface);
  color: var(--text-2);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease);
}
.up-thumb__remove:hover:not(:disabled),
.up-thumb__remove:focus-visible {
  background: var(--danger);
  border-color: var(--danger);
  color: var(--danger-ink);
}
.up-thumb__remove:disabled {
  opacity: 0.4;
  cursor: not-allowed;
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
  font-size: 12px;
  line-height: 17px;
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
  gap: 10px;
  min-width: 0;
}
/* minmax(0, …) + min-width 0: a number input's intrinsic width is wider than a
   half-width column on a 320px screen and would otherwise push the row out. */
.queue__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 6px;
}
.queue__field {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.queue__label {
  font-size: 11px;
  font-weight: 500;
  line-height: 14px;
  color: var(--text-muted);
}
.queue__optional {
  color: var(--text-muted);
  font-weight: 400;
}
.queue__hint {
  font-size: 11px;
  line-height: 15px;
  color: var(--text-muted);
}
.req {
  color: var(--danger);
}
.queue__field .field {
  width: 100%;
  min-width: 0;
  height: 36px;
  font-size: 12px;
}
.queue__field textarea.field {
  height: auto;
  padding: 8px 10px;
  resize: vertical;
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
@media (max-width: 767px) {
  .up-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .up-preview {
    aspect-ratio: 16 / 10;
  }
}
@media (max-width: 360px) {
  .up-segment__btn,
  .up-kind__btn {
    padding: 5px 10px;
    font-size: 12px;
  }
  .up-summary {
    flex-wrap: wrap;
  }
}
/* Touch: the queue is edited on a phone, so every control in the modal and on
   the page clears 44px; the in-capsule tag remove keeps a 24px minimum so the
   capsules stay compact. Scoped to this page's own elements — the modal is
   teleported, so these rules cannot hang off the .upload root. */
@media (hover: none) {
  .btn {
    min-height: 44px;
  }
  .queue__field .field {
    height: 44px;
  }
  .tags-input {
    min-height: 44px;
  }
  .tags-input__field {
    height: 34px;
  }
  .tag-capsule__x {
    width: 24px;
    height: 24px;
  }
  .up-strip {
    /* The larger remove target hangs 8px past the thumb. */
    padding: 10px 10px 4px 2px;
  }
  .up-add {
    margin-top: 10px;
  }
  .up-kind__btn {
    min-height: 44px;
  }
  .up-thumb__remove {
    top: -8px;
    right: -8px;
    width: 30px;
    height: 30px;
  }
}
</style>
