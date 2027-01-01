<template>
  <article class="plate" ref="rootEl" :class="[`plate--${mode}`, { 'is-selected': selected, 'is-selecting': selecting }]">
    <div class="plate__frame" :style="frameStyle">
      <button
        class="plate__hit"
        type="button"
        :aria-label="selecting ? `Select ${item.title || 'cut'}` : `Open ${item.title || 'cut'}`"
        :aria-pressed="selecting ? selected : undefined"
        @click="onCardClick"
      >
        <img
          v-if="displayCover && !imageFailed"
          :src="displayCover"
          :alt="item.title || 'Anime screenshot'"
          loading="lazy"
          decoding="async"
          class="plate__img"
          @error="scheduleRetry"
        />
        <span v-else class="plate__empty" aria-hidden="true">
          <Images :size="26" />
        </span>
      </button>

      <span class="plate__code slug">{{ mediaNo(item) }}</span>
      <span v-if="item.durationSeconds" class="plate__duration">{{ formatDuration(item.durationSeconds) }}</span>

      <span v-if="selecting" class="plate__check" :class="{ 'is-on': selected }" aria-hidden="true">
        <Check v-if="selected" :size="13" />
      </span>

      <button
        v-if="editable && !selecting"
        class="plate__fav"
        type="button"
        :aria-pressed="item.favourite"
        :aria-label="item.favourite ? 'Remove from favourites' : 'Add to favourites'"
        @click.stop="emit('toggle-favourite', item.id)"
      >
        <Heart :size="14" :fill="item.favourite ? 'currentColor' : 'none'" />
      </button>

      <label v-if="selectable && !selecting" class="plate__select" @click.stop>
        <input
          type="checkbox"
          :checked="selected"
          @change="emit('toggle-select', item.id)"
        />
        <span class="sr-only">Select {{ item.title || 'cut' }}</span>
      </label>

      <div v-if="mode !== 'grid'" class="plate__overlay">
        <span class="plate__overlay-series">{{ seriesName(item.animeId) }}</span>
        <span class="plate__overlay-title">{{ item.title || 'Untitled' }}</span>
        <span class="plate__overlay-ep">{{ frameEpisodeLabel(item) }}</span>
      </div>
    </div>

    <div v-if="mode === 'grid'" class="plate__meta">
      <div class="plate__row">
        <span class="plate__series">{{ seriesName(item.animeId) }}</span>
        <span class="plate__ep">{{ frameEpisodeLabel(item) }}</span>
      </div>
      <h3 class="plate__title">{{ item.title || 'Untitled' }}</h3>
      <p v-if="subtitle" class="plate__sub">{{ subtitle }}</p>
      <div v-if="item.tags.length" class="plate__tags">
        <span v-for="t in item.tags.slice(0, 4)" :key="t" class="tag">{{ t }}</span>
      </div>
      <div class="plate__foot">
        <span>{{ timeAgo(item.uploadedAt) }}</span>
        <span v-if="dims" class="plate__dims">{{ dims }}</span>
      </div>
    </div>
  </article>
</template>

<script setup lang="ts">
import { computed, ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { Check, Heart, Images } from '@lucide/vue'
import type { Screenshot } from '~/services/api/types'
import { dimensions, frameEpisodeLabel, mediaNo, timeAgo } from '~/utils/catalog'

const formatDuration = (seconds: number) => {
  const total = Math.round(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = String(total % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`
}
import { useAnimeIndex } from '~/composables/useAnimeIndex'
import { resolveAnimeCover } from '~/services/anilist'

const props = withDefaults(
  defineProps<{
    item: Screenshot
    selected: boolean
    mode?: 'masonry' | 'grid' | 'compact'
    selectable?: boolean
    editable?: boolean
    selecting?: boolean
    /** Multimedia surface only: a cut's custom cover replaces the
        series/AniList artwork there; everywhere else stays usual. */
    useCustomCover?: boolean
  }>(),
  { selectable: true, editable: true, selecting: false, useCustomCover: false },
)

const emit = defineEmits<{
  open: [id: string]
  'toggle-select': [id: string]
  'toggle-favourite': [id: string]
}>()

const onCardClick = () => {
  if (props.selecting) emit('toggle-select', props.item.id)
  else emit('open', props.item.id)
}

const { find: findAnime, seriesName } = useAnimeIndex()
const fallbackCover = ref('')
let coverReqId = 0

const isAudio = computed(() => (props.item.mimeType || '').startsWith('audio/'))
const loadFallbackCover = async () => {
  const current = ++coverReqId
  // Audio's real artwork is the series cover (or the AniList cover), so a
  // local placeholder thumbnail must never mask it. Video keeps its poster.
  if (!isAudio.value && (props.item.thumbGridUrl || props.item.thumbUrl)) {
    fallbackCover.value = ''
    return
  }
  const series = findAnime(props.item.animeId)
  if (!series) {
    fallbackCover.value = ''
    return
  }
  if (series.coverUrl) {
    fallbackCover.value = series.coverUrl
    return
  }
  const url = await resolveAnimeCover(series.title, series.altTitle)
  if (current === coverReqId) fallbackCover.value = url
}

const displayCover = computed(() => {
  if (isAudio.value && props.useCustomCover && props.item.customCoverUrl) {
    return props.item.customCoverUrl
  }
  if (isAudio.value) {
    const series = findAnime(props.item.animeId)
    if (series?.coverUrl) return series.coverUrl
    if (fallbackCover.value) return fallbackCover.value
  }
  return props.item.thumbGridUrl || props.item.thumbUrl || fallbackCover.value
})

watch(displayCover, () => {
  imageFailed.value = false
  retryCount.value = 0
  if (retryTimer.value) {
    clearTimeout(retryTimer.value)
    retryTimer.value = null
  }
})

const imageFailed = ref(false)
const retryCount = ref(0)
const retryTimer = ref<ReturnType<typeof setTimeout> | null>(null)
const MAX_RETRIES = 3

const scheduleRetry = () => {
  if (retryCount.value >= MAX_RETRIES) {
    imageFailed.value = true
    return
  }
  const delay = 400 * 2 ** retryCount.value
  retryCount.value += 1
  imageFailed.value = true
  if (retryTimer.value) clearTimeout(retryTimer.value)
  retryTimer.value = setTimeout(() => {
    imageFailed.value = false
    retryTimer.value = null
  }, delay)
}

watch(
  () => [props.item.thumbUrl, props.item.thumbGridUrl],
  () => {
    imageFailed.value = false
    retryCount.value = 0
    if (retryTimer.value) { clearTimeout(retryTimer.value); retryTimer.value = null }
  },
)

// When a card scrolls back into view after a failed/burst load, give it
// another chance instead of leaving the placeholder forever.
const rootEl = ref<HTMLElement | null>(null)
let visibilityObserver: IntersectionObserver | null = null
onMounted(() => {
  if (!rootEl.value) return
  visibilityObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting && imageFailed.value) {
        retryCount.value = 0
        imageFailed.value = false
        if (retryTimer.value) { clearTimeout(retryTimer.value); retryTimer.value = null }
      }
    }
  })
  visibilityObserver.observe(rootEl.value)
})
onBeforeUnmount(() => visibilityObserver?.disconnect())

const subtitle = computed(
  () => props.item.notes || props.item.description || props.item.sceneTitle || '',
)
const dims = computed(() => dimensions(props.item.width, props.item.height))

// Reserve the true plate ratio in masonry so lazy images cannot reflow the column
const frameStyle = computed(() => {
  if (props.mode !== 'masonry') return undefined
  const { width, height } = props.item
  if (isAudio.value && (!width || !height)) return { aspectRatio: '1 / 1' }
  if (!width || !height) return undefined
  return { aspectRatio: `${width} / ${height}` }
})
</script>

<style scoped>
.plate {
  min-width: 0;
}
.plate__frame {
  position: relative;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius-plate);
  background: var(--elevated);
  transition: border-color var(--dur-2) var(--ease);
}
.plate:hover .plate__frame {
  border-color: var(--line-strong);
}
.plate.is-selected .plate__frame {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}
.plate__hit {
  display: block;
  width: 100%;
  padding: 0;
  border: none;
  background: none;
  cursor: zoom-in;
}
/* The frame clips, so an outside ring on the plate would be invisible. */
.plate__hit:focus-visible {
  outline-offset: -3px;
  border-radius: calc(var(--radius-plate) - 1px);
}
.plate__img {
  width: 100%;
  display: block;
}
.plate__empty {
  display: grid;
  place-items: center;
  width: 100%;
  height: 100%;
  min-height: 120px;
  color: var(--text-muted);
}
.plate--masonry .plate__hit,
.plate--masonry .plate__img {
  height: 100%;
}
.plate--masonry .plate__img {
  object-fit: cover;
}
.plate--grid .plate__frame {
  aspect-ratio: 4 / 3;
}
.plate--grid .plate__hit,
.plate--grid .plate__img {
  height: 100%;
}
.plate--grid .plate__img {
  object-fit: cover;
}
.plate--compact .plate__frame {
  aspect-ratio: 16 / 10;
}
.plate--compact .plate__hit,
.plate--compact .plate__img {
  height: 100%;
}
.plate--compact .plate__img {
  object-fit: cover;
}

.plate__code {
  position: absolute;
  top: 8px;
  left: 8px;
  z-index: 2;
}
.plate__duration {
  position: absolute;
  right: 8px;
  bottom: 8px;
  z-index: 2;
  padding: 2px 7px;
  border: 1px solid var(--gate-line);
  border-radius: var(--r-pill);
  background: var(--gate-bg);
  color: var(--gate-text);
  font-family: var(--font-mono);
  font-size: 10px;
  font-variant-numeric: tabular-nums;
}
.plate__fav {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 2;
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border: 1px solid var(--gate-line);
  border-radius: var(--r-2);
  background: var(--gate-bg);
  color: var(--gate-text);
  cursor: pointer;
  opacity: 0;
  pointer-events: none;
  transition:
    opacity var(--dur-2) var(--ease),
    background-color var(--dur-2) var(--ease),
    color var(--dur-2) var(--ease);
}
.plate__fav:hover {
  border-color: var(--accent);
}
.plate__fav[aria-pressed='true'] {
  color: var(--gate-accent);
}
.plate__fav:focus-visible {
  opacity: 1;
  pointer-events: auto;
}
/* Only real hover pointers show the corner controls — including the favourited
   state, which would otherwise pin a heart square over a touch thumbnail. A tap
   on a touch screen leaves a sticky :hover, so these stay hover-only. */
@media (hover: hover) {
  .plate__fav[aria-pressed='true'],
  .plate:hover .plate__fav,
  .plate:hover .plate__select {
    opacity: 1;
    pointer-events: auto;
  }
}
.plate__select {
  position: absolute;
  left: 8px;
  bottom: 8px;
  z-index: 2;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: var(--r-1);
  background: var(--gate-bg);
  border: 1px solid var(--gate-line);
  opacity: 0;
  pointer-events: none;
  transition: opacity var(--dur-2) var(--ease);
}
.plate__select input {
  width: 13px;
  height: 13px;
  accent-color: var(--gate-accent);
  cursor: pointer;
}
.plate.is-selected .plate__select,
.plate__select:focus-within {
  opacity: 1;
  pointer-events: auto;
}
/* Selection mode (mobile): the whole card toggles, so the badge only reports
   state and stays small enough not to swallow the thumbnail. */
.plate__check {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 2;
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border: 1px solid var(--gate-line);
  border-radius: var(--r-1);
  background: var(--gate-bg);
  color: var(--accent-ink);
  pointer-events: none;
  transition:
    background-color var(--dur-2) var(--ease),
    border-color var(--dur-2) var(--ease);
}
.plate__check.is-on {
  border-color: var(--accent-fill);
  background: var(--accent-fill);
}
.plate.is-selecting .plate__hit {
  cursor: pointer;
}
.plate__overlay {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 36px 12px 11px;
  background: linear-gradient(to top, rgba(6, 8, 15, 0.92), rgba(6, 8, 15, 0.35) 55%, transparent);
  color: var(--gate-text);
  pointer-events: none;
}
.plate__overlay-series {
  font-size: 11px;
  font-weight: 500;
  line-height: 14px;
  color: rgba(246, 248, 255, 0.78);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.plate__overlay-title {
  font-family: var(--font-display);
  font-size: 15px;
  line-height: 19px;
  font-weight: 700;
  letter-spacing: -0.01em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.plate__overlay-ep {
  align-self: flex-start;
  margin-top: 2px;
  padding: 2px 7px;
  border-radius: var(--r-pill);
  background: rgba(246, 248, 255, 0.14);
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 13px;
  font-variant-numeric: tabular-nums;
  color: var(--gate-text);
}

.plate__meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 2px 0;
}
.plate__row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 11px;
  line-height: 14px;
}
.plate__series {
  color: var(--text-2);
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.plate__ep {
  font-family: var(--font-mono);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
.plate__title {
  font-family: var(--font-display);
  font-size: 18px;
  line-height: 22px;
  font-weight: 600;
  letter-spacing: 0;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.plate--grid .plate__title {
  font-size: 16px;
  line-height: 20px;
}
.plate__sub {
  font-size: 12px;
  line-height: 17px;
  color: var(--text-2);
  overflow: hidden;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.plate__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 2px;
  min-width: 0;
}
/* A caption-free tag can be one long token; it must not push the card wide. */
.plate__tags .tag {
  max-width: 100%;
  overflow-wrap: anywhere;
}
.plate__foot {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  margin-top: 2px;
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 14px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.plate__dims {
  white-space: nowrap;
}

/* Touch: the resting card stays clean — thumbnail and title overlay only. The
   corner controls would be 44px tap targets on a 135px phone plate, so they are
   left to hover/focus devices; touch selects through the page's selection mode
   and favourites from the viewer. The title overlay keeps the bottom edge, and
   the slug steps aside so it is not covered. */
@media (hover: none) {
  .plate--masonry .plate__code,
  .plate--compact .plate__code {
    display: none;
  }
  .plate--masonry .plate__overlay,
  .plate--compact .plate__overlay {
    padding: 16px 8px 6px;
  }
  .plate--masonry .plate__overlay-series,
  .plate--masonry .plate__overlay-ep,
  .plate--compact .plate__overlay-series,
  .plate--compact .plate__overlay-ep {
    display: none;
  }
  .plate--masonry .plate__overlay-title,
  .plate--compact .plate__overlay-title {
    font-size: 14px;
    line-height: 18px;
  }
}
</style>
