<template>
  <div v-if="anime" class="detail">
    <div class="detail__hero">
      <div class="detail__cover">
        <img v-if="anime.coverUrl" :src="anime.coverUrl" :alt="anime.title" />
        <div v-else class="detail__cover-empty" aria-hidden="true"><Images :size="30" /></div>
        <span class="detail__code slug">{{ animeNo(anime.id) }}</span>
      </div>
      <div class="detail__lead">
        <p class="page-kicker">Index / Anime</p>
        <h1 class="page-title">{{ anime.title }}</h1>
        <p v-if="anime.altTitle" class="detail__alt">{{ anime.altTitle }}</p>
        <p v-if="anime.description" class="detail__desc">{{ anime.description }}</p>
        <div class="detail__stats">
          <span><b>{{ anime.screenshotCount }}</b> cuts</span>
          <span><b>{{ anime.episodeCount }}</b> episodes</span>
          <span v-if="anime.favourite" class="detail__fav">
            <Heart :size="12" fill="currentColor" /> Favourite
          </span>
        </div>
      </div>
    </div>

    <div class="reels">
      <span class="reels__label">Reels</span>
      <div class="reels__list" role="group" aria-label="Filter by episode">
        <button class="reel" type="button" :class="{ 'is-on': !activeEpisode }" :aria-pressed="!activeEpisode" @click="activeEpisode = null">
          All
        </button>
        <button
          v-for="e in episodes"
          :key="e.id"
          class="reel"
          type="button"
          :class="{ 'is-on': activeEpisode === e.id }"
          :aria-pressed="activeEpisode === e.id"
          @click="activeEpisode = e.id"
        >
          <span class="reel__no">E{{ String(e.number).padStart(2, '0') }}</span>
          <span v-if="e.title" class="reel__title">{{ e.title }}</span>
        </button>
      </div>
    </div>

    <div class="section-head">
      <h2 class="section-title">Cuts in this series</h2>
      <span class="code">{{ filteredShots.length }} shown</span>
    </div>

    <GalleryGrid
      :items="filteredShots"
      :loading="loading"
      mode="masonry"
      :selected="new Set()"
      @open="openViewer"
    />
    <ImageViewer
      v-if="viewerOpen"
      :items="filteredShots"
      :start-id="viewerStart"
      @close="viewerOpen = false"
    />
  </div>

  <div v-else-if="!loading" class="missing">
    <EmptyState title="Series not found" description="This entry is not in the index.">
      <NuxtLink to="/anime" class="btn btn--sm">Back to the library</NuxtLink>
    </EmptyState>
  </div>

  <div v-else class="detail-loading">
    <LoadingSkeleton aspect-ratio="3 / 1" />
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { useRoute } from 'vue-router'
import { Heart, Images } from '@lucide/vue'
import {
  useAnimeDetailQuery,
  useEpisodesQuery,
  useScreenshotsQuery,
} from '~/services/api/queries'
import type { Anime, Screenshot, Episode } from '~/services/api/types'
import { animeNo } from '~/utils/catalog'

const route = useRoute()
const animeId = computed(() => String(route.params.id))
const { data: animeData, isPending: animePending } = useAnimeDetailQuery(animeId)
const { data: episodesData } = useEpisodesQuery(animeId)
const { data: shotsData, isPending: shotsPending } = useScreenshotsQuery(
  computed(() => ({ animeId: animeId.value })),
)
const anime = computed<Anime | null>(() => animeData.value ?? null)
const episodes = computed<Episode[]>(() => episodesData.value ?? [])
const shots = computed<Screenshot[]>(() => shotsData.value ?? [])
const loading = computed(() => animePending.value || shotsPending.value)
const viewerOpen = ref(false)
const viewerStart = ref('')
const activeEpisode = ref<string | null>(null)

const filteredShots = computed(() =>
  activeEpisode.value ? shots.value.filter((s) => s.episodeId === activeEpisode.value) : shots.value,
)
const openViewer = (id: string) => {
  viewerStart.value = id
  viewerOpen.value = true
}
</script>

<style scoped>
.detail {
  display: flex;
  flex-direction: column;
  gap: 24px;
}
.detail__hero {
  display: grid;
  grid-template-columns: 200px minmax(0, 1fr);
  gap: 28px;
  align-items: start;
  padding-bottom: 24px;
  border-bottom: 1px solid var(--line);
}
.detail__cover {
  position: relative;
  border: 1px solid var(--line);
  border-radius: var(--radius-plate);
  overflow: hidden;
  background: var(--elevated);
}
.detail__cover img {
  width: 100%;
  aspect-ratio: 2 / 3;
  object-fit: cover;
}
.detail__cover-empty {
  display: grid;
  place-items: center;
  width: 100%;
  aspect-ratio: 2 / 3;
  color: var(--text-muted);
}
.detail__code {
  position: absolute;
  top: 8px;
  left: 8px;
}
.detail__lead {
  min-width: 0;
}
.detail__alt {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
  margin-top: 4px;
}
.detail__desc {
  color: var(--text-2);
  font-size: 14px;
  line-height: 22px;
  max-width: 60ch;
  margin-top: 12px;
}
.detail__stats {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin-top: 16px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
}
.detail__stats b {
  font-family: var(--font-mono);
  font-weight: 500;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
}
.detail__fav {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--accent);
}
.reels {
  display: flex;
  align-items: baseline;
  gap: 12px;
  flex-wrap: wrap;
}
.reels__label {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
}
.reels__list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.reel {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  background: transparent;
  color: var(--text-2);
  font-size: 12px;
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.reel:hover {
  background: var(--elevated);
  color: var(--text);
}
.reel.is-on {
  background: var(--elevated);
  border-color: var(--line-strong);
  color: var(--text);
}
.reel__no {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
}
.reel.is-on .reel__no {
  color: var(--accent);
}
.missing,
.detail-loading {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
/* Tablet: a 200px cover beside the lead leaves too narrow a text column. */
@media (max-width: 1023px) {
  .detail__hero {
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;
  }
}
@media (max-width: 767px) {
  .detail__cover {
    max-width: 160px;
  }
}
</style>
