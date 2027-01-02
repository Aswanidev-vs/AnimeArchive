<template>
  <div
    v-if="current"
    ref="root"
    class="viewer"
    :class="{ 'viewer--expanded': expanded }"
    role="dialog"
    aria-modal="true"
    aria-label="Image viewer"
    tabindex="0"
    @keydown="onKey"
  >
    <div v-if="ambientOn" class="viewer__ambient" aria-hidden="true">
      <div
        v-for="(palette, slot) in ambientLayers"
        :key="slot"
        class="ambient-layer"
        :class="{ 'is-on': ambientActive === slot && palette !== null }"
        :style="palette ? ambientCssVars(palette) : undefined"
      />
    </div>
    <div class="viewer__main">
      <div class="viewer__scrim" :class="{ 'is-on': ambientShown }" aria-hidden="true" />
      <header v-if="!expanded" class="viewer__bar">
        <span class="viewer__code">{{ mediaNo(current) }}</span>
        <span class="viewer__series">{{ seriesName(current.animeId) }}</span>
        <span class="viewer__counter">
          {{ String(index + 1).padStart(2, '0') }} / {{ String(visibleItems.length).padStart(2, '0') }}
        </span>
        <button class="viewer__close" type="button" aria-label="Close viewer" :disabled="deleting" @click="emit('close')">
          <X :size="18" />
        </button>
      </header>

      <div class="viewer__stage" :class="{ 'viewer__stage--media': isMediaCurrent }">
        <button
          class="viewer__nav viewer__nav--prev"
          type="button"
          aria-label="Previous cut"
          :disabled="confirmingDelete || deleting || index <= 0"
          @click="prev"
        >
          <ChevronLeft :size="20" />
        </button>
        <MediaViewer
          v-if="isMediaCurrent"
          :key="`media-${current.id}`"
          :item="current"
          :expanded="expanded"
        />
        <img
          v-else-if="(current.originalUrl || current.thumbUrl) && !imageFailed"
          :key="`${usingThumbFallback ? 'thumb' : 'orig'}-${imageCorsFallback ? 'cors-fallback' : 'cors'}`"
          ref="imageEl"
          :src="displaySrc"
          :alt="current.title || 'Anime screenshot'"
          class="viewer__img"
          :crossorigin="imageCorsFallback ? undefined : 'anonymous'"
          :style="{ transform: `scale(${zoom})` }"
          @load="onImageLoad"
          @error="onImageError"
        />
        <div v-else class="viewer__empty">
          <Images :size="40" aria-hidden="true" />
          <p v-if="imageFailed" class="viewer__empty-text" role="status">
            This image could not be loaded.
          </p>
        </div>
        <button
          class="viewer__nav viewer__nav--next"
          type="button"
          aria-label="Next cut"
          :disabled="confirmingDelete || deleting || (index >= visibleItems.length - 1 && !hasMore)"
          @click="next"
        >
          <ChevronRight :size="20" />
        </button>
        <button
          v-if="expanded"
          ref="expandedExit"
          class="viewer__exit"
          type="button"
          aria-label="Exit expanded view"
          title="Exit expanded view (Esc)"
          @click="toggleFullscreen"
        >
          <Minimize :size="18" />
        </button>
      </div>

      <footer v-if="!expanded" class="viewer__toolbar">
        <template v-if="!isMediaCurrent">
          <div class="tools">
            <button class="tool" type="button" aria-label="Zoom out" @click="zoomOut">
              <Minus :size="16" />
            </button>
            <span class="tool tool--value">{{ Math.round(zoom * 100) }}%</span>
            <button class="tool" type="button" aria-label="Zoom in" @click="zoomIn">
              <Plus :size="16" />
            </button>
          </div>
          <span class="tools__sep" aria-hidden="true" />
        </template>
        <div class="tools">
          <button
            v-if="isSignedIn"
            class="tool"
            type="button"
            :aria-pressed="current.favourite"
            aria-label="Favourite"
            @click="toggleFav"
          >
            <Heart :size="16" :fill="current.favourite ? 'currentColor' : 'none'" />
          </button>
          <button
            class="tool"
            type="button"
            :aria-pressed="ambientOn"
            aria-label="Ambient glow"
            title="Ambient glow"
            @click="toggleAmbient"
          >
            <Sparkles :size="16" />
          </button>
          <button
            ref="fullscreenTrigger"
            class="tool"
            type="button"
            aria-label="Expand image"
            title="Expand image"
            @click="toggleFullscreen"
          >
            <Maximize :size="16" />
          </button>
        </div>
        <span class="viewer__hint">{{ viewerHint }}</span>
      </footer>
    </div>

    <aside v-if="!expanded" class="panel" aria-label="Moment details">
      <header class="panel__head">
        <span class="panel__code">{{ mediaNo(current) }}</span>
        <span class="panel__ep">{{ frameEpisodeLabel(current) }}</span>
      </header>

      <div class="panel__title-row">
        <h2 class="panel__title">{{ current.title || 'Untitled' }}</h2>
        <button
          v-if="isSignedIn"
          class="panel__edit"
          type="button"
          aria-label="Edit metadata"
          title="Edit metadata"
          :disabled="deleting || confirmingDelete"
          @click="openEdit"
        >
          <Pencil :size="14" />
          Edit
        </button>
      </div>
      <p class="panel__series">
        {{ seriesName(current.animeId) }}
        <template v-if="seriesAlt(current.animeId)"> · {{ seriesAlt(current.animeId) }}</template>
      </p>

      <div v-if="current.characters.length" class="panel__block">
        <p class="panel__label">Characters</p>
        <div class="panel__chips">
          <span v-for="ch in current.characters" :key="ch" class="chip">{{ ch }}</span>
        </div>
      </div>

      <div v-if="current.tags.length" class="panel__block">
        <p class="panel__label">Tags</p>
        <div class="panel__tags">
          <span v-for="t in current.tags" :key="t" class="tag">{{ t }}</span>
        </div>
      </div>

      <blockquote v-if="current.notes" class="panel__notes">
        {{ formatDescription(current.notes) }}
      </blockquote>

      <dl class="panel__meta">
        <div class="meta-row">
          <dt>Added</dt>
          <dd>{{ shortDate(current.uploadedAt) }}</dd>
        </div>
        <div class="meta-row">
          <dt>By</dt>
          <dd>{{ current.uploadedBy === 'u1' ? 'Haruki' : 'Miyu' }}</dd>
        </div>
        <div v-if="dims" class="meta-row">
          <dt>Size</dt>
          <dd>{{ dims }}</dd>
        </div>
        <div v-if="current.sceneTitle" class="meta-row">
          <dt>Scene</dt>
          <dd>{{ current.sceneTitle }}</dd>
        </div>
        <div v-if="current.timecode" class="meta-row">
          <dt>Timestamp</dt>
          <dd>{{ current.timecode }}</dd>
        </div>
      </dl>

      <div v-if="isSignedIn" class="panel__collection">
        <p class="panel__label">Collection</p>
        <button class="combo-trigger" type="button" :aria-expanded="comboOpen" @click="comboOpen = !comboOpen">
          <span>{{ chosenCollection ? collectionName(chosenCollection) : 'Choose a collection' }}</span>
          <ChevronDown :size="14" />
        </button>
        <div v-if="comboOpen" class="combo">
          <input v-model="comboQuery" class="combo__search field" placeholder="Filter collections" aria-label="Filter collections" />
          <button
            v-for="c in filteredCollections"
            :key="c.id"
            class="combo__item"
            :class="{ 'is-active': chosenCollection === c.id }"
            type="button"
            @click="pickCollection(c.id)"
          >
            <Check v-if="chosenCollection === c.id" :size="14" />
            <span v-else class="combo__dot" />
            {{ c.name }}
          </button>
        </div>
        <button class="btn btn--primary" type="button" :disabled="!chosenCollection" @click="addToCollection">
          Add to collection
        </button>
      </div>

      <div v-if="isSignedIn && isAudioCurrent" class="panel__collection">
        <p class="panel__label">Custom cover</p>
        <p class="danger__note">Shown as this cut's card artwork wherever it appears. Removing it falls back to the AniList cover.</p>
        <div class="danger__actions">
          <button type="button" class="btn btn--ghost" :disabled="coverBusy" @click="pickCustomCover">
            {{ coverBusy ? 'Uploading…' : current.customCoverUrl ? 'Change cover' : 'Upload cover' }}
          </button>
          <button
            v-if="current.customCoverUrl"
            type="button"
            class="btn btn--ghost btn--danger"
            :disabled="coverBusy"
            @click="removeCustomCover"
          >
            {{ coverBusy ? 'Removing…' : 'Remove cover' }}
          </button>
        </div>
        <input
          ref="coverInput"
          type="file"
          accept="image/png,image/jpeg,image/webp,image/gif"
          class="sr-only"
          aria-label="Choose a custom cover image"
          @change="onCustomCoverFile"
        />
        <p class="danger__note">PNG, JPEG, WebP or GIF, up to 5 MB.</p>
        <p v-if="coverError" class="danger__error" role="alert">{{ coverError }}</p>
      </div>

      <div v-if="isSignedIn" class="panel__danger">
        <button
          v-if="!confirmingDelete"
          ref="deleteTrigger"
          class="btn btn--ghost btn--danger"
          type="button"
          :disabled="deleting"
          @click="confirmingDelete = true"
        >
          <Trash2 :size="15" />
          Delete cut
        </button>
        <template v-else>
          <p class="panel__label">Delete this cut?</p>
          <p class="danger__note">{{ deleteNote }}</p>
          <div class="danger__actions">
            <button
              ref="cancelDelete"
              class="btn btn--ghost"
              type="button"
              :disabled="deleting"
              @click="confirmingDelete = false"
            >
              Cancel
            </button>
            <button class="btn btn--danger" type="button" :disabled="deleting" @click="deleteCurrent">
              {{ deleting ? 'Deleting…' : 'Delete' }}
            </button>
          </div>
        </template>
        <p v-if="deleteError" class="danger__error" role="alert">{{ deleteError }}</p>
      </div>
    </aside>

    <AppModal :open="editing" kicker="Edit cut" title="Edit metadata" @close="closeEdit">
      <div class="edit-form">
        <label class="edit-field">
          <span class="edit-label">Title</span>
          <input v-model="editForm.title" class="field" maxlength="255" placeholder="Name this cut" />
        </label>
        <SeriesAutocomplete
          :key="`edit-series-${editTargetId}`"
          :item-id="`edit-${editTargetId}`"
          :model-value="editForm.seriesName"
          @update:model-value="onEditSeriesInput"
          @select="onEditSeriesSelect"
        />
        <div class="edit-row" :class="editForm.kind === 'artwork' ? 'edit-row--one' : 'edit-row--three'">
          <label class="edit-field">
            <span class="edit-label">Type</span>
            <select v-model="editForm.mediaType" class="field">
              <option v-for="option in MEDIA_TYPE_OPTIONS" :key="option.value" :value="option.value">
                {{ option.label }}
              </option>
            </select>
          </label>
          <template v-if="editForm.kind !== 'artwork'">
            <label class="edit-field">
              <span class="edit-label">Season</span>
              <input v-model.number="editForm.season" class="field" type="number" min="1" @change="episodeTitleAutofill.scheduleRefresh()" />
            </label>
            <label class="edit-field">
              <span class="edit-label">Episode</span>
              <input v-model.number="editForm.episodeNumber" class="field" type="number" min="1" @change="episodeTitleAutofill.scheduleRefresh()" />
            </label>
          </template>
        </div>
        <template v-if="editForm.kind !== 'artwork'">
          <label class="edit-field">
            <span class="edit-label">Episode title <span class="edit-optional">(optional)</span></span>
            <input
              v-model.trim="editForm.episodeTitle"
              class="field"
              maxlength="255"
              placeholder="Optional — auto-filled when found"
              @input="episodeTitleAutofill.onManualInput"
              @change="episodeTitleAutofill.scheduleRefresh()"
            />
            <span v-if="episodeTitleAutofill.hint.value" class="edit-hint">
              {{ episodeTitleAutofill.hint.value }}
            </span>
          </label>
        </template>
        <p v-else class="edit-hint">Artwork — filed under the series without an episode reel.</p>
        <div class="edit-field">
          <span class="edit-label">Tags</span>
          <div class="tags-input" @click="focusEditTagInput">
            <span v-for="tag in editForm.tags" :key="tag" class="tag-capsule">
              {{ tag }}
              <button
                type="button"
                class="tag-capsule__x"
                :aria-label="`Remove tag ${tag}`"
                @click.stop="removeEditTag(tag)"
              >×</button>
            </span>
            <input
              :id="`edit-tag-input-${editTargetId}`"
              v-model="editTagDraft"
              class="tags-input__field"
              placeholder="rain, night"
              aria-label="Add a tag"
              @keydown="onEditTagKeydown"
              @blur="commitEditTag"
            />
          </div>
          <span class="edit-hint">Press Enter or comma after each tag — each becomes a capsule.</span>
        </div>
        <div class="edit-row" :class="{ 'edit-row--two': editForm.kind === 'artwork' }">
          <label v-if="editForm.kind !== 'artwork'" class="edit-field">
            <span class="edit-label">Timestamp</span>
            <input v-model="editForm.timecode" class="field" maxlength="16" placeholder="12:34 (optional)" />
          </label>
          <label class="edit-field">
            <span class="edit-label">Scene title</span>
            <input v-model="editForm.sceneTitle" class="field" maxlength="255" placeholder="Optional" />
          </label>
        </div>
        <label class="edit-field">
          <span class="edit-label">Characters</span>
          <input v-model="editForm.characters" class="field" placeholder="Ren, Yuki" />
          <span class="edit-hint">Separate characters with commas.</span>
        </label>
        <label class="edit-field">
          <span class="edit-label">Notes <span class="edit-optional">(optional)</span></span>
          <textarea v-model="editForm.notes" class="field" rows="3" placeholder="Anything else about this frame" @blur="editForm.notes = formatDescription(editForm.notes)" />
        </label>
        <p v-if="editError" class="edit-error" role="alert">{{ editError }}</p>
      </div>
      <template #actions>
        <button type="button" class="btn btn--ghost" :disabled="saving" @click="closeEdit">Cancel</button>
        <button type="button" class="btn btn--primary" :disabled="saving" @click="saveEdit">
          {{ saving ? 'Saving…' : 'Save changes' }}
        </button>
      </template>
    </AppModal>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import {
  X,
  ChevronLeft,
  ChevronRight,
  Minus,
  Plus,
  Heart,
  Maximize,
  Minimize,
  ChevronDown,
  Check,
  Images,
  Trash2,
  Pencil,
  Sparkles,
} from '@lucide/vue'
import AppModal from '~/components/ui/AppModal.vue'
import SeriesAutocomplete from '~/components/upload/SeriesAutocomplete.vue'
import type { ImageKind, MediaType, Screenshot, Collection } from '~/services/api/types'
import type { AnimeSeriesSuggestion } from '~/services/anilist'
import { api } from '~/services/api/client'
import {
  invalidateCollectionData,
  invalidateScreenshotData,
  queryKeys,
  useCollectionsQuery,
} from '~/services/api/queries'
import { errorMessage } from '~/services/api/http'
import { mediaNo, dimensions, frameEpisodeLabel, shortDate } from '~/utils/catalog'
import { formatDescription } from '~/utils/description'
import {
  ambientCssVars,
  cacheAmbient,
  extractAmbientPalette,
  getCachedAmbient,
  isAmbientCorsBlocked,
  markAmbientCorsBlocked,
  type AmbientPalette,
} from '~/utils/ambient'
import { useEpisodeTitleAutofill } from '~/composables/useEpisodeTitleAutofill'
import { useAnimeIndex } from '~/composables/useAnimeIndex'
import { useAuth } from '~/composables/useAuth'

const props = defineProps<{ items: Screenshot[]; startId: string; hasMore?: boolean }>()
const emit = defineEmits<{ close: []; deleted: [id: string]; 'near-end': [] }>()

// Anonymous visitors get a read-only booth: zoom, navigate and expand stay,
// every mutation (favourite, edit, collection, delete) is hidden and guarded.
const { isSignedIn } = useAuth()

const index = ref(props.items.findIndex((s) => s.id === props.startId))
if (index.value < 0) index.value = 0

const zoom = ref(1)
const imageFailed = ref(false)
const imageEl = ref<HTMLImageElement | null>(null)
const imageCorsFallback = ref(false)
const usingThumbFallback = ref(false)
const displaySrc = computed(() => {
  if (!current.value) return ''
  return usingThumbFallback.value
    ? current.value.thumbUrl || current.value.originalUrl
    : current.value.originalUrl || current.value.thumbUrl
})
const root = ref<HTMLElement | null>(null)

const AMBIENT_STORAGE_KEY = 'aa-ambient'
const readAmbientPreference = () => {
  if (!import.meta.client) return true
  try {
    return localStorage.getItem(AMBIENT_STORAGE_KEY) !== '0'
  } catch {
    return true
  }
}
const ambientOn = ref(readAmbientPreference())
const ambientLayers = ref<[AmbientPalette | null, AmbientPalette | null]>([null, null])
const ambientActive = ref(0)
let ambientSlot = 0
let ambientAppliedKey = ''

const ambientShown = computed(() => {
  const active = ambientActive.value
  return ambientOn.value && active >= 0 && ambientLayers.value[active] !== null
})

const ambientKeyFor = (item: Screenshot | null | undefined) => item?.id ?? ''

const applyAmbient = (item: Screenshot, palette: AmbientPalette) => {
  const key = ambientKeyFor(item)
  if (key === ambientAppliedKey && ambientLayers.value[ambientActive.value]) return
  ambientAppliedKey = key
  if (!ambientLayers.value[0] && !ambientLayers.value[1]) {
    ambientLayers.value = [palette, null]
    ambientActive.value = 0
    ambientSlot = 0
    return
  }
  ambientSlot = ambientSlot === 0 ? 1 : 0
  const next: [AmbientPalette | null, AmbientPalette | null] = [
    ambientLayers.value[0],
    ambientLayers.value[1],
  ]
  next[ambientSlot] = palette
  ambientLayers.value = next
  ambientActive.value = ambientSlot
}

const clearAmbient = () => {
  ambientAppliedKey = ''
  // Deactivate the active layer rather than wiping palette styles: opacity
  // fades out with the old colours intact instead of snapping to the default.
  ambientActive.value = -1
}

const requestAmbient = () => {
  const item = current.value
  if (!item || !ambientOn.value) return
  const key = ambientKeyFor(item)
  if (key === ambientAppliedKey) return
  const cached = getCachedAmbient(key)
  if (cached !== undefined) {
    if (cached) applyAmbient(item, cached)
    else clearAmbient()
    return
  }
  if (imageCorsFallback.value) {
    markAmbientCorsBlocked(key)
    cacheAmbient(key, null)
    clearAmbient()
    return
  }
  const image = imageEl.value
  if (!image || !image.complete || !image.naturalWidth) return
  const palette = extractAmbientPalette(image)
  if (ambientKeyFor(current.value) !== key) return
  cacheAmbient(key, palette)
  if (palette) applyAmbient(item, palette)
  else clearAmbient()
}

const onImageLoad = () => {
  imageFailed.value = false
  if (imageCorsFallback.value) {
    // The non-CORS retry succeeded; remember it so revisiting this cut skips
    // the failing CORS request and does not extract from a tainted canvas.
    const key = ambientKeyFor(current.value)
    markAmbientCorsBlocked(key)
    cacheAmbient(key, null)
  }
  if (ambientOn.value) requestAmbient()
}

// CORS is requested so the ambient palette can read pixels from the canvas.
// If a host does not allow it, retry once without CORS so the image itself
// still renders (ambient simply stays off for that image).
const onImageError = () => {
  if (!imageCorsFallback.value) {
    imageCorsFallback.value = true
    return
  }
  // Original unavailable (e.g. its Drive row is not servable): fall back to
  // the local thumbnail so the cut still renders instead of an empty state.
  const thumb = current.value?.thumbUrl
  if (
    !usingThumbFallback.value
    && thumb
    && thumb !== current.value?.originalUrl
  ) {
    usingThumbFallback.value = true
    return
  }
  imageFailed.value = true
  clearAmbient()
}

const toggleAmbient = () => {
  ambientOn.value = !ambientOn.value
  try {
    localStorage.setItem(AMBIENT_STORAGE_KEY, ambientOn.value ? '1' : '0')
  } catch {
    /* storage unavailable: keep the in-memory toggle */
  }
  if (!ambientOn.value) return
  const item = current.value
  if (!item?.originalUrl) {
    clearAmbient()
    return
  }
  const cached = getCachedAmbient(ambientKeyFor(item))
  if (cached) applyAmbient(item, cached)
  else if (cached === null) clearAmbient()
  else {
    clearAmbient()
    requestAmbient()
  }
}

const queryClient = useQueryClient()
const { seriesName, seriesAlt, find, anime: animeIndex } = useAnimeIndex()

const MEDIA_TYPE_OPTIONS: { value: MediaType; label: string }[] = [
  { value: 'series', label: 'Series' },
  { value: 'movie', label: 'Movie' },
  { value: 'ova', label: 'OVA' },
  { value: 'ona', label: 'ONA' },
]

// Ids deleted in this session: filtered out immediately so the booth never
// shows a cut the owner just removed, even before the parent list catches up.
const removed = ref<Set<string>>(new Set())
const visibleItems = computed(() => props.items.filter((s) => !removed.value.has(s.id)))
const current = computed(() => visibleItems.value[index.value] as Screenshot)
const isMediaCurrent = computed(() =>
  Boolean(
    current.value?.mimeType?.startsWith('video/') ||
      current.value?.mimeType?.startsWith('audio/'),
  ),
)
const viewerHint = computed(() => {
  if (isMediaCurrent.value) {
    return isSignedIn.value
      ? '← → move · F favourite · Esc close'
      : '← → move · Esc close'
  }
  return isSignedIn.value
    ? '← → move · F favourite · + − zoom · Esc close'
    : '← → move · + − zoom · Esc close'
})
const dims = computed(() => dimensions(current.value.width, current.value.height))

watch(visibleItems, (list) => {
  if (!list.length) {
    emit('close')
    return
  }
  if (index.value > list.length - 1) index.value = list.length - 1
})

const confirmingDelete = ref(false)
const deleting = ref(false)
const deleteError = ref('')
const deleteTrigger = ref<HTMLButtonElement | null>(null)
const cancelDelete = ref<HTMLButtonElement | null>(null)

// A cut without a Drive location lives on the archive disk, so only mention
// Google when there actually is a Drive file to remove.
const storedInDrive = computed(() => current.value.storage === 'drive')
const deleteNote = computed(() =>
  storedInDrive.value
    ? "It is removed from the archive for good — including the file in the uploader's Drive."
    : 'It is removed from the archive for good — including its stored file.',
)

// Opening the confirmation removes the trigger button from the DOM, and
// dismissing it brings the trigger back: move focus with it so keyboard users
// are never dropped on the document body.
watch(confirmingDelete, async (open) => {
  await nextTick()
  if (open) cancelDelete.value?.focus()
  else {
    deleteError.value = ''
    deleteTrigger.value?.focus()
  }
})

const deleteCurrent = async () => {
  if (!isSignedIn.value) return
  deleteError.value = ''
  deleting.value = true
  const id = current.value.id
  try {
    await api.deleteScreenshot(id)
    removed.value = new Set([...removed.value, id])
    confirmingDelete.value = false
    emit('deleted', id)
    void invalidateScreenshotData(queryClient)
  } catch (error) {
    deleteError.value = errorMessage(error, 'Could not delete this cut.')
  } finally {
    deleting.value = false
  }
}

const editing = ref(false)
const saving = ref(false)
const editError = ref('')
const editTargetId = ref('')
const editTagDraft = ref('')
const editForm = reactive({
  kind: 'screenshot' as ImageKind,
  title: '',
  seriesName: '',
  mediaType: 'series' as MediaType,
  season: 1,
  episodeNumber: 1,
  coverUrl: undefined as string | undefined,
  episodeTitle: '',
  sceneTitle: '',
  timecode: '',
  tags: [] as string[],
  characters: '',
  notes: '',
})

const editSeriesRef = ref<{ malId: number | null; anilistId: number | null }>({
  malId: null,
  anilistId: null,
})
const episodeTitleAutofill = useEpisodeTitleAutofill({
  getValue: () => editForm.episodeTitle,
  setValue: (value) => {
    editForm.episodeTitle = value
  },
  getContext: () => ({
    malId: editSeriesRef.value.malId,
    anilistId: editSeriesRef.value.anilistId,
    seriesName: editForm.seriesName,
    season: editForm.season,
    episodeNumber: editForm.episodeNumber,
  }),
})

const commitEditTag = () => {
  const draft = editTagDraft.value.trim()
  if (!draft) return
  const tags = [...editForm.tags]
  for (const raw of draft.split(',')) {
    const name = raw.trim()
    if (!name) continue
    if (tags.some((existing) => existing.toLowerCase() === name.toLowerCase())) continue
    tags.push(name)
  }
  editForm.tags = tags
  editTagDraft.value = ''
}

const onEditTagKeydown = (event: KeyboardEvent) => {
  if (event.key === ',' || event.key === 'Enter') {
    event.preventDefault()
    commitEditTag()
    return
  }
  if (event.key === 'Backspace' && !editTagDraft.value) {
    if (editForm.tags.length) editForm.tags = editForm.tags.slice(0, -1)
  }
}

const removeEditTag = (name: string) => {
  editForm.tags = editForm.tags.filter((tag) => tag !== name)
}

const focusEditTagInput = () => {
  const el = document.getElementById(`edit-tag-input-${editTargetId.value}`) as HTMLInputElement | null
  el?.focus()
}

const normalizeSeriesTitle = (value?: string | null) => (value ?? '').trim().toLowerCase()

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
  return animeIndex.value.find((item) => {
    if (titles.has(normalizeSeriesTitle(item.title))) return true
    return Boolean(item.altTitle && titles.has(normalizeSeriesTitle(item.altTitle)))
  })
}

const onEditSeriesInput = (value: string) => {
  editForm.seriesName = value
  editForm.coverUrl = undefined
  editSeriesRef.value = { malId: null, anilistId: null }
  episodeTitleAutofill.scheduleRefresh()
  const match = animeIndex.value.find(
    (item) =>
      normalizeSeriesTitle(item.title) === normalizeSeriesTitle(value) ||
      Boolean(item.altTitle && normalizeSeriesTitle(item.altTitle) === normalizeSeriesTitle(value)),
  )
  if (match?.mediaType) editForm.mediaType = match.mediaType
}

const onEditSeriesSelect = (suggestion: AnimeSeriesSuggestion) => {
  const existing = archiveSeriesForSuggestion(suggestion)
  editForm.seriesName = existing?.title ?? suggestion.title
  editForm.coverUrl = existing?.coverUrl || suggestion.coverUrl || undefined
  if (existing?.mediaType) editForm.mediaType = existing.mediaType
  else if (suggestion.mediaType) editForm.mediaType = suggestion.mediaType
  editSeriesRef.value = { malId: suggestion.malId, anilistId: suggestion.id }
  episodeTitleAutofill.scheduleRefresh()
}

const splitMetadataList = (value: string): string[] => {
  const seen = new Set<string>()
  const items: string[] = []
  for (const raw of value.split(',')) {
    const item = raw.trim()
    if (!item) continue
    const key = item.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    items.push(item)
  }
  return items
}

const openEdit = () => {
  if (!isSignedIn.value || deleting.value) return
  editError.value = ''
  confirmingDelete.value = false
  editTargetId.value = current.value.id
  const series = find(current.value.animeId)
  editForm.kind = current.value.kind
  editForm.title = current.value.title ?? ''
  editForm.seriesName = series?.title ?? ''
  editForm.mediaType = series?.mediaType ?? 'series'
  editForm.season = current.value.season ?? 1
  editForm.episodeNumber = current.value.episodeNumber ?? 1
  editForm.coverUrl = undefined
  editForm.episodeTitle = current.value.episodeTitle ?? ''
  editSeriesRef.value = { malId: null, anilistId: null }
  episodeTitleAutofill.prime(editForm.episodeTitle)
  editForm.sceneTitle = current.value.sceneTitle ?? ''
  editForm.timecode = current.value.timecode ?? ''
  editForm.tags = [...(current.value.tags ?? [])]
  editTagDraft.value = ''
  editForm.characters = (current.value.characters ?? []).join(', ')
  editForm.notes = current.value.notes ?? ''
  editing.value = true
}

const relockBodyAfterModal = () => {
  void nextTick(() => {
    if (root.value) document.body.classList.add('is-locked')
  })
}

const closeEdit = () => {
  if (saving.value) return
  editing.value = false
  editError.value = ''
  episodeTitleAutofill.reset()
  relockBodyAfterModal()
}

const saveEdit = async () => {
  if (saving.value) return
  const seriesTitle = editForm.seriesName.trim()
  const isArtwork = editForm.kind === 'artwork'
  const season = Number(editForm.season)
  const episodeNumber = Number(editForm.episodeNumber)
  if (!seriesTitle) {
    editError.value = 'Enter a series name.'
    return
  }
  if (!isArtwork && (!Number.isInteger(season) || season < 1)) {
    editError.value = 'Season must be a positive number.'
    return
  }
  if (!isArtwork && (!Number.isInteger(episodeNumber) || episodeNumber < 1)) {
    editError.value = 'Episode must be a positive number.'
    return
  }
  saving.value = true
  editError.value = ''
  const id = editTargetId.value || current.value.id
  try {
    const updated = await api.updateScreenshot(id, {
      title: editForm.title.trim(),
      seriesName: seriesTitle,
      mediaType: editForm.mediaType,
      // Artworks keep episode fields untouched so editing never files them
      // into a reel.
      ...(isArtwork
        ? {}
        : { season, episodeNumber, episodeTitle: editForm.episodeTitle.trim() }),
      coverUrl: editForm.coverUrl,
      sceneTitle: editForm.sceneTitle.trim(),
      timecode: isArtwork ? '' : editForm.timecode.trim(),
      tags: splitMetadataList([...editForm.tags, editTagDraft.value].join(',')),
      characters: splitMetadataList(editForm.characters),
      notes: editForm.notes.trim(),
    })
    if (!updated) {
      editError.value = 'This cut no longer exists.'
      return
    }
    const target = visibleItems.value.find((item) => item.id === id)
    if (target) Object.assign(target, updated)
    editing.value = false
    relockBodyAfterModal()
    await invalidateScreenshotData(queryClient)
  } catch (error) {
    editError.value = errorMessage(error, 'Could not save these changes.')
  } finally {
    saving.value = false
  }
}

const { data: collectionsData } = useCollectionsQuery()
const collections = computed<Collection[]>(() => collectionsData.value ?? [])
const chosenCollection = ref('')
const comboOpen = ref(false)
const comboQuery = ref('')
const filteredCollections = computed(() => {
  const q = comboQuery.value.toLowerCase()
  return q ? collections.value.filter((c) => c.name.toLowerCase().includes(q)) : collections.value
})
const collectionName = (id: string) => collections.value.find((c) => c.id === id)?.name ?? ''

const pendingAdvance = ref(false)
const prev = () => {
  pendingAdvance.value = false
  if (index.value > 0) {
    index.value--
    zoom.value = 1
  }
}
const next = () => {
  if (index.value < visibleItems.value.length - 1) {
    index.value++
    zoom.value = 1
  } else {
    // At the last loaded cut: ask the parent to load the next page and
    // remember the intent, so this press advances once the page arrives.
    pendingAdvance.value = true
    emit('near-end')
  }
}

// Prefetch ahead: signal before the boundary so the next page is usually
// loaded by the time the member reaches it. A remembered boundary press
// advances into the newly loaded page instead of being lost.
watch([index, visibleItems], ([i, list]) => {
  if (list.length && i >= list.length - 4) emit('near-end')
  if (pendingAdvance.value && i < list.length - 1) {
    pendingAdvance.value = false
    index.value++
    zoom.value = 1
  }
})
const zoomIn = () => {
  zoom.value = Math.min(3, zoom.value + 0.25)
}
const zoomOut = () => {
  zoom.value = Math.max(0.5, zoom.value - 0.25)
}
const toggleFav = async () => {
  if (!isSignedIn.value) return
  const id = current.value.id
  const updated = await api.toggleFavourite(id)
  if (updated) {
    const target = visibleItems.value.find((item) => item.id === id)
    if (target) target.favourite = updated.favourite
  }
  await queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
}
const expanded = ref(false)
const fullscreenTrigger = ref<HTMLButtonElement | null>(null)
const expandedExit = ref<HTMLButtonElement | null>(null)
const setExpanded = async (value: boolean) => {
  expanded.value = value
  await nextTick()
  if (value) expandedExit.value?.focus()
  else if (fullscreenTrigger.value) fullscreenTrigger.value.focus()
  else root.value?.focus()
}
// In-app expanded view: fills the window with the image and hides the viewer
// chrome instead of putting the whole browser into OS-level fullscreen.
const toggleFullscreen = () => {
  if (confirmingDelete.value || deleting.value) return
  void setExpanded(!expanded.value)
}
const pickCollection = (id: string) => {
  chosenCollection.value = id
  comboOpen.value = false
}
const isAudioCurrent = computed(() => Boolean(current.value?.mimeType?.startsWith('audio/')))
const coverInput = ref<HTMLInputElement | null>(null)
const coverBusy = ref(false)
const coverError = ref('')
const pickCustomCover = () => coverInput.value?.click()
const applyCustomCover = async () => {
  // Query data is readonly; the refetch is what updates the viewer/card.
  await queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
}
const onCustomCoverFile = async (event: Event) => {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !isSignedIn.value) return
  const allowed = ['image/png', 'image/jpeg', 'image/webp', 'image/gif']
  if (file.type && !allowed.includes(file.type)) {
    coverError.value = 'Use a PNG, JPEG, WebP or GIF image.'
    return
  }
  if (file.size > 5 * 1024 * 1024) {
    coverError.value = 'That cover is larger than 5 MB.'
    return
  }
  coverBusy.value = true
  coverError.value = ''
  try {
    await api.uploadCustomCover(current.value.id, file)
    await applyCustomCover()
  } catch (error) {
    coverError.value = errorMessage(error, 'Could not upload that cover.')
  } finally {
    coverBusy.value = false
  }
}
const removeCustomCover = async () => {
  if (!isSignedIn.value) return
  coverBusy.value = true
  coverError.value = ''
  try {
    await api.removeCustomCover(current.value.id)
    await applyCustomCover()
  } catch (error) {
    coverError.value = errorMessage(error, 'Could not remove that cover.')
  } finally {
    coverBusy.value = false
  }
}

const addToCollection = async () => {
  if (!isSignedIn.value || !chosenCollection.value) return
  await api.addToCollection(chosenCollection.value, current.value.id)
  chosenCollection.value = ''
  await invalidateCollectionData(queryClient)
}

const onKey = (e: KeyboardEvent) => {
  if (editing.value) return
  if (e.key === 'Escape') {
    if (deleting.value) return
    if (confirmingDelete.value) confirmingDelete.value = false
    else if (expanded.value) void setExpanded(false)
    else emit('close')
    return
  }
  if (confirmingDelete.value) return
  // Typing in the collection filter must not drive the booth (f, +, arrows).
  const t = e.target as HTMLElement | null
  if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return
  // Media controls own their keys (seek/volume/fullscreen): arrows, f and
  // +/- pressed inside the player must not also drive booth navigation.
  if (t?.closest?.('.mediaviewer')) return
  if (e.key === 'ArrowLeft') prev()
  if (e.key === 'ArrowRight') next()
  if (e.key === 'f' || e.key === 'F') toggleFav()
  if (e.key === '+' || e.key === '=') zoomIn()
  if (e.key === '-') zoomOut()
}

let returnFocus: HTMLElement | null = null

// Warm the neighbouring originals so prev/next feels instant.
watch(
  current,
  (item) => {
    imageFailed.value = false
    coverError.value = ''
    coverBusy.value = false
    usingThumbFallback.value = false
    imageCorsFallback.value = Boolean(
      item?.originalUrl && isAmbientCorsBlocked(ambientKeyFor(item)),
    )
    if (!item) return
    if (!item.originalUrl) {
      clearAmbient()
    } else if (ambientOn.value) {
      const key = ambientKeyFor(item)
      if (key !== ambientAppliedKey) {
        const cached = getCachedAmbient(key)
        if (cached) applyAmbient(item, cached)
        else if (cached === null) clearAmbient()
        // Not cached yet: keep the previous glow until the new image loads.
      }
    }
    for (const offset of [-1, 1]) {
      const neighbor = visibleItems.value[index.value + offset]
      if (!neighbor?.originalUrl) continue
      const preload = new Image()
      // Match the viewer's per-item CORS mode: the API answers with Vary: origin,
      // so the preload must use the mode the viewer will use for this cut.
      // CORS-blocked cuts load without crossOrigin in the viewer.
      if (!isAmbientCorsBlocked(ambientKeyFor(neighbor))) {
        preload.crossOrigin = 'anonymous'
      }
      preload.src = neighbor.originalUrl
    }
  },
  { immediate: true },
)

onMounted(() => {
  returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  root.value?.focus()
  document.body.classList.add('is-locked')
})

onUnmounted(() => {
  document.body.classList.remove('is-locked')
  returnFocus?.focus()
})
</script>

<style scoped>
.viewer {
  position: fixed;
  inset: 0;
  z-index: var(--z-viewer);
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  grid-template-rows: minmax(0, 1fr);
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: var(--booth);
}
.viewer__ambient {
  position: absolute;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  pointer-events: none;
}
.ambient-layer {
  --ambient-primary: var(--booth-rgb);
  --ambient-secondary: var(--booth-rgb);
  --ambient-edge: var(--booth-rgb);
  position: absolute;
  inset: 0;
  opacity: 0;
  transition: opacity 520ms var(--ease);
  background:
    radial-gradient(70% 80% at 24% 28%, rgb(var(--ambient-primary) / 0.62), transparent 72%),
    radial-gradient(65% 75% at 78% 72%, rgb(var(--ambient-secondary) / 0.5), transparent 72%),
    radial-gradient(95% 105% at 50% 50%, rgb(var(--ambient-edge) / 0.5), transparent 80%),
    linear-gradient(155deg, rgb(var(--ambient-edge) / 0.55), var(--booth) 62%);
}
.ambient-layer.is-on {
  opacity: 1;
}
.viewer__main {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: 56px minmax(0, 1fr) 52px;
  min-width: 0;
  min-height: 0;
}
/* Scrim lives inside main, not the whole viewer: in the <=1023px stacked
   layout the panel sits below main, so the toolbar stays at main's bottom
   edge and its dark band must end there too. */
.viewer__scrim {
  position: absolute;
  inset: 0;
  z-index: 0;
  opacity: 0;
  pointer-events: none;
  transition: opacity 520ms var(--ease);
  background:
    linear-gradient(
      to bottom,
      rgba(7, 9, 15, 0.78) 0,
      rgba(7, 9, 15, 0.78) 56px,
      rgba(7, 9, 15, 0.25) 110px,
      rgba(7, 9, 15, 0) 170px,
      rgba(7, 9, 15, 0) calc(100% - 170px),
      rgba(7, 9, 15, 0.25) calc(100% - 110px),
      rgba(7, 9, 15, 0.78) calc(100% - 52px),
      rgba(7, 9, 15, 0.78) 100%
    ),
    radial-gradient(120% 100% at 50% 50%, transparent 50%, rgba(7, 9, 15, 0.55) 100%);
}
.viewer__scrim.is-on {
  opacity: 1;
}
.viewer__bar {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 16px;
  border-bottom: 1px solid var(--booth-line);
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 14px;
  font-variant-numeric: tabular-nums;
}
.viewer__code {
  flex-shrink: 0;
  color: var(--booth-text);
  letter-spacing: 0.04em;
  white-space: nowrap;
}
.viewer__series {
  min-width: 0;
  font-family: var(--font-sans);
  font-size: 12px;
  color: var(--booth-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.viewer__counter {
  flex-shrink: 0;
  margin-left: auto;
  color: var(--booth-muted);
  white-space: nowrap;
}
.viewer__close {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border: 1px solid var(--booth-line);
  border-radius: var(--r-3);
  background: transparent;
  color: var(--booth-text);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.viewer__close:hover {
  background: var(--booth-hover);
  color: var(--booth-text);
}
.viewer__close:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.viewer__stage {
  position: relative;
  z-index: 1;
  display: grid;
  /* Definite tracks: with an auto row the image's max-height:100% resolved
     against a content-sized area and the picture overflowed the stage. */
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  place-items: center;
  min-height: 0;
  padding: 24px 64px;
  overflow: hidden;
}
.viewer__img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  transition: transform var(--dur-2) var(--ease);
  transform-origin: center;
}
.viewer__empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: min(420px, 80%);
  max-height: 100%;
  aspect-ratio: 4 / 3;
  color: var(--booth-muted);
  text-align: center;
}
.viewer__empty-text {
  font-size: 12px;
  line-height: 17px;
  color: var(--booth-muted);
}
.viewer__nav {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  z-index: 2;
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border: 1px solid var(--gate-line);
  border-radius: var(--r-pill);
  background: var(--gate-bg);
  color: var(--gate-text);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.viewer__nav:hover {
  border-color: var(--gate-accent);
}
.viewer__nav:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}
.viewer__nav--prev {
  left: 12px;
}
.viewer__nav--next {
  right: 12px;
}
.viewer__exit {
  position: absolute;
  top: 16px;
  right: 16px;
  z-index: 3;
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border: 1px solid var(--gate-line);
  border-radius: var(--r-pill);
  background: var(--gate-bg);
  color: var(--gate-text);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease);
}
.viewer__exit:hover,
.viewer__exit:focus-visible {
  border-color: var(--gate-accent);
  color: var(--gate-text);
}
.viewer__toolbar {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 16px;
  border-top: 1px solid var(--booth-line);
}
.tools {
  display: flex;
  align-items: center;
  gap: 2px;
}
.tool {
  display: grid;
  place-items: center;
  min-width: 36px;
  height: 36px;
  padding: 0 6px;
  border: none;
  border-radius: var(--r-3);
  background: transparent;
  color: var(--booth-muted);
  font-family: var(--font-mono);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.tool:hover {
  background: var(--booth-hover);
  color: var(--booth-text);
}
.tool--value {
  min-width: 44px;
  cursor: default;
  color: var(--booth-muted);
}
.tool[aria-pressed='true'] {
  color: var(--gate-accent);
}
.tools__sep {
  width: 1px;
  height: 18px;
  background: var(--booth-line);
}
.viewer__hint {
  margin-left: auto;
  font-size: 11px;
  color: var(--booth-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* The index card */
.panel {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px;
  min-height: 0;
  border-left: 1px solid var(--booth-line);
  background: var(--surface);
  overflow-y: auto;
}
.panel__head {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--line);
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 14px;
  font-variant-numeric: tabular-nums;
}
.panel__code {
  color: var(--text-2);
  letter-spacing: 0.04em;
}
.panel__ep {
  color: var(--text-muted);
}
.panel__title-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}
.panel__title {
  min-width: 0;
  font-family: var(--font-display);
  font-size: 24px;
  line-height: 28px;
  font-weight: 600;
  letter-spacing: 0;
  overflow-wrap: anywhere;
}
.panel__edit {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
  height: 28px;
  padding: 0 9px;
  border: 1px solid var(--line);
  border-radius: var(--r-3);
  background: var(--elevated);
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition:
    color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease);
}
.panel__edit:hover:not(:disabled) {
  color: var(--text);
  border-color: var(--line-strong);
}
.panel__edit:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.edit-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.edit-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 120px;
  gap: 10px;
}
.edit-row--three {
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 0.8fr) minmax(0, 1fr);
}
.edit-row--one {
  grid-template-columns: minmax(0, 1fr);
}
.edit-row--two {
  grid-template-columns: minmax(0, 1fr);
}
.edit-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}
.edit-label {
  font-size: 11px;
  font-weight: 500;
  line-height: 14px;
  color: var(--text-muted);
}
.edit-hint {
  font-size: 11px;
  line-height: 15px;
  color: var(--text-muted);
}
.edit-optional {
  font-weight: 400;
  color: var(--text-muted);
  opacity: 0.85;
}
.edit-error {
  font-size: 12px;
  line-height: 17px;
  color: var(--danger);
}
@media (max-width: 520px) {
  .edit-row,
  .edit-row--one,
  .edit-row--three {
    grid-template-columns: minmax(0, 1fr);
  }
}
.panel__series {
  font-size: 12px;
  font-weight: 500;
  line-height: 16px;
  color: var(--text-muted);
  overflow-wrap: anywhere;
}
.panel__block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.panel__label {
  font-size: 11px;
  font-weight: 500;
  line-height: 14px;
  color: var(--text-muted);
}
.panel__chips,
.panel__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 10px;
}
/* A single very long character name must wrap inside the 340px card rather
   than push the panel sideways. */
.panel__chips .chip {
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
}
.panel__tags .tag {
  overflow-wrap: anywhere;
}
.panel__notes {
  padding: 8px 0 8px 12px;
  border-left: 2px solid var(--accent);
  font-size: 14px;
  line-height: 21px;
  color: var(--text-2);
  overflow-wrap: anywhere;
  white-space: pre-line;
}
.panel__meta {
  display: flex;
  flex-direction: column;
  gap: 0;
  margin: 4px 0 0;
  border-top: 1px solid var(--line);
}
.meta-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 0;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
}
.meta-row dt {
  flex: 0 0 auto;
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 500;
}
.meta-row dd {
  min-width: 0;
  margin: 0;
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
  text-align: right;
  overflow-wrap: anywhere;
}
.panel__collection {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 4px;
}
.combo-trigger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  height: 40px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-field);
  background: var(--elevated);
  color: var(--text);
  font-size: 12px;
  cursor: pointer;
}
.combo {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 4px;
  border: 1px solid var(--line-strong);
  border-radius: var(--r-4);
  background: var(--raised);
  animation: fade-in var(--dur-2) var(--ease);
}
.combo__search {
  height: 32px;
  margin-bottom: 2px;
  font-size: 12px;
}
.combo__item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border: none;
  border-radius: var(--r-2);
  background: transparent;
  color: var(--text-2);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.combo__item:hover {
  background: var(--elevated);
  color: var(--text);
}
.combo__item.is-active {
  color: var(--text);
}
.combo__dot {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--text-muted);
}

/* Tablet and below: the fixed 340px panel would leave too little stage, so
   the panel moves under the stage instead of beside it. */
@media (max-width: 1023px) {
  .viewer {
    grid-template-columns: minmax(0, 1fr);
    /* 180px floor: a short window must not squeeze the panel into a sliver. */
    grid-template-rows: minmax(0, 1fr) minmax(180px, 40vh);
  }
  .panel {
    /* Stacked under the square stage, the global `.panel` card radius would
       leave notches either side of the junction; square it and keep only the
       top divider so the two areas read as one surface. */
    border: none;
    border-top: 1px solid var(--line);
    border-radius: 0;
    padding: 16px;
  }
}
/* Half-screen desktop windows: the stacked panel is wide but only ~40vh tall,
   so its sections sit in two columns and the actions stay one short scroll
   away instead of three. Phones keep the single column. */
@media (min-width: 768px) and (max-width: 1023px) {
  .panel {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    align-content: start;
    align-items: start;
    gap: 12px 20px;
  }
  .panel__head,
  .panel__title-row,
  .panel__series {
    grid-column: 1 / -1;
  }
  .panel__danger {
    margin-top: 0;
  }
  .panel__notes {
    line-height: 20px;
  }
}
@media (max-width: 767px) {
  .viewer__main {
    grid-template-rows: 48px minmax(0, 1fr) 48px;
  }
  /* 56px clears the nav arrows even at their 44px touch size. */
  .viewer__stage {
    padding: 16px 56px;
  }
  /* Media players size by width: full-bleed makes them responsive instead
     of a small centred box; the arrows sit in the stage's top corners so
     they never cover the vinyl/sleeve. */
  .viewer__stage--media {
    padding: 8px;
  }
  .viewer__stage--media .viewer__nav {
    top: 8px;
    transform: none;
  }
  .viewer__stage--media .viewer__nav--prev {
    left: 8px;
  }
  .viewer__stage--media .viewer__nav--next {
    right: 8px;
  }
  /* Expanded portrait audio has spare side margins beside the stacked
     sleeve/disc, so keep nav arrows at the vertical centre away from the
     top-right exit button. */
  .viewer--expanded .viewer__stage--media .viewer__nav {
    top: 50%;
    transform: translateY(-50%);
  }
  .viewer__nav--prev {
    left: 6px;
  }
  .viewer__nav--next {
    right: 6px;
  }
  .viewer__hint {
    display: none;
  }
  .tool {
    min-width: 44px;
    height: 44px;
  }
}
/* Short portrait phones: keep the stage tall enough for the vinyl instead of
   letting the panel's 40vh share squeeze it to a tiny square. */
@media (max-width: 640px) and (max-height: 700px) and (orientation: portrait) {
  .viewer {
    grid-template-rows: minmax(0, 1fr) minmax(170px, 33vh);
  }
}
/* Touch: every control in the booth and the sheet clears 44px; the in-capsule
   tag remove keeps a 24px minimum so the capsules stay compact. */
@media (hover: none) {
  .viewer__close,
  .viewer__nav,
  .viewer__exit,
  .panel__edit,
  .tool {
    min-width: 44px;
    min-height: 44px;
  }
  .viewer__close,
  .viewer__nav,
  .viewer__exit {
    width: 44px;
    height: 44px;
  }
  .panel__edit {
    height: 40px;
    padding: 0 12px;
  }
  .combo-trigger {
    min-height: 44px;
  }
  .combo__search {
    height: 44px;
  }
  .combo__item {
    min-height: 44px;
    padding: 8px 10px;
  }
  .edit-form .field {
    height: 44px;
  }
  .edit-form .tags-input {
    min-height: 44px;
  }
  .tag-capsule__x {
    width: 24px;
    height: 24px;
  }
}

/* Half-height landscape windows (e.g. 900×450): the fixed chrome is the
   difference between a readable stage and a sliver, so it thins out. The
   panel moves to a side rail so the stage keeps its full height instead of
   collapsing to a strip under a 40vh panel. */
@media (max-width: 1023px) and (max-height: 620px) and (orientation: landscape) {
  .viewer {
    grid-template-columns: minmax(0, 1fr) minmax(240px, 34vw);
    grid-template-rows: minmax(0, 1fr);
  }
  .viewer__main {
    grid-template-rows: 44px minmax(0, 1fr) 44px;
  }
  .viewer__bar {
    gap: 8px;
    padding: 0 12px;
  }
  .viewer__stage {
    padding: 10px 56px;
  }
  .viewer__stage--media {
    padding: 8px;
  }
  .panel {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 12px;
    border: none;
    border-left: 1px solid var(--line);
    border-radius: 0;
  }
  .panel__title {
    font-size: 20px;
    line-height: 24px;
  }
  .panel__notes {
    font-size: 13px;
    line-height: 19px;
    padding: 6px 0 6px 12px;
  }
  .combo-trigger {
    height: 36px;
  }
}
/* Two-pane at 1024–1199: a little less side padding buys the image real area
   while the nav arrows still clear it. */
@media (min-width: 1024px) and (max-width: 1199px) {
  .viewer__stage {
    padding: 20px 56px;
  }
}

/* In-app expanded view: the image fills the window; no browser fullscreen. */
.viewer--expanded {
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
}
.viewer--expanded .viewer__main {
  grid-template-rows: minmax(0, 1fr);
}
.viewer--expanded .viewer__stage {
  padding: 0;
}
.viewer--expanded .viewer__img {
  width: 100%;
  height: 100%;
  max-width: none;
  max-height: none;
  object-fit: contain;
}

.panel__danger {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 12px;
  margin-top: auto;
  border-top: 1px solid var(--line);
}
.panel__danger .btn {
  align-self: flex-start;
}
.danger__note {
  font-size: 12px;
  line-height: 17px;
  color: var(--text-muted);
}
.danger__actions {
  display: flex;
  gap: 8px;
}
.danger__error {
  font-size: 12px;
  line-height: 17px;
  color: var(--danger);
}
.tags-input {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  min-height: 40px;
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
  font-size: 13px;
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
</style>
