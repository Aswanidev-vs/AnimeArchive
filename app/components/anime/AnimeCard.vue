<template>
  <NuxtLink :to="`/anime/${anime.id}`" class="series">
    <div class="series__cover">
      <img v-if="coverUrl" :src="coverUrl" :alt="anime.title" loading="lazy" decoding="async" />
      <div v-else class="series__cover-empty" aria-hidden="true"><Images :size="26" /></div>
      <span class="series__code slug">{{ animeNo(anime.id) }}</span>
      <span v-if="anime.favourite" class="series__fav" aria-label="Favourite">
        <Heart :size="12" fill="currentColor" />
      </span>
    </div>
    <div class="series__meta">
      <h3 class="series__title">{{ anime.title }}</h3>
      <p v-if="anime.altTitle" class="series__alt">{{ anime.altTitle }}</p>
      <div class="series__counts">
        <span>{{ anime.screenshotCount }} cuts</span>
        <span>{{ anime.episodeCount }} episodes</span>
      </div>
    </div>
  </NuxtLink>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Heart, Images } from '@lucide/vue'
import { resolveAnimeCover } from '~/services/anilist'
import type { Anime } from '~/services/api/types'
import { animeNo } from '~/utils/catalog'

const props = defineProps<{ anime: Anime }>()
const fallbackCover = ref('')
let requestId = 0

const loadFallbackCover = async () => {
  if (props.anime.coverUrl) {
    fallbackCover.value = ''
    return
  }
  const current = ++requestId
  const url = await resolveAnimeCover(props.anime.title, props.anime.altTitle)
  if (current === requestId) fallbackCover.value = url
}

watch(
  () => [props.anime.coverUrl, props.anime.title, props.anime.altTitle],
  loadFallbackCover,
  { immediate: true },
)

const coverUrl = computed(() => props.anime.coverUrl || fallbackCover.value)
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
  border-radius: var(--radius-plate);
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
.series__cover-empty {
  display: grid;
  place-items: center;
  width: 100%;
  height: 100%;
  color: var(--text-muted);
}
.series__code {
  position: absolute;
  top: 8px;
  left: 8px;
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
  background: var(--gate-bg);
  color: var(--gate-accent);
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
  font-weight: 600;
  letter-spacing: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.series__alt {
  font-size: 11px;
  font-weight: 500;
  line-height: 14px;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.series__counts {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  margin-top: 4px;
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 14px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
/* Two counts plus a long title must never widen the card. */
.series__counts span {
  white-space: nowrap;
}
</style>
