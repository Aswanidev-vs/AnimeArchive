<template>
  <section class="home">
    <PageHeader
      kicker="Archive / Home"
      title="Your screenshot vault"
      :description="`${stats.total} screenshots and ${stats.multimedia} media across ${stats.anime} series, kept by Haruki and Miyu`"
    >
      <template #actions>
        <NuxtLink v-if="isSignedIn" to="/upload" class="btn btn--primary">
          <Upload :size="16" />
          Upload
        </NuxtLink>
        <NuxtLink v-else to="/settings" class="btn btn--primary">
          Sign in to curate
        </NuxtLink>
      </template>
    </PageHeader>

    <!-- Any failed query makes the tallies lie, so report it once and retry all -->
    <section v-if="failed" class="state-panel" aria-live="polite">
      <EmptyState
        tone="error"
        title="The vault did not answer"
        description="The archive API could not be reached, so the counts below would be wrong. Your cuts are safe — try again in a moment."
      >
        <button type="button" class="btn btn--sm" @click="retryAll">
          <RefreshCw :size="14" />
          Try again
        </button>
      </EmptyState>
    </section>

    <template v-else>
    <!-- Featured cut: the frame is full-bleed, its caption sits in the scrim -->
    <section v-if="featured" class="hero" :aria-label="`Featured ${featuredNoun}: ${featured.title || 'Untitled'}`">
      <img v-if="featured.thumbUrl" :src="featured.thumbUrl" :alt="featured.title || 'Featured cut'" class="hero__img" fetchpriority="high" />
      <div class="hero__scrim" />
      <div class="hero__top">
        <span class="hero__badge"><Play :size="13" fill="currentColor" /> Featured {{ featuredNoun }}</span>
        <span class="slug">{{ mediaNo(featured) }}</span>
        <span class="slug">{{ frameEpisodeLabel(featured) }}</span>
      </div>
      <div class="hero__content">
        <p class="hero__series">{{ animeName(featured.animeId) }}</p>
        <h2 class="hero__title">{{ featured.title || 'Untitled' }}</h2>
        <p v-if="subtitle(featured)" class="hero__note">{{ subtitle(featured) }}</p>
        <div class="hero__actions">
          <button type="button" class="btn btn--primary" @click="openViewer(featured.id)">
            <Play :size="15" fill="currentColor" />
            {{ featuredAction }}
          </button>
          <NuxtLink to="/gallery" class="btn hero__secondary">
            Browse all {{ featuredNounPlural }}
            <ArrowUpRight :size="15" />
          </NuxtLink>
        </div>
      </div>
    </section>

    <!-- Tally cards -->
    <div class="stats-shell">
      <div class="stats">
        <article v-for="s in statItems" :key="s.label" class="stat">
          <span class="stat__icon"><component :is="s.icon" :size="18" /></span>
          <span class="stat__value">{{ String(s.value).padStart(2, '0') }}</span>
          <span class="stat__label">{{ s.label }}</span>
          <span class="stat__note">{{ s.note }}</span>
        </article>
      </div>
    </div>

    <!-- Latest media with working pill filters -->
    <section class="block">
      <div class="section-head">
        <h2 class="section-title">Latest</h2>
        <NuxtLink to="/recent" class="section-link">View all <ArrowUpRight :size="13" /></NuxtLink>
      </div>
      <div
        ref="pillsEl"
        class="pills"
        :class="{ 'is-dragging': pillsDragging }"
        role="group"
        aria-label="Filter cuts"
      >
        <button
          type="button"
          class="pill"
          :class="{ 'is-active': filter.kind === 'all' }"
          :aria-pressed="filter.kind === 'all'"
          @click="filter = { kind: 'all' }"
        >
          <span class="pill__label">All</span>
          <span class="pill__count">{{ allScreenshots.length }}</span>
        </button>
        <button
          type="button"
          class="pill"
          :class="{ 'is-active': filter.kind === 'cuts' }"
          :aria-pressed="filter.kind === 'cuts'"
          @click="filter = { kind: 'cuts' }"
        >
          <span class="pill__label">Cuts</span>
          <span class="pill__count">{{ screenshotCount }}</span>
        </button>
        <button
          type="button"
          class="pill"
          :class="{ 'is-active': filter.kind === 'vid' }"
          :aria-pressed="filter.kind === 'vid'"
          @click="filter = { kind: 'vid' }"
        >
          <span class="pill__label">Vid</span>
          <span class="pill__count">{{ videoCount }}</span>
        </button>
        <button
          type="button"
          class="pill"
          :class="{ 'is-active': filter.kind === 'aud' }"
          :aria-pressed="filter.kind === 'aud'"
          @click="filter = { kind: 'aud' }"
        >
          <span class="pill__label">Aud</span>
          <span class="pill__count">{{ audioCount }}</span>
        </button>
        <button
          type="button"
          class="pill"
          :class="{ 'is-active': filter.kind === 'favourites' }"
          :aria-pressed="filter.kind === 'favourites'"
          @click="filter = { kind: 'favourites' }"
        >
          <Heart :size="13" />
          <span class="pill__label">Favourites</span>
          <span class="pill__count">{{ favCount }}</span>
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
          <span class="pill__label">{{ a.title }}</span>
          <span class="pill__count">{{ a.screenshotCount }}</span>
        </button>
      </div>

      <GalleryGrid
        :items="visibleCuts"
        :loading="screenshotsPending"
        mode="masonry"
        :selected="emptySelection"
        :selectable="false"
        :editable="isSignedIn"
        :empty-title="emptyTitle"
        :empty-description="emptyDescription"
        @open="openViewer"
        @toggle-favourite="handleFav"
      />
    </section>

    <section class="block">
      <div class="section-head">
        <h2 class="section-title">Series boards</h2>
        <NuxtLink to="/anime" class="section-link">Browse library <ArrowUpRight :size="13" /></NuxtLink>
      </div>
      <div v-if="favAnime.length" class="grid-shell">
        <div class="series-grid">
          <AnimeCard v-for="a in favAnime" :key="a.id" :anime="a" />
        </div>
      </div>
      <p v-else class="block__note">
        No series starred yet —
        <NuxtLink to="/anime" class="section-link">browse the library</NuxtLink>
        to see every board.
      </p>
    </section>

    <section class="block">
      <div class="section-head">
        <h2 class="section-title">Collections</h2>
        <NuxtLink to="/collections" class="section-link">View all <ArrowUpRight :size="13" /></NuxtLink>
      </div>
      <div v-if="recentCollections.length" class="grid-shell">
        <div class="collection-grid">
          <CollectionCard v-for="c in recentCollections" :key="c.id" :collection="c" />
        </div>
      </div>
      <p v-else class="block__note">
        No shelves yet —
        <NuxtLink to="/collections" class="section-link">start a collection</NuxtLink>
        to group cuts by mood.
      </p>
    </section>
    </template>

    <ImageViewer
      v-if="viewerOpen"
      :items="viewerItems"
      :start-id="viewerStart"
      @close="viewerOpen = false"
    />
  </section>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { Upload, ArrowUpRight, Play, Images, Library, FolderKanban, Heart, RefreshCw, Film } from '@lucide/vue'
import { api } from '~/services/api/client'
import { queryKeys, useAnimeQuery, useCollectionsQuery, useScreenshotsQuery } from '~/services/api/queries'
import type { Screenshot, Collection } from '~/services/api/types'
import { frameEpisodeLabel, mediaNo } from '~/utils/catalog'
import { formatDescription } from '~/utils/description'
import ImageViewer from '~/components/viewer/ImageViewer.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'
import { useAuth } from '~/composables/useAuth'

const queryClient = useQueryClient()
const { isSignedIn } = useAuth()
const {
  data: screenshotsData,
  isPending: screenshotsPending,
  isError: screenshotsError,
  refetch: refetchScreenshots,
} = useScreenshotsQuery()
const { data: animeData, isError: animeError, refetch: refetchAnime } = useAnimeQuery()
const {
  data: collectionsData,
  isError: collectionsError,
  refetch: refetchCollections,
} = useCollectionsQuery()
// One failed query makes the tallies lie, so the whole summary reports it once.
const failed = computed(
  () => screenshotsError.value || animeError.value || collectionsError.value,
)
const retryAll = async () => {
  await Promise.all([refetchScreenshots(), refetchAnime(), refetchCollections()])
}
const allScreenshots = computed<Screenshot[]>(() => screenshotsData.value ?? [])
const allAnime = computed(() => animeData.value ?? [])
const allCollections = computed<Collection[]>(() => collectionsData.value ?? [])
const viewerOpen = ref(false)
const viewerStart = ref('')
const viewerItems = ref<Screenshot[]>([])
const filter = ref<{ kind: 'all' | 'cuts' | 'vid' | 'aud' | 'favourites' | 'series'; id?: string }>({ kind: 'all' })
const emptySelection = new Set<string>()

const featured = computed(() => allScreenshots.value[0])
const favAnime = computed(() => allAnime.value.filter((a) => a.favourite).slice(0, 4))
const recentCollections = computed(() => allCollections.value.slice(0, 3))
const favCount = computed(() => allScreenshots.value.filter((s) => s.favourite).length)
const screenshotCount = computed(() =>
  allScreenshots.value.filter((s) => {
    const m = s.mimeType || ''
    return !m.startsWith('video/') && !m.startsWith('audio/')
  }).length,
)
const videoCount = computed(() => allScreenshots.value.filter((s) => (s.mimeType || '').startsWith('video/')).length)
const audioCount = computed(() => allScreenshots.value.filter((s) => (s.mimeType || '').startsWith('audio/')).length)
const multimediaCount = computed(() => videoCount.value + audioCount.value)
const featuredIsVideo = computed(() => (featured.value?.mimeType || '').startsWith('video/'))
const featuredIsAudio = computed(() => (featured.value?.mimeType || '').startsWith('audio/'))
const featuredNoun = computed(() => (featuredIsVideo.value ? 'clip' : featuredIsAudio.value ? 'track' : 'cut'))
const featuredNounPlural = computed(() => (featuredIsVideo.value ? 'clips' : featuredIsAudio.value ? 'tracks' : 'cuts'))
const featuredAction = computed(() =>
  featuredIsVideo.value ? 'Play this clip' : featuredIsAudio.value ? 'Play this track' : 'Screen this cut',
)
const stats = computed(() => ({
  total: screenshotCount.value,
  multimedia: multimediaCount.value,
  anime: allAnime.value.length,
  collections: allCollections.value.length,
  favourites: favCount.value,
}))
const statItems = computed(() => [
  { label: 'Cuts in the vault', value: stats.value.total, note: 'Screenshots indexed', icon: Images },
  { label: 'Multimedia', value: stats.value.multimedia, note: `${videoCount.value} videos · ${audioCount.value} audio`, icon: Film },
  { label: 'Series boards', value: stats.value.anime, note: 'Shows with cuts', icon: Library },
  { label: 'Collections', value: stats.value.collections, note: 'Curated shelves', icon: FolderKanban },
  { label: 'Favourites', value: stats.value.favourites, note: 'Starred cuts', icon: Heart },
])
const visibleCuts = computed(() => {
  const f = filter.value
  if (f.kind === 'favourites') return allScreenshots.value.filter((s) => s.favourite)
  if (f.kind === 'series') return allScreenshots.value.filter((s) => s.animeId === f.id)
  if (f.kind === 'cuts') {
    return allScreenshots.value
      .filter((s) => {
        const m = s.mimeType || ''
        return !m.startsWith('video/') && !m.startsWith('audio/')
      })
      .slice(0, 12)
  }
  if (f.kind === 'vid') {
    return allScreenshots.value.filter((s) => (s.mimeType || '').startsWith('video/')).slice(0, 12)
  }
  if (f.kind === 'aud') {
    return allScreenshots.value.filter((s) => (s.mimeType || '').startsWith('audio/')).slice(0, 12)
  }
  return allScreenshots.value.slice(0, 12)
})

const emptyTitle = computed(() => {
  switch (filter.value.kind) {
    case 'cuts':
      return 'No cuts yet'
    case 'vid':
      return 'No videos yet'
    case 'aud':
      return 'No audio yet'
    case 'favourites':
      return 'No favourites yet'
    case 'series':
      return 'No cuts in this series yet'
    default:
      return 'No cuts yet'
  }
})
const emptyDescription = computed(() => {
  switch (filter.value.kind) {
    case 'cuts':
      return 'Upload a screenshot and it will show up here.'
    case 'vid':
      return 'Upload a clip and it will show up here with its poster frame.'
    case 'aud':
      return 'Upload a track and it will show up here.'
    case 'favourites':
      return 'Star a cut and it will show up here.'
    case 'series':
      return 'Upload a cut for this series and it will show up here.'
    default:
      return 'Upload a screenshot and it will be filed here as a cut.'
  }
})

const animeName = (id: string) => allAnime.value.find((a) => a.id === id)?.title ?? ''
const subtitle = (s: Screenshot) => {
  const text = s.notes || s.description
  return text ? formatDescription(text) : s.sceneTitle || ''
}
const openViewer = (id: string, items: Screenshot[] = visibleCuts.value) => {
  viewerItems.value = items.some((s) => s.id === id) ? items : allScreenshots.value
  viewerStart.value = id
  viewerOpen.value = true
}
const handleFav = async (id: string) => {
  if (!isSignedIn.value) return
  await api.toggleFavourite(id)
  await queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
}

// Mouse wheels only emit vertical deltas, so the hidden-scrollbar pill strip
// would be unreachable without a trackpad. Translate vertical wheel movement
// over the strip into horizontal scrolling, while letting the page scroll
// normally when the strip is already at either end.
const pillsEl = ref<HTMLElement | null>(null)
const pillsDragging = ref(false)
let pillsNode: HTMLElement | null = null
let pillsDragPointerId: number | null = null
let pillsDragStartX = 0
let pillsDragStartScroll = 0
let pillsDragMoved = false
let suppressPillsClick = false
const PILLS_DRAG_THRESHOLD = 5

const onPillsWheel = (e: WheelEvent) => {
  const el = pillsEl.value
  if (!el || e.ctrlKey) return
  const maxScroll = el.scrollWidth - el.clientWidth
  if (maxScroll <= 0) return
  // Horizontal gestures (trackpad) already scroll natively via overflow-x.
  if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return
  const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? el.clientWidth : 1
  const delta = e.deltaY * unit
  if (!delta) return
  const atStart = el.scrollLeft <= 0
  const atEnd = el.scrollLeft >= maxScroll - 1
  if ((delta < 0 && atStart) || (delta > 0 && atEnd)) return
  e.preventDefault()
  el.scrollLeft = Math.max(0, Math.min(maxScroll, el.scrollLeft + delta))
}

const onPillsPointerMove = (e: PointerEvent) => {
  if (e.pointerId !== pillsDragPointerId) return
  const el = pillsEl.value
  if (!el) return
  const dx = e.clientX - pillsDragStartX
  if (!pillsDragMoved) {
    if (Math.abs(dx) < PILLS_DRAG_THRESHOLD) return
    pillsDragMoved = true
    pillsDragging.value = true
    try {
      el.setPointerCapture(e.pointerId)
    } catch {
      /* pointer may already be gone */
    }
  }
  e.preventDefault()
  const maxScroll = el.scrollWidth - el.clientWidth
  el.scrollLeft = Math.max(0, Math.min(maxScroll, pillsDragStartScroll - dx))
}

const endPillsDrag = (e: PointerEvent) => {
  if (e.pointerId !== pillsDragPointerId) return
  const el = pillsEl.value
  if (pillsDragMoved) {
    suppressPillsClick = true
    window.setTimeout(() => {
      suppressPillsClick = false
    }, 0)
    try {
      el?.releasePointerCapture(pillsDragPointerId)
    } catch {
      /* pointer capture may already be released */
    }
  }
  pillsDragPointerId = null
  pillsDragMoved = false
  pillsDragging.value = false
  window.removeEventListener('pointermove', onPillsPointerMove)
  window.removeEventListener('pointerup', endPillsDrag)
  window.removeEventListener('pointercancel', endPillsDrag)
}

const onPillsPointerDown = (e: PointerEvent) => {
  const el = pillsEl.value
  if (!el || e.pointerType === 'touch' || e.button !== 0) return
  if (el.scrollWidth <= el.clientWidth) return
  pillsDragPointerId = e.pointerId
  pillsDragStartX = e.clientX
  pillsDragStartScroll = el.scrollLeft
  pillsDragMoved = false
  window.addEventListener('pointermove', onPillsPointerMove)
  window.addEventListener('pointerup', endPillsDrag)
  window.addEventListener('pointercancel', endPillsDrag)
}

const onPillsClickCapture = (e: MouseEvent) => {
  if (!suppressPillsClick) return
  suppressPillsClick = false
  e.preventDefault()
  e.stopPropagation()
}

onMounted(() => {
  pillsNode = pillsEl.value
  if (!pillsNode) return
  pillsNode.addEventListener('wheel', onPillsWheel, { passive: false })
  pillsNode.addEventListener('pointerdown', onPillsPointerDown)
  pillsNode.addEventListener('click', onPillsClickCapture, true)
})
onUnmounted(() => {
  if (pillsNode) {
    pillsNode.removeEventListener('wheel', onPillsWheel)
    pillsNode.removeEventListener('pointerdown', onPillsPointerDown)
    pillsNode.removeEventListener('click', onPillsClickCapture, true)
  }
  window.removeEventListener('pointermove', onPillsPointerMove)
  window.removeEventListener('pointerup', endPillsDrag)
  window.removeEventListener('pointercancel', endPillsDrag)
  pillsNode = null
  pillsDragPointerId = null
  pillsDragMoved = false
  pillsDragging.value = false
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
  overflow-wrap: anywhere;
}
.hero__title {
  font-family: var(--font-display);
  font-size: clamp(30px, 3.6vw, 46px);
  line-height: 1.05;
  font-weight: 700;
  letter-spacing: -0.03em;
  color: var(--gate-text);
  overflow-wrap: anywhere;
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
  white-space: pre-line;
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
/* The tally row follows the measured column, not the viewport: four tiles only
   once each clears ~220px, which keeps the rail band at two roomy rows instead
   of squeezing four narrow ones. */
.stats-shell {
  container-type: inline-size;
}
.stats {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
@container (min-width: 1160px) {
  .stats {
    grid-template-columns: repeat(5, minmax(0, 1fr));
  }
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
  line-height: 16px;
  color: var(--text-2);
  overflow-wrap: anywhere;
}
.stat__note {
  grid-column: 2;
  font-size: 11px;
  line-height: 15px;
  color: var(--text-muted);
  overflow-wrap: anywhere;
}

/* Filter pills */
.pills {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  padding: 3px 3px 6px;
  margin-bottom: 16px;
  scrollbar-width: none;
  cursor: grab;
  user-select: none;
}
.pills::-webkit-scrollbar {
  display: none;
}
.pills.is-dragging {
  cursor: grabbing;
}
.pills.is-dragging .pill {
  cursor: grabbing;
}
.pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  flex-shrink: 0;
  height: 34px;
  max-width: 78vw;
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
/* A series title can be a whole sentence; the strip keeps a visible next pill
   instead of letting one pill span the phone. */
.pill__label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pill__count {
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
.pill.is-active .pill__count {
  color: var(--accent-ink);
}
@media (hover: none) {
  .pill {
    height: 44px;
  }
}

.block {
  display: flex;
  flex-direction: column;
}
.block__note {
  padding: 22px 16px;
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
  color: var(--text-2);
  font-size: 13px;
  line-height: 20px;
  text-align: center;
  overflow-wrap: anywhere;
}
.state-panel {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
/* The grids measure their own column, not the viewport: the rail changes how
   much room a page gets, so the tiers stay stable across the 768 and 1024
   shell boundaries. Series boards match the Anime library grid (2 columns on
   phones, then 3 and 4); collections hold one column longer because their
   cards carry prose and actions, and home shows at most three collections so
   that grid stops at three columns instead of leaving an empty fourth track. */
.grid-shell {
  container-type: inline-size;
}
.series-grid,
.collection-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
}
.series-grid {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px 12px;
}
@container (min-width: 420px) {
  .collection-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
}
@container (min-width: 560px) {
  .series-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 24px 20px;
  }
  .collection-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 16px;
  }
}
@container (min-width: 1000px) {
  .series-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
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
}
</style>
