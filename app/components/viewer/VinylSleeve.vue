<template>
  <div class="vinyl-stage" :data-style="style">
    <div class="vinyl-backdrop" :style="backdropStyle" aria-hidden="true" />
    <div class="vinyl-vignette" aria-hidden="true" />

    <div class="vinyl-stage__scene">
      <!-- Platter + tonearm, layered behind the sleeve. -->
      <div class="vinyl-deck">
        <div class="vinyl-platter-wrap">
          <div
            ref="discEl"
            class="vinyl-disc"
            :class="`vinyl-disc--${style}`"
            :style="{ transform: `rotate(${angle.toFixed(2)}deg)` }"
            aria-hidden="true"
          >
            <span class="vinyl-disc__grooves" />
            <span class="vinyl-disc__sheen" />
            <img
              v-if="style === 'classic' || style === 'holo'"
              :src="coverSrc"
              alt=""
              class="vinyl-disc__label"
              draggable="false"
            />
            <span v-else class="vinyl-disc__label vinyl-disc__label--color" />
            <span class="vinyl-disc__hole" />
          </div>
          <span class="vinyl-rpm" aria-hidden="true">33⅓</span>
        </div>

        <svg
          class="vinyl-tonearm"
          viewBox="0 0 100 100"
          preserveAspectRatio="xMidYMid meet"
          aria-hidden="true"
          :style="{ transform: `rotate(${tonearmAngle.toFixed(2)}deg)` }"
        >
          <defs>
            <linearGradient id="tonearmGrad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#d9dde8" />
              <stop offset="100%" stop-color="#6b7080" />
            </linearGradient>
          </defs>
          <g transform="translate(84, 18)">
            <rect x="-3" y="0" width="6" height="58" rx="3" fill="url(#tonearmGrad)" />
            <circle cx="0" cy="0" r="9" fill="#2a2d3a" stroke="#8a8fa0" stroke-width="1.5" />
            <rect x="-5" y="54" width="10" height="12" rx="2" fill="#1a1c28" />
          </g>
        </svg>
      </div>

      <!-- Sleeve (cover art) — overlaps the deck; slides left on play to
           reveal the disc spinning behind its right edge. -->
      <div
        class="vinyl-sleeve"
        :class="{ 'is-open': playing }"
        role="button"
        tabindex="0"
        :aria-label="playing ? 'Pause audio' : 'Play audio'"
        @click="togglePlay"
        @keydown.enter.prevent="togglePlay"
        @keydown.space.prevent="togglePlay"
      >
        <span class="vinyl-sleeve__spine" aria-hidden="true" />
        <span class="vinyl-sleeve__sheen" aria-hidden="true" />
        <img
          v-if="coverSrc"
          :src="coverSrc"
          alt=""
          class="vinyl-sleeve__art"
          draggable="false"
        />
        <div v-else class="vinyl-sleeve__art vinyl-sleeve__art--fallback" aria-hidden="true">
          <Music :size="52" />
        </div>
        <div class="vinyl-sleeve__label">
          <span class="vinyl-sleeve__label-title">{{ title }}</span>
          <span class="vinyl-sleeve__label-sub">{{ subtitle }}</span>
        </div>
      </div>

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
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Music } from '@lucide/vue'
import type { Screenshot } from '~/services/api/types'

const props = defineProps<{ item: Screenshot; playing: boolean; playbackRate?: number; progress?: number }>()
const emit = defineEmits<{ togglePlay: [] }>()

const styles = [
  { value: 'classic', label: 'Classic LP' },
  { value: 'translucent', label: 'Translucent' },
  { value: 'deck', label: 'Turntable' },
  { value: 'holo', label: 'Holo' },
] as const
type VinylStyle = (typeof styles)[number]['value']

const style = ref<VinylStyle>('classic')
const angle = ref(0)
const tonearmAngle = ref(-42)
const coverSrc = computed(() => props.item.thumbUrl || '')
const title = computed(() => props.item.title || props.item.sceneTitle || 'Untitled')
const subtitle = computed(() => props.item.uploadedByName || '')
const backdropStyle = computed(() => (coverSrc.value ? { backgroundImage: `url(${coverSrc.value})` } : {}))

const calmMotion = ref(false)
let raf = 0
let lastTs = 0
let velocity = 0
let tonearmProgress = 0
let tonearmTarget = 0

const togglePlay = () => emit('togglePlay')

function frame(ts: number) {
  if (!lastTs) lastTs = ts
  const dt = Math.min(0.05, (ts - lastTs) / 1000)
  lastTs = ts

  const reduce =
    calmMotion.value ||
    (import.meta.client && window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const rate = props.playbackRate ?? 1
  const targetVelocity = props.playing && !reduce ? 58 * rate : 0
  const inertia = 2.4
  velocity += (targetVelocity - velocity) * Math.min(1, dt * inertia)
  angle.value = (angle.value + velocity * dt) % 360

  tonearmTarget = props.playing ? -18 + (props.progress ?? 0) * 14 : -42
  tonearmProgress += (tonearmTarget - tonearmProgress) * Math.min(1, dt * 4)
  tonearmAngle.value += (tonearmProgress - tonearmAngle.value) * Math.min(1, dt * 4)

  raf = requestAnimationFrame(frame)
}

watch(
  () => props.playing,
  () => {
    lastTs = 0
  },
)

onBeforeUnmount(() => {
  if (raf) cancelAnimationFrame(raf)
})

if (import.meta.client) {
  raf = requestAnimationFrame(frame)
}
</script>

<style scoped>
.vinyl-stage {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  border-radius: var(--radius-plate);
  isolation: isolate;
}
.vinyl-backdrop {
  position: absolute;
  inset: -10%;
  background-size: cover;
  background-position: center;
  filter: blur(48px) saturate(1.35) brightness(0.42);
  transform: scale(1.15);
  z-index: 0;
}
.vinyl-vignette {
  position: absolute;
  inset: 0;
  background:
    radial-gradient(ellipse at center, transparent 30%, rgba(0, 0, 0, 0.55) 100%),
    linear-gradient(to bottom, transparent 60%, rgba(0, 0, 0, 0.7) 100%);
  z-index: 1;
}
.vinyl-stage__scene {
  position: relative;
  z-index: 2;
  height: 100%;
  padding: 24px 24px 60px;
  display: grid;
  place-items: center;
}
.vinyl-deck {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: min(34vh, 40%);
  aspect-ratio: 1;
  display: grid;
  place-items: center;
  z-index: 2;
}
.vinyl-sleeve {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: min(34vh, 40%);
  aspect-ratio: 1;
  border-radius: 14px;
  overflow: hidden;
  background: #1a1c26;
  border: 1px solid rgba(255, 255, 255, 0.12);
  box-shadow:
    0 18px 40px rgba(0, 0, 0, 0.55),
    inset 0 0 0 1px rgba(255, 255, 255, 0.04);
  cursor: pointer;
  transition: transform 420ms cubic-bezier(0.22, 1, 0.36, 1);
  will-change: transform;
  z-index: 4;
}
.vinyl-sleeve.is-open {
  transform: translate(-56%, -50%);
}
.vinyl-sleeve__spine {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 6px;
  background: linear-gradient(90deg, rgba(0, 0, 0, 0.55), transparent);
  z-index: 2;
}
.vinyl-sleeve__sheen {
  position: absolute;
  inset: 0;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.18) 0%, transparent 45%, transparent 100%);
  z-index: 3;
  pointer-events: none;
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
.vinyl-sleeve__label {
  position: absolute;
  left: 10px;
  right: 10px;
  bottom: 10px;
  z-index: 4;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 8px;
  border-radius: 8px;
  background: rgba(8, 8, 14, 0.62);
  backdrop-filter: blur(6px);
}
.vinyl-sleeve__label-title {
  font-size: 12px;
  font-weight: 600;
  color: #fff;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.vinyl-sleeve__label-sub {
  font-size: 10px;
  color: rgba(255, 255, 255, 0.7);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.vinyl-disc {
  width: 88%;
  aspect-ratio: 1;
  border-radius: 50%;
  position: relative;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.6);
  will-change: transform;
  transform-origin: center center;
}
.vinyl-disc__grooves {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background:
    repeating-radial-gradient(circle at center, rgba(255, 255, 255, 0.04) 0 1px, transparent 1px 6px);
}
.vinyl-disc__sheen {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: conic-gradient(from 0deg, rgba(255, 255, 255, 0.18), transparent 30%, transparent 70%, rgba(255, 255, 255, 0.12));
  mix-blend-mode: screen;
  pointer-events: none;
}
.vinyl-disc__label {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 34%;
  aspect-ratio: 1;
  border-radius: 50%;
  object-fit: cover;
  border: 2px solid rgba(255, 255, 255, 0.18);
}
.vinyl-disc__label--color {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 34%;
  aspect-ratio: 1;
  border-radius: 50%;
  background: conic-gradient(from 0deg, var(--accent), #7c5cff, var(--accent));
  box-shadow: 0 0 18px color-mix(in srgb, var(--accent) 40%, transparent);
}
.vinyl-disc__hole {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 4%;
  aspect-ratio: 1;
  border-radius: 50%;
  background: #0b0d14;
  border: 1px solid rgba(255, 255, 255, 0.25);
}
.vinyl-disc--classic {
  background: radial-gradient(circle at center, #1a1c26 0%, #0b0d14 70%);
}
.vinyl-disc--translucent {
  background: radial-gradient(circle at center, rgba(124, 92, 255, 0.35), rgba(11, 13, 20, 0.9));
  box-shadow: 0 0 24px color-mix(in srgb, var(--accent) 35%, transparent);
}
.vinyl-disc--deck {
  background: radial-gradient(circle at center, #1a1c26 0%, #05060a 70%);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.06);
}
.vinyl-disc--holo {
  background: conic-gradient(from 0deg, rgba(255, 255, 255, 0.08), rgba(124, 92, 255, 0.12), rgba(255, 255, 255, 0.08));
}
.vinyl-disc--holo .vinyl-disc__sheen {
  mix-blend-mode: screen;
  background: conic-gradient(from 0deg, #ff6ad5, #6ad5ff, #ffd56a, #ff6ad5);
  opacity: 0.35;
}
.vinyl-rpm {
  position: absolute;
  right: 6px;
  bottom: 6px;
  font-size: 9px;
  font-family: var(--font-mono);
  color: var(--booth-muted);
  letter-spacing: 0.05em;
}
.vinyl-tonearm {
  position: absolute;
  top: 0;
  right: -6%;
  width: 40%;
  height: 100%;
  transform-origin: 84% 18%;
  transition: transform 420ms cubic-bezier(0.22, 1, 0.36, 1);
  pointer-events: none;
  z-index: 3;
}
.vinyl-style-pills {
  position: absolute;
  bottom: 14px;
  left: 50%;
  transform: translateX(-50%);
  display: inline-flex;
  gap: 4px;
  padding: 4px;
  border: 1px solid var(--booth-line);
  border-radius: var(--r-pill);
  background: rgba(8, 8, 14, 0.6);
  backdrop-filter: blur(8px);
  z-index: 5;
}
.vinyl-style-pills__btn {
  padding: 5px 12px;
  border: 0;
  border-radius: var(--r-pill);
  background: transparent;
  font-size: 11px;
  font-weight: 500;
  color: var(--booth-muted);
  cursor: pointer;
  transition: color var(--dur-1) var(--ease), background var(--dur-1) var(--ease);
}
.vinyl-style-pills__btn.is-active {
  background: var(--booth-hover);
  color: var(--booth-text);
  font-weight: 600;
}
@media (prefers-reduced-motion: reduce) {
  .vinyl-sleeve,
  .vinyl-tonearm {
    transition: none;
  }
  .vinyl-disc {
    animation: none;
  }
}
</style>
