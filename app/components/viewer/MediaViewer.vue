<template>
  <div class="mediaviewer" :class="{ 'mediaviewer--expanded': expanded }">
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
    <div v-else ref="hostEl" class="mediaviewer__host" :class="{ 'mediaviewer__host--audio': !isVideo }" :style="hostStyle">
      <div v-if="!isVideo" class="mediaviewer__vinyl-wrap">
        <VinylSleeve
          :item="props.item"
          :playing="playing"
          :playback-rate="playbackRate"
          :progress="progress"
          :expanded="expanded"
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
import { getCachedMedia, storeMedia } from '~/services/media/cache'

const props = defineProps<{ item: Screenshot; expanded?: boolean }>()

const isVideo = computed(() => (props.item.mimeType || '').startsWith('video/'))
const kind = computed(() => (isVideo.value ? 'video' : 'audio clip'))
const fetching = ref(true)
const failed = ref(false)
const pct = ref<number | null>(0)
const hostEl = ref<HTMLDivElement | null>(null)
const videoAspectRatio = ref<{ w: number; h: number } | null>(
  props.item.width && props.item.height
    ? { w: props.item.width, h: props.item.height }
    : null,
)
const hostStyle = computed(() => {
  if (!isVideo.value) return undefined
  const ratio = videoAspectRatio.value
  const w = ratio?.w ?? (props.item.width && props.item.height ? props.item.width : null)
  const h = ratio?.h ?? (props.item.width && props.item.height ? props.item.height : null)
  if (!w || !h) return undefined
  return { '--host-cap': `${(w / h) * 100}cqh`, '--host-ar': `${w / h}` }
})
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
let fsListener: (() => void) | null = null

function disposePlayer() {
  playing.value = false
  progress.value = 0
  if (player) {
    player.dispose()
    player = null
  }
  if (fsListener) {
    document.removeEventListener('fullscreenchange', fsListener)
    fsListener = null
  }
  if (objectUrl) {
    URL.revokeObjectURL(objectUrl)
    objectUrl = ''
  }
}

async function load() {
  const seq = ++loadSeq
  disposePlayer()
  videoAspectRatio.value =
    props.item.width && props.item.height
      ? { w: props.item.width, h: props.item.height }
      : null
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
    // Cache-aside: a previous play's blob replays instantly; only a miss
    // pays the Drive download (and stores its result for next time).
    let blob = await getCachedMedia(props.item)
    if (seq !== loadSeq) return
    if (!blob) {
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
      blob = new Blob(chunks, { type: props.item.mimeType || 'application/octet-stream' })
      // Fire-and-forget: playback below must not wait on the cache write.
      void storeMedia(props.item, blob)
    }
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

    // Track the media's intrinsic ratio so the host box and Video.js fluid
    // sizing follow portrait/square/ultra-wide clips instead of assuming 16:9.
    const applyIntrinsicRatio = () => {
      const video = hostEl.value?.querySelector('video') as HTMLVideoElement | null
      const w = video?.videoWidth
      const h = video?.videoHeight
      if (w && h) {
        videoAspectRatio.value = { w, h }
        try { (player as any)?.aspectRatio?.(`${w}:${h}`) } catch {}
      }
    }
    player?.on('loadedmetadata', applyIntrinsicRatio)
    player?.on('loadeddata', applyIntrinsicRatio)
    // Metadata may already be available for a cached/looped load.
    applyIntrinsicRatio()

    // Keep the vinyl sleeve visible in fullscreen: Video.js would otherwise
    // request fullscreen on its own (video-only) container, leaving audio
    // playback on a black screen. Route fullscreen through the host instead.
    if (player && hostEl.value) {
      const host = hostEl.value
      const originalRequest = (player as any).requestFullscreen.bind(player)
      const originalExit = (player as any).exitFullscreen.bind(player)
      (player as any).requestFullscreen = () => {
        if (typeof host.requestFullscreen !== 'function') return originalRequest()
        const result = host.requestFullscreen()
        const done = () => { try { (player as any)?.isFullscreen(true) } catch {} }
        if (result && typeof (result as any)?.then === 'function') {
          return (result as Promise<void>).then(done).catch(() => originalRequest())
        }
        done()
        return Promise.resolve()
      }
      (player as any).exitFullscreen = () => {
        if (document.fullscreenElement === host) {
          const result = document.exitFullscreen()
          const done = () => { try { (player as any)?.isFullscreen(false) } catch {} }
          if (result && typeof (result as any)?.then === 'function') {
            return (result as Promise<void>).then(done).catch(() => undefined)
          }
          done()
          return Promise.resolve()
        }
        try {
          const result = originalExit()
          if (result && typeof (result as any)?.then === 'function') {
            return (result as Promise<void>).catch(() => undefined)
          }
          return result
        } catch {
          return Promise.resolve()
        }
      }
      const onFullscreenChange = () => {
        try { (player as any)?.isFullscreen(document.fullscreenElement === host) } catch {}
      }
      document.addEventListener('fullscreenchange', onFullscreenChange)
      fsListener = onFullscreenChange

      // FullscreenToggle's click handler may run before our override is
      // observed in some builds; intercept at the DOM level too.
      const fsBtn = host.querySelector('.vjs-fullscreen-control')
      if (fsBtn) {
        fsBtn.addEventListener('click', (ev) => {
          ev.preventDefault()
          ev.stopImmediatePropagation()
          if (document.fullscreenElement === host) void document.exitFullscreen()
          else void host.requestFullscreen()
        }, true)
      }
    }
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
  /* Definite height + size container so the host can cap its width by the
     stage height (cqh below): fluid players otherwise size by width alone
     and clip or shrink inside tall/short stages. */
  height: 100%;
  min-height: 0;
  container-type: size;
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
  /* Keep the player inside the stage height on short/wide screens; the cap
     tracks the media's intrinsic ratio (see --host-cap) instead of 16:9. */
  width: min(1100px, 100%, var(--host-cap, 177.78cqh));
}
.mediaviewer__host--audio {
  /* The vinyl stage owns the height: audio has no video track for Video.js
     fluid mode to size from, so give the host an explicit ratio. */
  aspect-ratio: 16 / 9;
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
  /* Fill the ratio-sized host instead of Video.js's fluid padding-top box. */
  height: 100% !important;
  padding-top: 0 !important;
}
.mediaviewer__host--audio :deep(.vjs-big-play-button) {
  display: none;
}
.mediaviewer__vinyl-wrap {
  position: absolute;
  /* Reserve just the 30px control bar + breathing room (the bar stacks
     above the wrap), not 5em of dead black below the sleeve. */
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
  z-index: 4;
  pointer-events: auto;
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
.mediaviewer__host:fullscreen,
.mediaviewer__host:-webkit-full-screen {
  /* Constrain by both viewport dimensions using the media's own ratio instead
     of forcing 100vw x 100vh, so portrait/ultra-wide clips (and their control
     bar) stay inside the fullscreen viewport. */
  width: auto;
  height: auto;
  max-width: 100vw;
  max-height: 100vh;
  aspect-ratio: var(--host-ar, 16 / 9);
  margin: 0;
}
.mediaviewer__host:fullscreen .mediaviewer__vinyl-wrap,
.mediaviewer__host:-webkit-full-screen .mediaviewer__vinyl-wrap {
  inset: 0 0 3em 0;
}
/* Portrait-phone fullscreen: the wrap is viewport-tall, so the assembly's
   height-driven size (320px tall) becomes ~486px wide by aspect ratio and
   the disc/tonearm crop off the narrow stage's right edge. Size by width
   instead (height follows the 1.52 ratio), capped so height fits too. */
@media (max-width: 640px) and (orientation: portrait) {
  .mediaviewer__host:fullscreen :deep(.vinyl-assembly),
  .mediaviewer__host:-webkit-full-screen :deep(.vinyl-assembly) {
    width: min(92%, 640px, calc(80vh * 1.52));
    height: auto;
    max-height: 88%;
  }
  /* Expanded portrait audio is stacked absolutely, so the portrait fullscreen
     override above must not replace its height with auto (which would collapse
     the sleeve/disc/tonearm layout). */
  .mediaviewer__host:fullscreen :deep(.vinyl-stage--expanded .vinyl-assembly),
  .mediaviewer__host:-webkit-full-screen :deep(.vinyl-stage--expanded .vinyl-assembly) {
    width: 100%;
    height: min(140cqw, 100%);
    max-width: none;
    aspect-ratio: auto;
  }
}
@media (prefers-reduced-motion: reduce) {
  .mediaviewer__fill {
    transition: none;
  }
  .mediaviewer__track.is-indeterminate .mediaviewer__fill {
    animation: none !important;
  }
}
/* ImageViewer drops the stage's 56px side padding at this width, so the
   mediaviewer must too or the player still loses 112px at 641-767px. */
@media (max-width: 767px) {
  .mediaviewer {
    padding: 0 4px;
  }
}
@media (max-width: 640px) {
  /* Portrait phones: a square stage gives the vinyl sleeve/disc real area
     instead of the collapsed strip the 16:9 box left for them. */
  .mediaviewer__host--audio {
    aspect-ratio: 1 / 1;
    width: 100%;
    width: min(100%, 100cqh);
  }
  .mediaviewer__vinyl-wrap {
    inset: 0 0 2.5em 0;
  }
  /* Keep the 30px control bar usable: drop the volume slider (mute toggle
     stays) and the current-time readout so the seek bar keeps the room. */
  .mediaviewer__host :deep(.vjs-volume-control),
  .mediaviewer__host :deep(.vjs-current-time),
  .mediaviewer__host :deep(.vjs-time-separator) {
    display: none;
  }
}
/* Short landscape windows: the stage is height-starved, so audio uses a wide
   box capped by height and the wrap reserves only the control bar's height
   instead of 5em — otherwise the vinyl scene is a collapsed strip. */
@media (max-width: 1023px) and (max-height: 620px) and (orientation: landscape) {
  .mediaviewer {
    padding: 0 4px;
  }
  .mediaviewer__host--audio {
    aspect-ratio: 16 / 9;
    width: 100%;
    width: min(100%, 177.78cqh);
  }
  .mediaviewer__vinyl-wrap {
    inset: 0 0 2.5em 0;
  }
}
/* Expanded/full-screen audio uses the whole stage. In portrait this gives
   VinylSleeve a tall stage for its stacked sleeve + disc layout instead of a
   square floating in the middle of a tall screen. */
.mediaviewer--expanded {
  padding: 0;
}
.mediaviewer--expanded .mediaviewer__host--audio {
  width: 100%;
  height: 100%;
  max-width: none;
  aspect-ratio: auto;
}
.mediaviewer--expanded .mediaviewer__vinyl-wrap {
  inset: 0 0 2.5em 0;
}
</style>
