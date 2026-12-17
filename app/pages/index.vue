<template>
  <section class="home">
    <PageHeader
      kicker="Archive / Home"
      title="Your screenshot vault"
      :description="`${stats.total} cuts across ${stats.anime} series, kept by Haruki and Miyu`"
    >
      <template #actions>
        <NuxtLink to="/upload" class="btn btn--primary">
          <Upload :size="16" />
          Upload screenshots
        </NuxtLink>
      </template>
    </PageHeader>

    <!-- Featured cut: the frame is full-bleed, its caption sits in the scrim -->
    <section v-if="featured" class="hero" :aria-label="`Featured cut: ${featured.title || 'Untitled'}`">
      <img v-if="featured.thumbUrl" :src="featured.thumbUrl" :alt="featured.title || 'Featured cut'" class="hero__img" />
      <div class="hero__scrim" />
      <div class="hero__top">
        <span class="hero__badge"><Play :size="13" fill="currentColor" /> Featured cut</span>
        <span class="slug">{{ cutNo(featured.id) }}</span>
        <span class="slug">{{ episodeNo(featured.episodeId) }}</span>
      </div>
      <div class="hero__content">
        <p class="hero__series">{{ animeName(featured.animeId) }}</p>
        <h2 class="hero__title">{{ featured.title || 'Untitled' }}</h2>
        <p v-if="subtitle(featured)" class="hero__note">{{ subtitle(featured) }}</p>
        <div class="hero__actions">
          <button type="button" class="btn btn--primary" @click="openViewer(featured.id)">
            <Play :size="15" fill="currentColor" />
            Screen this cut
          </button>
          <NuxtLink to="/gallery" class="btn hero__secondary">
            Browse all cuts
            <ArrowUpRight :size="15" />
          </NuxtLink>
        </div>
      </div>
    </section>

    <!-- Tally cards -->
    <div class="stats">
      <article v-for="s in statItems" :key="s.label" class="stat">
        <span class="stat__icon"><component :is="s.icon" :size="18" /></span>
        <span class="stat__value">{{ String(s.value).padStart(2, '0') }}</span>
        <span class="stat__label">{{ s.label }}</span>
        <span class="stat__note">{{ s.note }}</span>
      </article>
    </div>

    <!-- Latest cuts with working pill filters -->
    <section class="block">
      <div class="section-head">
        <h2 class="section-title">Latest cuts</h2>
        <NuxtLink to="/recent" class="section-link">View all <ArrowUpRight :size="13" /></NuxtLink>
      </div>
      <div class="pills" role="group" aria-label="Filter cuts">
        <button
          type="button"
          class="pill"
          :class="{ 'is-active': filter.kind === 'all' }"
          :aria-pressed="filter.kind === 'all'"
          @click="filter = { kind: 'all' }"
        >
          All cuts <span>{{ allScreenshots.length }}</span>
        </button>
        <button
          type="button"
          class="pill"
          :class="{ 'is-active': filter.kind === 'favourites' }"
          :aria-pressed="filter.kind === 'favourites'"
          @click="filter = { kind: 'favourites' }"
        >
          <Heart :size="13" /> Favourites <span>{{ favCount }}</span>
        </button>
        <button
          v-for="a in allAnime"
          :key="a.id"
          type="button"
          class="pill"
          :class="{ 'is-active': filter.kind === 'series' && filter.id === a.id }"
          :aria-pressed="filter.kind === 'series' && filter.id === a.id"
          @click="filter = { kind: 'series', id: a.id }"
        >
          {{ a.title }} <span>{{ a.screenshotCount }}</span>
        </button>
      </div>

      <GalleryGrid
        :items="visibleCuts"
        mode="masonry"
        :selected="emptySelection"
        @open="openViewer"
        @toggle-favourite="handleFav"
      />
    </section>

    <section class="block">
      <div class="section-head">
        <h2 class="section-title">Series boards</h2>
        <NuxtLink to="/anime" class="section-link">Browse library <ArrowUpRight :size="13" /></NuxtLink>
      </div>
      <div class="series-grid">
        <AnimeCard v-for="a in favAnime" :key="a.id" :anime="a" />
      </div>
    </section>

    <section class="block">
      <div class="section-head">
        <h2 class="section-title">Collections</h2>
        <NuxtLink to="/collections" class="section-link">View all <ArrowUpRight :size="13" /></NuxtLink>
      </div>
      <div class="collection-grid">
        <CollectionCard v-for="c in recentCollections" :key="c.id" :collection="c" />
      </div>
    </section>

    <ImageViewer
      v-if="viewerOpen"
      :items="allScreenshots"
      :start-id="viewerStart"
      @close="viewerOpen = false"
      @deleted="onDeleted"
    />
  </section>
</template>

<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { Upload, ArrowUpRight, Play, Images, Library, FolderKanban, Heart } from '@lucide/vue'
import { api } from '~/services/api/client'
import type { Screenshot, Anime, Collection } from '~/services/api/types'
import { cutNo, episodeNo } from '~/utils/catalog'
import ImageViewer from '~/components/viewer/ImageViewer.vue'

const allScreenshots = ref<Screenshot[]>([])
const allAnime = ref<Anime[]>([])
const allCollections = ref<Collection[]>([])
const viewerOpen = ref(false)
const viewerStart = ref('')
const filter = ref<{ kind: 'all' | 'favourites' | 'series'; id?: string }>({ kind: 'all' })
const emptySelection = new Set<string>()

const featured = computed(() => allScreenshots.value[0])
const favAnime = computed(() => allAnime.value.filter((a) => a.favourite).slice(0, 4))
const recentCollections = computed(() => allCollections.value.slice(0, 3))
const favCount = computed(() => allScreenshots.value.filter((s) => s.favourite).length)
const stats = computed(() => ({
  total: allScreenshots.value.length,
  anime: allAnime.value.length,
  collections: allCollections.value.length,
  favourites: favCount.value,
}))
const statItems = computed(() => [
  { label: 'Cuts in the vault', value: stats.value.total, note: 'Screenshots indexed', icon: Images },
  { label: 'Series boards', value: stats.value.anime, note: 'Shows with cuts', icon: Library },
  { label: 'Collections', value: stats.value.collections, note: 'Curated shelves', icon: FolderKanban },
  { label: 'Favourites', value: stats.value.favourites, note: 'Starred cuts', icon: Heart },
])
const visibleCuts = computed(() => {
  const f = filter.value
  if (f.kind === 'favourites') return allScreenshots.value.filter((s) => s.favourite)
  if (f.kind === 'series') return allScreenshots.value.filter((s) => s.animeId === f.id)
  return allScreenshots.value.slice(0, 12)
})

const animeName = (id: string) => allAnime.value.find((a) => a.id === id)?.title ?? ''
const subtitle = (s: Screenshot) => s.notes || s.description || s.sceneTitle || ''
const openViewer = (id: string) => {
  viewerStart.value = id
  viewerOpen.value = true
}
const onDeleted = (id: string) => {
  const removed = allScreenshots.value.find((s) => s.id === id)
  allScreenshots.value = allScreenshots.value.filter((s) => s.id !== id)
  if (removed) {
    const anime = allAnime.value.find((a) => a.id === removed.animeId)
    if (anime) anime.screenshotCount = Math.max(0, anime.screenshotCount - 1)
  }
  if (!allScreenshots.value.length) viewerOpen.value = false
}
const handleFav = async (id: string) => {
  const updated = await api.toggleFavourite(id)
  if (updated) {
    const i = allScreenshots.value.findIndex((s) => s.id === id)
    if (i >= 0) allScreenshots.value[i] = updated
  }
}

onMounted(async () => {
  const [shots, anime, cols] = await Promise.all([
    api.listScreenshots(),
    api.listAnime(),
    api.listCollections(),
  ])
  allScreenshots.value = shots
  allAnime.value = anime
  allCollections.value = cols
})
</script>

<style scoped>
.home {
  display: flex;
  flex-direction: column;
  gap: 28px;
}

/* Full-bleed featured frame */
.hero {
  position: relative;
  min-height: 360px;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--elevated);
}
.hero__img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center 72%;
}
.hero__scrim {
  position: absolute;
  inset: 0;
  background:
    linear-gradient(to top, rgba(5, 7, 14, 0.94) 0%, rgba(5, 7, 14, 0.35) 48%, rgba(5, 7, 14, 0.15) 100%),
    linear-gradient(to right, rgba(5, 7, 14, 0.55), transparent 60%);
}
.hero__top {
  position: absolute;
  top: 16px;
  left: 16px;
  right: 16px;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.hero__badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  border-radius: var(--r-pill);
  background: var(--accent-fill);
  color: var(--accent-ink);
  font-size: 11px;
  font-weight: 700;
}
.hero__content {
  position: relative;
  z-index: 1;
  max-width: 620px;
  padding: 140px 28px 28px;
}
.hero__series {
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--gate-accent);
  margin-bottom: 6px;
}
.hero__title {
  font-family: var(--font-display);
  font-size: clamp(30px, 3.6vw, 46px);
  line-height: 1.05;
  font-weight: 700;
  letter-spacing: -0.03em;
  color: var(--gate-text);
}
.hero__note {
  margin-top: 8px;
  font-size: 14px;
  line-height: 20px;
  color: rgba(246, 248, 255, 0.82);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.hero__actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 18px;
}
.hero__secondary {
  border-color: var(--gate-line);
  background: rgba(246, 248, 255, 0.1);
  color: var(--gate-text);
}
.hero__secondary:hover {
  background: rgba(246, 248, 255, 0.18);
  border-color: var(--gate-text);
}

/* Stat cards */
.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}
.stat {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr);
  grid-template-rows: auto auto;
  column-gap: 12px;
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--elevated);
}
.stat__icon {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  grid-row: span 2;
  border-radius: 11px;
  background: var(--accent-soft);
  color: var(--accent);
}
.stat__value {
  font-family: var(--font-display);
  font-size: 26px;
  line-height: 28px;
  font-weight: 700;
  letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums;
}
.stat__label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.stat__note {
  grid-column: 2;
  font-size: 11px;
  color: var(--text-muted);
}

/* Filter pills */
.pills {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  padding-bottom: 6px;
  margin-bottom: 16px;
  scrollbar-width: none;
}
.pills::-webkit-scrollbar {
  display: none;
}
.pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 34px;
  padding: 0 13px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--elevated);
  color: var(--text-2);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.pill span {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.pill:hover {
  border-color: var(--line-strong);
  color: var(--text);
}
.pill.is-active {
  background: var(--accent-fill);
  border-color: var(--accent-fill);
  color: var(--accent-ink);
}
.pill.is-active span {
  color: rgba(255, 255, 255, 0.78);
}

.block {
  display: flex;
  flex-direction: column;
}
.series-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 16px;
}
.collection-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
  gap: 16px;
}

@media (max-width: 900px) {
  .stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 767px) {
  .home {
    gap: 22px;
  }
  .hero {
    min-height: 420px;
  }
  .hero__content {
    padding: 170px 16px 20px;
  }
  .hero__title {
    font-size: 30px;
  }
  .stats {
    gap: 10px;
  }
  .stat {
    padding: 12px;
    column-gap: 8px;
  }
  .stat__value {
    font-size: 22px;
  }
  .series-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .collection-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
