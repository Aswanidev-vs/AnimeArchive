<template>
  <article class="plate" :class="[`plate--${mode}`, { 'is-selected': selected }]">
    <div class="plate__frame" :style="frameStyle">
      <button
        class="plate__hit"
        type="button"
        :aria-label="`Open ${item.title || 'moment'}`"
        @click="emit('open', item.id)"
      >
        <img
          :src="item.thumbUrl"
          :alt="item.title || 'Anime screenshot'"
          loading="lazy"
          class="plate__img"
        />
      </button>

      <span class="plate__code">{{ catalogNo(item.id) }}</span>

      <button
        class="plate__fav"
        type="button"
        :aria-pressed="item.favourite"
        :aria-label="item.favourite ? 'Remove from favourites' : 'Add to favourites'"
        @click.stop="emit('toggle-favourite', item.id)"
      >
        <Heart :size="14" :fill="item.favourite ? 'currentColor' : 'none'" />
      </button>

      <label class="plate__select" @click.stop>
        <input
          type="checkbox"
          :checked="selected"
          @change="emit('toggle-select', item.id)"
        />
        <span class="sr-only">Select {{ item.title || 'moment' }}</span>
      </label>

      <span v-if="mode === 'compact'" class="plate__overlay-title">
        {{ item.title || 'Untitled' }}
      </span>
    </div>

    <div v-if="mode !== 'compact'" class="plate__meta">
      <div class="plate__row">
        <span class="plate__series">{{ seriesName(item.animeId) }}</span>
        <span class="plate__ep">{{ episodeNo(item.episodeId) }}</span>
      </div>
      <h3 class="plate__title">{{ item.title || 'Untitled' }}</h3>
      <p v-if="mode === 'masonry' && subtitle" class="plate__sub">{{ subtitle }}</p>
      <div v-if="mode === 'masonry' && item.tags.length" class="plate__tags">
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
import { computed } from 'vue'
import { Heart } from '@lucide/vue'
import type { Screenshot } from '~/services/api/types'
import { catalogNo, dimensions, episodeNo, timeAgo } from '~/utils/catalog'
import { useAnimeIndex } from '~/composables/useAnimeIndex'

const props = defineProps<{
  item: Screenshot
  selected: boolean
  mode?: 'masonry' | 'grid' | 'compact'
}>()

const emit = defineEmits<{
  open: [id: string]
  'toggle-select': [id: string]
  'toggle-favourite': [id: string]
}>()

const { seriesName } = useAnimeIndex()

const subtitle = computed(
  () => props.item.notes || props.item.description || props.item.sceneTitle || '',
)
const dims = computed(() => dimensions(props.item.width, props.item.height))

// Reserve the true plate ratio in masonry so lazy images cannot reflow the column
const frameStyle = computed(() => {
  if (props.mode !== 'masonry') return undefined
  const { width, height } = props.item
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
  border-radius: var(--r-2);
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
.plate__img {
  width: 100%;
  display: block;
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
  padding: 2px 6px;
  border-radius: var(--r-1);
  background: rgba(20, 21, 17, 0.72);
  color: #ece7da;
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  letter-spacing: 0.04em;
  font-variant-numeric: tabular-nums;
  pointer-events: none;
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
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: var(--r-2);
  background: rgba(20, 21, 17, 0.62);
  color: #ece7da;
  cursor: pointer;
  opacity: 0;
  transition:
    opacity var(--dur-2) var(--ease),
    background-color var(--dur-2) var(--ease),
    color var(--dur-2) var(--ease);
}
.plate__fav:hover {
  background: rgba(20, 21, 17, 0.85);
}
.plate__fav[aria-pressed='true'] {
  color: var(--accent);
  opacity: 1;
}
.plate:hover .plate__fav,
.plate__fav:focus-visible {
  opacity: 1;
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
  background: rgba(20, 21, 17, 0.62);
  border: 1px solid rgba(255, 255, 255, 0.16);
  opacity: 0;
  transition: opacity var(--dur-2) var(--ease);
}
.plate__select input {
  width: 13px;
  height: 13px;
  accent-color: var(--accent);
  cursor: pointer;
}
.plate:hover .plate__select,
.plate.is-selected .plate__select,
.plate__select:focus-within {
  opacity: 1;
}
.plate__overlay-title {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 1;
  padding: 24px 10px 8px;
  background: linear-gradient(to top, rgba(16, 17, 14, 0.78), transparent);
  color: #f2eee3;
  font-family: var(--font-display);
  font-size: 14px;
  line-height: 18px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  pointer-events: none;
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
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 14px;
  font-variant-numeric: tabular-nums;
}
.plate__series {
  color: var(--text-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.plate__ep {
  color: var(--text-muted);
  flex-shrink: 0;
}
.plate__title {
  font-family: var(--font-display);
  font-size: 18px;
  line-height: 22px;
  font-weight: 500;
  letter-spacing: -0.01em;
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
  text-overflow: ellipsis;
  white-space: nowrap;
}
.plate__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 2px;
}
.plate__foot {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  margin-top: 2px;
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.plate__dims {
  white-space: nowrap;
}

@media (hover: none) {
  .plate__fav,
  .plate__select {
    opacity: 1;
  }
  .plate__fav {
    width: 36px;
    height: 36px;
  }
  .plate__select {
    width: 28px;
    height: 28px;
  }
}
</style>
