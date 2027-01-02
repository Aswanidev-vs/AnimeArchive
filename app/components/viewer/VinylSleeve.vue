<template>
  <div
    class="vinyl-stage"
    :class="{ 'vinyl-stage--expanded': expanded }"
    :data-style="style"
  >
    <div class="vinyl-backdrop" :style="backdropStyle" aria-hidden="true" />
    <div class="vinyl-vignette" aria-hidden="true" />

    <div class="vinyl-stage__scene">
      <div class="vinyl-assembly" :class="{ 'is-open': isOpen, 'is-deck': style === 'deck' }">
        <!-- Optional turntable plinth behind platter & tonearm in deck mode -->
        <div v-if="style === 'deck'" class="vinyl-plinth" aria-hidden="true">
          <div class="vinyl-plinth__rpm">
            <span class="vinyl-plinth__dot" />
            <span>33⅓ RPM</span>
          </div>
        </div>

        <!-- Vinyl disc sliding out from behind the right edge of the sleeve -->
        <div class="vinyl-disc-slot" aria-hidden="true">
          <div
            class="vinyl-disc"
            :class="`vinyl-disc--${style}`"
            :style="{ transform: `rotate(${angle.toFixed(2)}deg)` }"
          >
            <img
              v-if="style === 'holo' && coverSrc"
              :src="coverSrc"
              alt=""
              class="vinyl-disc__picture"
              draggable="false"
            />
            <span class="vinyl-disc__grooves" />
            <span
              class="vinyl-disc__sheen"
              :style="style === 'holo' ? { transform: `rotate(${(-angle * 1.4).toFixed(2)}deg)` } : undefined"
            />
            <img
              v-if="style !== 'holo' && coverSrc && !coverFailed"
              :src="coverSrc"
              alt=""
              class="vinyl-disc__label"
              draggable="false"
              @error="coverFailed = true"
            />
            <span v-else-if="style !== 'holo'" class="vinyl-disc__label vinyl-disc__label--color" />
            <span class="vinyl-disc__hole" />
            <span class="vinyl-disc__marker" aria-hidden="true" />
          </div>
        </div>

        <!-- Pivoted SVG tonearm (rests off disc when paused, tracks progress when playing) -->
        <svg
          class="vinyl-tonearm"
          :class="{ 'is-s-arm': style === 'deck' }"
          viewBox="0 0 120 160"
          preserveAspectRatio="xMidYMid meet"
          aria-hidden="true"
          :style="{ transform: `rotate(${tonearmAngle.toFixed(2)}deg)` }"
        >
          <defs>
            <linearGradient id="vinylArmGrad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#f2f4f8" />
              <stop offset="100%" stop-color="#8b92a6" />
            </linearGradient>
          </defs>
          <!-- Pivot base -->
          <circle cx="92" cy="24" r="11" fill="#181a24" stroke="rgba(255,255,255,0.22)" stroke-width="1.5" />
          <circle cx="92" cy="24" r="4.5" fill="#2d3242" />
          <!-- Arm tube -->
          <path
            v-if="style === 'deck'"
            d="M 92 24 C 92 62, 74 72, 68 106 L 63 122"
            fill="none"
            stroke="url(#vinylArmGrad)"
            stroke-width="3.6"
            stroke-linecap="round"
          />
          <path
            v-else
            d="M 92 24 Q 90 66, 70 112"
            fill="none"
            stroke="url(#vinylArmGrad)"
            stroke-width="3.4"
            stroke-linecap="round"
          />
          <!-- Headshell / cartridge -->
          <g :transform="style === 'deck' ? 'translate(61, 121) rotate(22)' : 'translate(68, 111) rotate(28)'">
            <rect x="-5" y="-2" width="10" height="16" rx="2" fill="#171923" stroke="rgba(255,255,255,0.18)" stroke-width="1" />
            <circle cx="0" cy="11" r="1.8" fill="#ffb067" />
          </g>
        </svg>

        <!-- Album sleeve (series cover art) -->
        <div
          class="vinyl-sleeve"
          role="button"
          tabindex="0"
          :aria-label="playing ? 'Pause audio' : 'Play audio'"
          @click="togglePlay"
          @keydown.enter.prevent="togglePlay"
          @keydown.space.prevent="togglePlay"
        >
          <img
            v-if="coverSrc && !coverFailed"
            :src="coverSrc"
            alt=""
            class="vinyl-sleeve__art"
            draggable="false"
            @error="coverFailed = true"
          />
          <div v-else class="vinyl-sleeve__art vinyl-sleeve__art--fallback" aria-hidden="true">
            <Music :size="52" />
          </div>
          <span class="vinyl-sleeve__spine" aria-hidden="true" />
          <span class="vinyl-sleeve__sheen" aria-hidden="true" />
        </div>
      </div>

      <!-- Bottom-center pill controls inside the stage -->
      <div class="vinyl-controls">
        <div class="vinyl-style-pills" role="group" aria-label="Vinyl style">
          <button
            v-for="option in styles"
            :key="option.value"
            type="button"
            class="vinyl-style-pills__btn"
            :class="{ 'is-active': style === option.value }"
            :aria-pressed="style === option.value"
            @click="style = option.value"
          >
            {{ option.label }}
          </button>
        </div>
        <button
          type="button"
          class="vinyl-calm-btn"
          :class="{ 'is-active': calmMotion }"
          :aria-label="calmMotion ? 'Resume disc rotation' : 'Pause disc rotation'"
          :aria-pressed="calmMotion"
          :title="calmMotion ? 'Resume disc rotation' : 'Pause disc rotation'"
          @click="calmMotion = !calmMotion"
        >
          <Pause v-if="calmMotion" :size="12" />
          <Disc3 v-else :size="12" />
          <span class="vinyl-calm-btn__label">{{ calmMotion ? 'Still' : 'Spin' }}</span>
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Disc3, Music, Pause } from '@lucide/vue'
import type { Screenshot } from '~/services/api/types'
import { useAnimeIndex } from '~/composables/useAnimeIndex'
import { resolveAnimeCover } from '~/services/anilist'

const props = defineProps<{
  item: Screenshot
  playing: boolean
  playbackRate?: number
  progress?: number
  expanded?: boolean
}>()
const emit = defineEmits<{ togglePlay: [] }>()

const styles = [
  { value: 'classic', label: 'Classic LP' },
  { value: 'translucent', label: 'Translucent' },
  { value: 'deck', label: 'Turntable' },
  { value: 'holo', label: 'Holo' },
] as const
type VinylStyle = (typeof styles)[number]['value']

const style = ref<VinylStyle>('classic')
const calmMotion = ref(false)
const angle = ref(0)
const tonearmAngle = ref(-28)

const { find: findAnime } = useAnimeIndex()
const isAudio = computed(() => (props.item.mimeType || '').startsWith('audio/'))
const fallbackCover = ref('')
const coverFailed = ref(false)
let coverReqId = 0

const loadFallbackCover = async () => {
  const current = ++coverReqId
  // Audio's fallback artwork is the series/AniList cover, so a local
  // placeholder thumbnail must never mask it.
  if (!isAudio.value && props.item.thumbUrl) {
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

watch(
  () => [props.item.thumbUrl, props.item.animeId, findAnime(props.item.animeId)?.coverUrl],
  loadFallbackCover,
  { immediate: true },
)

const coverSrc = computed(() => {
  // A cut's custom cover always wins for audio, on every surface.
  if (isAudio.value && props.item.customCoverUrl) {
    return props.item.customCoverUrl
  }
  if (isAudio.value) {
    const series = findAnime(props.item.animeId)
    if (series?.coverUrl) return series.coverUrl
    if (fallbackCover.value) return fallbackCover.value
  }
  return props.item.thumbUrl || fallbackCover.value || ''
})
const backdropStyle = computed(() =>
  coverSrc.value ? { backgroundImage: `url(${coverSrc.value})` } : {},
)
watch(coverSrc, () => (coverFailed.value = false))
const isOpen = computed(() => props.playing)

const togglePlay = () => {
  emit('togglePlay')
}

let raf = 0
let lastTs = 0
let currentAngle = 0
let velocity = 0
let currentArm = -28

function prefersReducedMotion() {
  return import.meta.client && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

function frame(ts: number) {
  raf = 0
  if (!lastTs) lastTs = ts
  const dt = Math.min(0.05, (ts - lastTs) / 1000)
  lastTs = ts

  const reduce = calmMotion.value || prefersReducedMotion()
  const rate = props.playbackRate ?? 1
  const targetVelocity = props.playing && !reduce ? 150 * rate : 0
  const inertia = props.playing ? 3.2 : 1.9
  velocity += (targetVelocity - velocity) * Math.min(1, dt * inertia)
  if (Math.abs(targetVelocity - velocity) < 0.05 && targetVelocity === 0) {
    velocity = 0
  }
  if (Math.abs(velocity) > 0.05) {
    currentAngle = (currentAngle + velocity * dt) % 360
    const nextAngle = Math.round(currentAngle * 100) / 100
    if (nextAngle !== angle.value) angle.value = nextAngle
  }

  const prog = Math.min(1, Math.max(0, props.progress ?? 0))
  const armTarget = props.playing ? 2 + prog * 18 : -28
  currentArm += (armTarget - currentArm) * Math.min(1, dt * 4.5)
  if (Math.abs(armTarget - currentArm) < 0.05) {
    currentArm = armTarget
  }
  const nextArm = Math.round(currentArm * 100) / 100
  if (nextArm !== tonearmAngle.value) tonearmAngle.value = nextArm

  const stillSpinning = targetVelocity !== 0 || velocity !== 0
  const armMoving = currentArm !== armTarget
  if (stillSpinning || armMoving) {
    raf = requestAnimationFrame(frame)
  } else {
    lastTs = 0
  }
}

function ensureLoop() {
  if (!import.meta.client || raf) return
  lastTs = 0
  raf = requestAnimationFrame(frame)
}

watch(
  [() => props.playing, () => props.progress, () => props.playbackRate, calmMotion],
  ensureLoop,
)

onBeforeUnmount(() => {
  if (raf) {
    cancelAnimationFrame(raf)
    raf = 0
  }
})

ensureLoop()
</script>

<style scoped>
.vinyl-stage {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  border-radius: var(--radius-plate);
  isolation: isolate;
  background: #0d0e14;
  container-type: size;
  container-name: vinyl;
}
.vinyl-backdrop {
  position: absolute;
  inset: -12%;
  background-size: cover;
  background-position: center;
  filter: blur(48px) saturate(1.35) brightness(0.42);
  transform: scale(1.12);
  z-index: 0;
}
.vinyl-vignette {
  position: absolute;
  inset: 0;
  background:
    radial-gradient(ellipse at center, transparent 28%, rgba(4, 5, 10, 0.58) 100%),
    linear-gradient(to bottom, transparent 58%, rgba(4, 5, 10, 0.72) 100%);
  z-index: 1;
}
.vinyl-stage__scene {
  position: relative;
  z-index: 2;
  height: 100%;
  padding: 20px 24px 56px;
  display: grid;
  place-items: center;
}

/* Main album sleeve + sliding disc assembly */
.vinyl-assembly {
  position: relative;
  height: min(68%, 390px);
  aspect-ratio: 1.52 / 1;
  max-width: 92%;
  display: flex;
  align-items: center;
}

/* Optional deck plinth */
.vinyl-plinth {
  position: absolute;
  top: -7%;
  bottom: -7%;
  right: -4%;
  left: 34%;
  border-radius: 16px;
  background: linear-gradient(145deg, #1b1d28, #10121a);
  border: 1px solid rgba(255, 255, 255, 0.1);
  box-shadow: 0 24px 50px rgba(0, 0, 0, 0.55);
  z-index: 1;
}
.vinyl-plinth__rpm {
  position: absolute;
  left: 16px;
  bottom: 12px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: 0.06em;
  color: rgba(244, 246, 251, 0.68);
}
.vinyl-plinth__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--positive, #4ade80);
}

/* Album sleeve — sits left & above the disc */
.vinyl-sleeve {
  position: relative;
  height: 100%;
  aspect-ratio: 0.78 / 1;
  border-radius: 12px;
  overflow: hidden;
  background: #171923;
  border: 1px solid rgba(255, 255, 255, 0.12);
  box-shadow: 0 22px 48px rgba(0, 0, 0, 0.58);
  cursor: pointer;
  z-index: 3;
  flex-shrink: 0;
}
.vinyl-sleeve__art {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  z-index: 1;
}
.vinyl-sleeve__art--fallback {
  display: grid;
  place-items: center;
  color: var(--booth-muted);
}
.vinyl-sleeve__spine {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 8px;
  background: linear-gradient(
    90deg,
    rgba(255, 255, 255, 0.12) 0%,
    rgba(0, 0, 0, 0.42) 45%,
    transparent 100%
  );
  z-index: 2;
  pointer-events: none;
}
.vinyl-sleeve__sheen {
  position: absolute;
  inset: 0;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.18) 0%, transparent 42%, transparent 100%);
  z-index: 3;
  pointer-events: none;
}

/* Disc slides smoothly out from behind the right edge of the sleeve */
.vinyl-disc-slot {
  position: absolute;
  top: 50%;
  left: 16%;
  height: 92%;
  aspect-ratio: 1;
  transform: translate(0, -50%);
  transition: transform 520ms cubic-bezier(0.22, 1, 0.36, 1);
  z-index: 2;
}
.vinyl-assembly.is-open .vinyl-disc-slot {
  transform: translate(26%, -50%);
}
.vinyl-assembly.is-deck .vinyl-disc-slot {
  transform: translate(26%, -50%);
}

.vinyl-disc {
  width: 100%;
  height: 100%;
  border-radius: 50%;
  position: relative;
  overflow: hidden;
  box-shadow: 0 18px 40px rgba(0, 0, 0, 0.65);
  will-change: transform;
  transform-origin: center center;
}
.vinyl-disc__picture {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  opacity: 0.92;
}
.vinyl-disc__grooves {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: repeating-radial-gradient(
    circle at center,
    rgba(255, 255, 255, 0.08) 0 1px,
    rgba(0, 0, 0, 0.28) 1px 4px
  );
  pointer-events: none;
}
.vinyl-disc__sheen {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: conic-gradient(
    from 0deg,
    rgba(255, 255, 255, 0.22),
    transparent 26%,
    transparent 52%,
    rgba(255, 255, 255, 0.16) 72%,
    transparent 100%
  );
  mix-blend-mode: screen;
  pointer-events: none;
}
.vinyl-disc__label {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 36%;
  aspect-ratio: 1;
  border-radius: 50%;
  object-fit: cover;
  border: 2px solid rgba(255, 255, 255, 0.22);
  box-shadow: 0 0 0 4px rgba(10, 11, 16, 0.72);
}
.vinyl-disc__label--color {
  background: conic-gradient(from 0deg, var(--accent), #7c5cff, var(--accent));
}
.vinyl-disc__hole {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 6.5%;
  aspect-ratio: 1;
  border-radius: 50%;
  background: #0a0c12;
  border: 1px solid rgba(255, 255, 255, 0.25);
  z-index: 4;
}

/* 4 Vinyl Styles */
.vinyl-disc__marker {
  position: absolute;
  top: 6%;
  left: 50%;
  transform: translateX(-50%);
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #ffb067;
  box-shadow: 0 0 8px rgba(255, 176, 103, 0.7);
  z-index: 2;
}
.vinyl-disc--classic {
  background: radial-gradient(circle at center, #181a22 0%, #0b0d12 72%);
}
.vinyl-disc--translucent {
  background: conic-gradient(
    from 0deg,
    color-mix(in srgb, var(--accent) 42%, #0b0d14),
    rgba(124, 92, 255, 0.35),
    rgba(11, 13, 20, 0.85),
    color-mix(in srgb, var(--accent) 42%, #0b0d14)
  );
  box-shadow:
    0 18px 40px rgba(0, 0, 0, 0.6),
    0 0 0 1px color-mix(in srgb, var(--accent) 35%, transparent);
}
.vinyl-disc--deck {
  background: radial-gradient(circle at center, #161820 0%, #07080c 74%);
  box-shadow: 0 0 0 2px rgba(255, 255, 255, 0.08);
}
.vinyl-disc--holo .vinyl-disc__grooves {
  opacity: 0.55;
}
.vinyl-disc--holo .vinyl-disc__sheen {
  background: conic-gradient(
    from 0deg,
    rgba(255, 106, 213, 0.55),
    rgba(106, 213, 255, 0.55),
    rgba(255, 213, 106, 0.55),
    rgba(255, 106, 213, 0.55)
  );
  opacity: 0.55;
}

/* Tonearm positioned at top-right of the vinyl disc */
.vinyl-tonearm {
  position: absolute;
  top: -8%;
  right: 2%;
  height: 76%;
  aspect-ratio: 120 / 160;
  transform-origin: 76.6% 15%;
  pointer-events: none;
  z-index: 4;
  will-change: transform;
  opacity: 0.96;
}

/* Bottom controls inside viewport */
.vinyl-controls {
  position: absolute;
  bottom: 12px;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  align-items: center;
  gap: 6px 8px;
  width: max-content;
  max-width: calc(100% - 24px);
  z-index: 5;
}
.vinyl-style-pills {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 2px;
  max-width: 100%;
  padding: 3px;
  border: 1px solid var(--booth-line);
  border-radius: var(--r-pill);
  background: rgba(8, 8, 14, 0.66);
  backdrop-filter: blur(8px);
}
.vinyl-style-pills__btn,
.vinyl-calm-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 11px;
  border: 0;
  border-radius: var(--r-pill);
  background: transparent;
  font-size: 11px;
  font-weight: 500;
  color: var(--booth-muted);
  cursor: pointer;
  white-space: nowrap;
  transition: color var(--dur-1) var(--ease), background var(--dur-1) var(--ease);
}
.vinyl-calm-btn {
  border: 1px solid var(--booth-line);
  background: rgba(8, 8, 14, 0.66);
  backdrop-filter: blur(8px);
}
.vinyl-style-pills__btn.is-active,
.vinyl-calm-btn.is-active {
  background: var(--booth-hover);
  color: var(--booth-text);
  font-weight: 600;
}

@media (prefers-reduced-motion: reduce) {
  .vinyl-disc-slot {
    transition: none;
  }
}
@media (max-width: 640px) {
  .vinyl-stage__scene {
    /* One compact row of controls sits on the bottom edge, leaving the
       rest of the square stage for the sleeve and disc. */
    padding: 8px 12px 46px;
  }
  .vinyl-assembly {
    height: min(90%, 320px);
  }
  /* Smaller disc + moderate slide: the label clears the sleeve while the
     disc's right edge stays inside the stage at every phone width. */
  .vinyl-disc-slot {
    height: 86%;
  }
  .vinyl-assembly.is-open .vinyl-disc-slot,
  .vinyl-assembly.is-deck .vinyl-disc-slot {
    transform: translate(32%, -50%);
  }
  /* Keep the style strip and the spin toggle on one row; on narrow phones
     the strip scrolls inside its pill instead of wrapping into a second row
     that hides the vinyl. */
  .vinyl-controls {
    bottom: 8px;
    flex-direction: row;
    flex-wrap: nowrap;
    gap: 6px;
    max-width: calc(100% - 16px);
  }
  .vinyl-style-pills {
    flex: 0 1 auto;
    min-width: 0;
    border-radius: 14px;
    flex-wrap: nowrap;
    max-width: 100%;
    overflow-x: auto;
    scrollbar-width: none;
  }
  .vinyl-style-pills::-webkit-scrollbar {
    display: none;
  }
  .vinyl-style-pills__btn,
  .vinyl-calm-btn {
    flex: 0 0 auto;
    padding: 4px 8px;
    font-size: 10px;
  }
  .vinyl-calm-btn__label {
    display: none;
  }
  /* Keep the rotated tonearm inside the narrow stage and clear of the
     top-right nav arrow. */
  .vinyl-tonearm {
    top: 6%;
    right: 16%;
    height: 54%;
  }
}
/* Fullscreen/expanded portrait audio: use the full tall stage instead of a
   small square floating in empty space. The sleeve stacks above the vinyl
   disc so both stay large and readable on a phone. */
@media (max-width: 640px) and (orientation: portrait) {
  .vinyl-stage--expanded .vinyl-stage__scene {
    padding: 20px 16px 84px;
  }
  .vinyl-stage--expanded .vinyl-assembly {
    position: relative;
    display: block;
    width: 100%;
    height: min(140cqw, 100%);
    max-width: none;
    aspect-ratio: auto;
  }
  .vinyl-stage--expanded .vinyl-sleeve {
    position: absolute;
    top: 0;
    left: 50%;
    width: min(66cqw, 340px);
    height: auto;
    aspect-ratio: 0.78 / 1;
    transform: translateX(-50%);
  }
  .vinyl-stage--expanded .vinyl-disc-slot {
    top: auto;
    bottom: 0;
    left: 50%;
    width: min(68cqw, 350px);
    height: min(68cqw, 350px);
    transform: translate(-50%, -6%);
  }
  .vinyl-stage--expanded .vinyl-assembly.is-open .vinyl-disc-slot,
  .vinyl-stage--expanded .vinyl-assembly.is-deck .vinyl-disc-slot {
    transform: translate(-50%, 0);
  }
  .vinyl-stage--expanded .vinyl-tonearm {
    top: auto;
    right: 14%;
    bottom: 0;
    height: 36cqw;
  }
  .vinyl-stage--expanded .vinyl-plinth {
    top: 4%;
    right: 2%;
    bottom: 4%;
    left: 2%;
  }
}
/* Short landscape: keep compact controls visible as one row, reserving a
   single strip under the assembly instead of hiding the style selector. */
@media (max-width: 1023px) and (max-height: 620px) and (orientation: landscape) {
  .vinyl-stage__scene {
    padding: 8px 12px 46px;
  }
  .vinyl-assembly {
    height: min(88%, 280px);
  }
  .vinyl-tonearm {
    top: 0;
    right: 4%;
    height: 68%;
  }
  .vinyl-controls {
    bottom: 6px;
    flex-direction: row;
    flex-wrap: nowrap;
    gap: 6px;
    max-width: calc(100% - 16px);
  }
  .vinyl-style-pills {
    flex: 0 1 auto;
    min-width: 0;
    flex-wrap: nowrap;
    max-width: 100%;
    overflow-x: auto;
    scrollbar-width: none;
  }
  .vinyl-style-pills::-webkit-scrollbar {
    display: none;
  }
  .vinyl-style-pills__btn,
  .vinyl-calm-btn {
    flex: 0 0 auto;
    padding: 4px 8px;
    font-size: 10px;
  }
}
</style>
