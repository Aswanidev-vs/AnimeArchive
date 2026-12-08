<template>
  <NuxtLink :to="`/anime/${anime.id}`" class="series">
    <div class="series__cover">
      <img :src="anime.coverUrl" :alt="anime.title" loading="lazy" />
      <span class="series__code">{{ animeNo(anime.id) }}</span>
      <span v-if="anime.favourite" class="series__fav" aria-label="Favourite">
        <Heart :size="12" fill="currentColor" />
      </span>
    </div>
    <div class="series__meta">
      <h3 class="series__title">{{ anime.title }}</h3>
      <p v-if="anime.altTitle" class="series__alt">{{ anime.altTitle }}</p>
      <div class="series__counts">
        <span>{{ anime.screenshotCount }} frames</span>
        <span>{{ anime.episodeCount }} episodes</span>
      </div>
    </div>
  </NuxtLink>
</template>

<script setup lang="ts">
import { Heart } from '@lucide/vue'
import type { Anime } from '~/services/api/types'
import { animeNo } from '~/utils/catalog'

defineProps<{ anime: Anime }>()
</script>

<style scoped>
.series {
  display: block;
  min-width: 0;
}
.series__cover {
  position: relative;
  overflow: hidden;
  aspect-ratio: 2 / 3;
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  background: var(--elevated);
  transition: border-color var(--dur-2) var(--ease);
}
.series:hover .series__cover {
  border-color: var(--line-strong);
}
.series__cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.series__code {
  position: absolute;
  top: 8px;
  left: 8px;
  padding: 2px 6px;
  border-radius: var(--r-1);
  background: rgba(20, 21, 17, 0.72);
  color: #ece7da;
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  letter-spacing: 0.04em;
}
.series__fav {
  position: absolute;
  right: 8px;
  bottom: 8px;
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: var(--r-pill);
  background: rgba(20, 21, 17, 0.72);
  color: var(--accent);
}
.series__meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 2px 0;
}
.series__title {
  font-family: var(--font-display);
  font-size: 18px;
  line-height: 22px;
  font-weight: 500;
  letter-spacing: -0.01em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.series__alt {
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.series__counts {
  display: flex;
  gap: 12px;
  margin-top: 4px;
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
</style>
