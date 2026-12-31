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
      <div v-if="!isVideo" class="mediaviewer__vinyl-wrap">
        <VinylSleeve
          :item="props.item"
          :playing="playing"
          :playback-rate="playbackRate"
          :progress="progress"
          @toggle-play="togglePlay"
        />
      </div>
      <video class="video-js mediaviewer__player" playsinline />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import type { Screenshot } from '~/services/api/types'
import VinylSleeve from '~/components/viewer/VinylSleeve.vue'

const props = defineProps<{ item: Screenshot }>()

const isVideo = computed(() => (props.item.mimeType || '').startsWith('video/'))
const kind = computed(() => (isVideo.value ? 'video' : 'audio clip'))
const fetching = ref(true)
const failed = ref(false)
const pct = ref<number | null>(0)
const hostEl = ref<HTMLDivElement | null>(null)
const playing = ref(false)
const progress = ref(0)
const playbackRate = ref(1)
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
  playbackRate: () => number | undefined
  currentTime: () => number | undefined
  duration: () => number | undefined
} | null = null
let objectUrl = ''
let loadSeq = 0

function disposePlayer() {
  playing.value = false
  progress.value = 0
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
    player?.on('play', () => (playing.value = true))
    player?.on('pause', () => (playing.value = false))
    player?.on('ended', () => (playing.value = false))
    player?.on('ratechange', () => {
      playbackRate.value = player?.playbackRate() || 1
    })
    player?.on('timeupdate', () => {
      const duration = player?.duration() || 0
      const current = player?.currentTime() || 0
      progress.value = duration > 0 ? Math.min(1, Math.max(0, current / duration)) : 0
    })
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
.mediaviewer__host--audio :deep(.vjs-tech),
.mediaviewer__host--audio :deep(.vjs-poster) {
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
.mediaviewer__vinyl-wrap {
  position: absolute;
  inset: 0 0 3em 0;
  z-index: 2;
  overflow: hidden;
  border-radius: var(--radius-plate) var(--radius-plate) 0 0;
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
}
@media (max-width: 640px) {
  .mediaviewer {
    padding: 0 8px;
  }
}
</style>
