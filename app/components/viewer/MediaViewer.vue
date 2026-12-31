<template>
  <div class="mediaviewer">
    <div v-if="fetching" class="mediaviewer__fetch">
      <div
        class="mediaviewer__track"
        :class="{ 'is-indeterminate': pct === null }"
        role="progressbar"
        aria-valuemin="0"
        aria-valuemax="100"
        :aria-valuenow="pct ?? undefined"
        :aria-label="`Fetching media${pct !== null ? ` — ${pct}%` : ''}`"
      >
        <div
          class="mediaviewer__fill"
          :style="pct !== null ? { width: `${pct}%` } : undefined"
        />
      </div>
      <p class="mediaviewer__fetch-label">
        {{ pct !== null ? `Fetching from Drive… ${pct}%` : 'Fetching from Drive…' }}
      </p>
    </div>
    <div v-else-if="failed" class="mediaviewer__failed">
      <p role="alert">This {{ kind }} could not be loaded.</p>
      <button type="button" class="btn btn--sm" @click="load">Try again</button>
    </div>
    <div v-else ref="hostEl" class="mediaviewer__host" :class="{ 'mediaviewer__host--audio': !isVideo }">
      <div
        v-if="!isVideo"
        class="mediaviewer__cover"
        :class="{ 'is-playing': playing }"
        role="button"
        tabindex="0"
        :aria-label="playing ? 'Pause audio' : 'Play audio'"
        @click="togglePlay"
        @keydown.enter.prevent="togglePlay"
        @keydown.space.prevent="togglePlay"
      >
        <img v-if="coverSrc" :src="coverSrc" alt="" class="mediaviewer__cover-img" />
        <div v-else class="mediaviewer__cover-fallback" aria-hidden="true"><Music :size="44" /></div>
        <span class="mediaviewer__eq" aria-hidden="true"><i /><i /><i /><i /><i /></span>
        <span class="mediaviewer__cover-play" aria-hidden="true">
          <Pause v-if="playing" :size="22" />
          <Play v-else :size="22" />
        </span>
      </div>
      <video class="video-js mediaviewer__player" playsinline />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Music, Pause, Play } from '@lucide/vue'
import type { Screenshot } from '~/services/api/types'

const props = defineProps<{ item: Screenshot }>()

const isVideo = computed(() => (props.item.mimeType || '').startsWith('video/'))
const kind = computed(() => (isVideo.value ? 'video' : 'audio clip'))
const fetching = ref(true)
const failed = ref(false)
const pct = ref<number | null>(0)
const hostEl = ref<HTMLDivElement | null>(null)
const playing = ref(false)
const coverSrc = computed(() => props.item.thumbUrl || '')
const togglePlay = () => {
  if (!player) return
  if (player.paused()) void player.play()
  else player.pause()
}

let player: {
  dispose: () => void
  on: (event: string, callback: () => void) => void
  paused: () => boolean
  play: () => void
  pause: () => void
} | null = null
let objectUrl = ''
let loadSeq = 0

function disposePlayer() {
  playing.value = false
  if (player) {
    player.dispose()
    player = null
  }
  if (objectUrl) {
    URL.revokeObjectURL(objectUrl)
    objectUrl = ''
  }
}

async function load() {
  const seq = ++loadSeq
  disposePlayer()
  if (!props.item.originalUrl) {
    fetching.value = false
    failed.value = true
    return
  }
  fetching.value = true
  failed.value = false
  const total = props.item.fileSize || null
  pct.value = total ? 0 : null
  try {
    const response = await fetch(props.item.originalUrl)
    if (!response.ok || !response.body) throw new Error(`Fetch failed (${response.status})`)
    const reader = response.body.getReader()
    const chunks: BlobPart[] = []
    let loaded = 0
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      if (seq !== loadSeq) {
        await reader.cancel().catch(() => undefined)
        return
      }
      if (value) {
        chunks.push(value)
        loaded += value.length
        if (total) pct.value = Math.min(100, Math.round((loaded / total) * 100))
      }
    }
    if (seq !== loadSeq) return
    const blob = new Blob(chunks, { type: props.item.mimeType || 'application/octet-stream' })
    objectUrl = URL.createObjectURL(blob)
    fetching.value = false
    // Load Video.js (and its stylesheet) only when media actually plays, so
    // image-only visits never download the player bundle.
    const [{ default: videojs }] = await Promise.all([
      import('video.js'),
      import('video.js/dist/video-js.css'),
    ])
    await nextTick()
    if (seq !== loadSeq) return
    const el = hostEl.value?.querySelector('video')
    if (!el) throw new Error('Player element missing')
    player = videojs(el, {
      controls: true,
      fluid: true,
      preload: 'metadata',
      poster: props.item.thumbUrl || undefined,
      playbackRates: [0.5, 0.75, 1, 1.25, 1.5, 2],
      sources: [
        {
          src: objectUrl,
          ...(props.item.mimeType ? { type: props.item.mimeType } : {}),
        },
      ],
    })
    player.on('play', () => (playing.value = true))
    player.on('pause', () => (playing.value = false))
    player.on('ended', () => (playing.value = false))
  } catch {
    if (seq !== loadSeq) return
    fetching.value = false
    failed.value = true
  }
}

watch(() => props.item.id, () => void load(), { immediate: true })
onBeforeUnmount(() => {
  loadSeq++
  disposePlayer()
})
</script>

<style scoped>
.mediaviewer {
  display: grid;
  place-items: center;
  width: 100%;
  padding: 0 56px;
}
.mediaviewer__fetch {
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: min(420px, 100%);
}
.mediaviewer__track {
  height: 6px;
  border-radius: var(--r-pill);
  background: var(--elevated);
  overflow: hidden;
}
.mediaviewer__fill {
  height: 100%;
  border-radius: inherit;
  background: var(--accent);
  transition: width 0.2s ease;
}
.mediaviewer__track.is-indeterminate .mediaviewer__fill {
  width: 40%;
  animation: mediaviewer-indeterminate 1.2s ease-in-out infinite;
}
@keyframes mediaviewer-indeterminate {
  0% {
    transform: translateX(-110%);
  }
  100% {
    transform: translateX(280%);
  }
}
.mediaviewer__fetch-label {
  margin: 0;
  text-align: center;
  font-size: 12px;
  color: var(--booth-muted);
  font-variant-numeric: tabular-nums;
}
.mediaviewer__failed {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  color: var(--booth-muted);
  font-size: 13px;
}
.mediaviewer__host {
  position: relative;
  width: min(1100px, 100%);
}
/* Audio skin: the cover artwork replaces the black video area; Video.js
   keeps only its themed control bar below it. */
.mediaviewer__host--audio :deep(.vjs-tech) {
  opacity: 0;
}
.mediaviewer__host--audio :deep(.vjs-poster) {
  display: none;
}
.mediaviewer__host--audio :deep(.video-js) {
  background: transparent;
}
.mediaviewer__host--audio :deep(.vjs-big-play-button) {
  display: none;
}
.mediaviewer__cover {
  position: absolute;
  z-index: 2;
  inset: 0 0 3em 0;
  display: grid;
  place-items: center;
  border-radius: var(--radius-plate) var(--radius-plate) 0 0;
  overflow: hidden;
  background: var(--booth);
  cursor: pointer;
}
.mediaviewer__cover:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}
.mediaviewer__cover-img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.mediaviewer__cover.is-playing .mediaviewer__cover-img {
  animation: mediaviewer-cover-pulse 3.2s ease-in-out infinite alternate;
}
@keyframes mediaviewer-cover-pulse {
  from {
    transform: scale(1);
  }
  to {
    transform: scale(1.05);
  }
}
.mediaviewer__cover-fallback {
  display: grid;
  place-items: center;
  width: 100%;
  height: 100%;
  color: var(--booth-muted);
}
.mediaviewer__eq {
  position: absolute;
  left: 14px;
  bottom: 14px;
  display: flex;
  align-items: flex-end;
  gap: 3px;
  height: 22px;
  padding: 6px 8px;
  border-radius: var(--r-pill);
  background: rgba(8, 8, 14, 0.55);
}
.mediaviewer__eq i {
  display: block;
  width: 3px;
  height: 6px;
  border-radius: 2px;
  background: var(--gate-accent);
  transform-origin: bottom;
}
.mediaviewer__cover.is-playing .mediaviewer__eq i {
  animation: mediaviewer-eq 0.9s ease-in-out infinite alternate;
}
.mediaviewer__cover.is-playing .mediaviewer__eq i:nth-child(2) {
  animation-delay: 0.15s;
}
.mediaviewer__cover.is-playing .mediaviewer__eq i:nth-child(3) {
  animation-delay: 0.3s;
}
.mediaviewer__cover.is-playing .mediaviewer__eq i:nth-child(4) {
  animation-delay: 0.45s;
}
.mediaviewer__cover.is-playing .mediaviewer__eq i:nth-child(5) {
  animation-delay: 0.6s;
}
@keyframes mediaviewer-eq {
  from {
    transform: scaleY(0.4);
  }
  to {
    transform: scaleY(1.6);
  }
}
.mediaviewer__cover-play {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  display: grid;
  place-items: center;
  width: 56px;
  height: 56px;
  border: 1px solid var(--gate-line);
  border-radius: var(--r-pill);
  background: var(--gate-bg);
  color: var(--gate-accent);
  opacity: 1;
  transition: opacity var(--dur-1) var(--ease);
}
.mediaviewer__cover.is-playing .mediaviewer__cover-play {
  opacity: 0;
}
.mediaviewer__cover.is-playing:hover .mediaviewer__cover-play {
  opacity: 1;
}
.mediaviewer__host :deep(.video-js) {
  font-family: inherit;
  color: var(--text);
  background: #000;
  border-radius: var(--radius-plate);
  overflow: hidden;
}
.mediaviewer__host :deep(.vjs-control-bar) {
  background: rgba(8, 8, 14, 0.78);
}
.mediaviewer__host :deep(.vjs-play-progress),
.mediaviewer__host :deep(.vjs-volume-level) {
  background: var(--accent);
}
.mediaviewer__host :deep(.vjs-big-play-button) {
  border-color: var(--accent);
  color: var(--accent);
  background: rgba(8, 8, 14, 0.55);
}
.mediaviewer__host :deep(.vjs-current-time),
.mediaviewer__host :deep(.vjs-duration),
.mediaviewer__host :deep(.vjs-time-separator) {
  color: var(--text);
}
@media (prefers-reduced-motion: reduce) {
  .mediaviewer__fill {
    transition: none;
  }
  .mediaviewer__track.is-indeterminate .mediaviewer__fill {
    animation: none !important;
  }
  .mediaviewer__cover.is-playing .mediaviewer__cover-img,
  .mediaviewer__cover.is-playing .mediaviewer__eq i {
    animation: none !important;
  }
}
@media (max-width: 640px) {
  .mediaviewer {
    padding: 0 8px;
  }
}
</style>
