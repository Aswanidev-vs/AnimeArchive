<template>
  <div v-if="anime" class="detail">
    <NuxtLink to="/anime" class="back-link">
      <ArrowLeft :size="15" />
      Anime library
    </NuxtLink>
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
        <p v-if="anime.description" class="detail__desc">{{ formatDescription(anime.description) }}</p>
        <div class="detail__stats">
          <span><b>{{ anime.screenshotCount }}</b> cuts</span>
          <span><b>{{ anime.episodeCount }}</b> episodes</span>
          <span v-if="artworkShots.length"><b>{{ artworkShots.length }}</b> artworks</span>
          <span v-if="anime.favourite" class="detail__fav">
            <Heart :size="12" fill="currentColor" /> Favourite
          </span>
        </div>
        <div v-if="isSignedIn" class="detail__actions">
          <button type="button" class="btn btn--sm btn--ghost" @click="openSeriesEdit">
            <Pencil :size="14" />
            Edit series
          </button>
          <button type="button" class="btn btn--sm btn--ghost btn--danger" @click="openAnimeDelete">
            <Trash2 :size="14" />
            Delete series
          </button>
        </div>
        <p v-if="seriesError" class="form-error" role="alert">{{ seriesError }}</p>
      </div>
    </div>

    <div class="section-head episodes-head">
      <div class="episodes-head__lead">
        <h2 v-if="episodes.length || artworkShots.length" class="section-title episodes-heading">
          <button
            ref="episodesButton"
            type="button"
            class="episodes-capsule"
            :class="{ 'is-open': episodesOpen }"
            :aria-expanded="episodesOpen"
            aria-controls="episode-panel"
            @click="toggleEpisodesPanel"
          >
            <ListVideo :size="15" aria-hidden="true" />
            <span>Episodes</span>
            <span class="episodes-capsule__count">{{ episodes.length }}</span>
          </button>
        </h2>
        <h2 v-else class="section-title">Episodes</h2>

        <div v-if="activeEpisodeItem" class="ep-active">
          <p class="ep-active__code">
            <span class="mono">S{{ String(activeEpisodeItem.season ?? 1).padStart(2, '0') }} ·
              E{{ String(activeEpisodeItem.number).padStart(2, '0') }}</span>
            <span class="ep-active__cuts">{{ activeEpisodeItem.screenshotCount }} {{ activeEpisodeItem.screenshotCount === 1 ? 'cut' : 'cuts' }}</span>
          </p>
          <div v-if="!editingEpisodeTitle" class="ep-active__row">
            <h3 class="ep-active__title" :class="{ 'is-untitled': !activeEpisodeItem.title }">
              {{ activeEpisodeItem.title || 'Untitled episode' }}
            </h3>
            <button
              v-if="isSignedIn"
              type="button"
              class="ep-active__icon"
              aria-label="Edit episode title"
              @click="startEpisodeTitleEdit"
            >
              <Pencil :size="14" aria-hidden="true" />
            </button>
          </div>
          <form v-else class="ep-active__form" @submit.prevent="saveEpisodeTitle">
            <input
              ref="episodeTitleInput"
              v-model="episodeTitleDraft"
              class="field ep-active__input"
              type="text"
              maxlength="255"
              placeholder="Episode title"
              aria-label="Episode title"
              :disabled="episodeTitleSaving"
              @keydown.esc.prevent="cancelEpisodeTitleEdit"
            />
            <button
              type="submit"
              class="ep-active__icon ep-active__icon--save"
              :disabled="episodeTitleSaving"
              aria-label="Save episode title"
            >
              <Check :size="14" aria-hidden="true" />
            </button>
            <button
              type="button"
              class="ep-active__icon"
              :disabled="episodeTitleSaving"
              aria-label="Cancel episode title edit"
              @click="cancelEpisodeTitleEdit"
            >
              <X :size="14" aria-hidden="true" />
            </button>
          </form>
          <p v-if="episodeTitleError" class="form-error" role="alert">{{ episodeTitleError }}</p>
        </div>
        <div v-else-if="activeEpisode === ARTWORK_REEL" class="ep-active">
          <p class="ep-active__code">
            <span class="mono">Artworks</span>
            <span class="ep-active__cuts">{{ artworkShots.length }} {{ artworkShots.length === 1 ? 'artwork' : 'artworks' }}</span>
          </p>
          <h3 class="ep-active__title">Series artwork</h3>
        </div>
      </div>
      <div v-if="isSignedIn" class="section-tools">
        <button type="button" class="btn btn--sm btn--ghost" @click="openEpisodeCreate">
          <Plus :size="14" />
          Add episode
        </button>
      </div>
    </div>

    <p v-if="!episodes.length" class="episodes-mgr__empty">
      No episodes yet — add a reel by hand, or upload a cut with an episode number.
    </p>

    <div class="detail__workspace" :class="{ 'is-episodes-open': episodesOpen }">
      <div class="detail__workspace-main">
        <div class="section-head">
          <h2 class="section-title">Cuts in this series</h2>
          <div class="section-tools">
            <span class="code">{{ filteredShots.length }} shown</span>
            <ExplorerToolbar
              v-model:sort-field="sortField"
              v-model:sort-dir="sortDir"
              v-model:group-by="groupBy"
              :sort-options="SORT_FIELDS"
              :group-options="GROUP_FIELDS"
            />
          </div>
        </div>

        <GalleryGrid
          v-if="loading || groupBy === 'none' || !filteredShots.length"
          :items="filteredShots"
          :loading="loading"
          mode="masonry"
          :selected="emptySelection"
          :selectable="false"
          :editable="isSignedIn"
          :max-columns="episodesOpen && !overlayEpisodes ? 3 : undefined"
          @open="openViewer"
          @toggle-favourite="handleFav"
        />
        <div v-else class="cut-groups">
          <section v-for="group in groupedShots" :key="`${groupBy}:${group.key}`" class="cut-group">
            <header class="cut-group__head">
              <h3 class="cut-group__title">{{ group.key }}</h3>
              <span class="code">{{ group.items.length }}</span>
            </header>
            <GalleryGrid
              :items="group.items"
              mode="masonry"
              :selected="emptySelection"
              :selectable="false"
              :editable="isSignedIn"
              :max-columns="episodesOpen && !overlayEpisodes ? 3 : undefined"
              @open="openViewer"
              @toggle-favourite="handleFav"
            />
          </section>
        </div>
      </div>

      <Transition name="ep-panel">
        <aside
          v-if="episodesOpen"
          id="episode-panel"
          ref="episodesPanel"
          class="ep-panel"
          :role="overlayEpisodes ? 'dialog' : undefined"
          :aria-modal="overlayEpisodes ? 'true' : undefined"
          aria-label="Episodes"
          @keydown.esc.stop="closeEpisodesPanel"
        >
          <div class="ep-panel__inner">
            <header class="ep-panel__head">
              <div class="ep-panel__heading">
                <p class="page-kicker">Reel index</p>
                <h2 class="ep-panel__title">Episodes</h2>
              </div>
              <div class="ep-panel__head-tools">
                <span class="ep-panel__count">{{ episodes.length }}</span>
                <button
                  ref="episodesCloseBtn"
                  type="button"
                  class="ep-panel__close"
                  aria-label="Close episodes"
                  @click="closeEpisodesPanel"
                >
                  <X :size="16" aria-hidden="true" />
                </button>
              </div>
            </header>

            <label class="ep-panel__search">
              <span class="sr-only">Search episodes</span>
              <span class="ep-panel__search-box">
                <Search :size="14" class="ep-panel__search-icon" aria-hidden="true" />
                <input
                  ref="episodesSearchInput"
                  v-model="episodeQuery"
                  class="field"
                  type="search"
                  placeholder="Search number or title"
                />
              </span>
            </label>

            <div class="ep-panel__list">
              <button
                type="button"
                class="ep-all"
                :class="{ 'is-active': activeEpisode === null }"
                :aria-current="activeEpisode === null ? 'true' : undefined"
                @click="selectEpisode(null)"
              >
                <span class="ep-all__label">
                  <ListVideo :size="14" aria-hidden="true" />
                  All cuts
                </span>
                <span class="ep-all__count">{{ shots.length }}</span>
              </button>

              <button
                v-if="artworkShots.length"
                type="button"
                class="ep-all ep-all--artworks"
                :class="{ 'is-active': activeEpisode === ARTWORK_REEL }"
                :aria-current="activeEpisode === ARTWORK_REEL ? 'true' : undefined"
                @click="selectEpisode(ARTWORK_REEL)"
              >
                <span class="ep-all__label">
                  <ImageIcon :size="14" aria-hidden="true" />
                  Artworks
                </span>
                <span class="ep-all__count">{{ artworkShots.length }}</span>
              </button>

              <p v-if="!filteredEpisodes.length" role="status" class="ep-panel__empty">
                No episodes match “{{ episodeQuery }}”.
              </p>
              <template v-else>
                <section
                  v-for="group in episodeSeasonGroups"
                  :key="group.season"
                  class="ep-season"
                >
                  <h3 v-if="showSeasonHeadings" class="ep-season__title">Season {{ group.season }}</h3>
                  <div class="ep-grid">
                    <button
                      v-for="e in group.episodes"
                      :key="e.id"
                      type="button"
                      class="ep-num"
                      :class="{ 'is-active': activeEpisode === e.id }"
                      :aria-current="activeEpisode === e.id ? 'true' : undefined"
                      :aria-label="episodeLabel(e)"
                      :title="episodeLabel(e)"
                      @click="selectEpisode(e.id)"
                    >
                      {{ e.number }}
                    </button>
                  </div>
                </section>
              </template>
            </div>

            <footer v-if="isSignedIn && activeEpisodeItem" class="ep-panel__foot">
              <button
                type="button"
                class="btn btn--sm btn--ghost"
                @click="openEpisodeEdit(activeEpisodeItem)"
              >
                <SlidersHorizontal :size="13" aria-hidden="true" />
                Details
              </button>
              <button
                type="button"
                class="btn btn--sm btn--ghost btn--danger"
                @click="askEpisodeDelete(activeEpisodeItem)"
              >
                <Trash2 :size="13" aria-hidden="true" />
                Delete
              </button>
            </footer>
          </div>
        </aside>
      </Transition>
    </div>

    <Transition name="ep-fade">
      <div
        v-if="episodesOpen && overlayEpisodes"
        class="ep-backdrop"
        @click="closeEpisodesPanel"
      />
    </Transition>
    <ImageViewer
      v-if="viewerOpen"
      :items="filteredShots"
      :start-id="viewerStart"
      @close="viewerOpen = false"
    />

    <AppModal :open="showSeriesEdit" kicker="Series" title="Edit series" @close="closeSeriesEdit">
      <label class="form-row">
        <span class="form-label">Title</span>
        <input v-model="editTitle" class="field" :disabled="seriesSaving" />
      </label>
      <label class="form-row">
        <span class="form-label">Alternative title</span>
        <input v-model="editAltTitle" class="field" :disabled="seriesSaving" />
      </label>
      <label class="form-row">
        <span class="form-label">Type</span>
        <select v-model="editMediaType" class="field" :disabled="seriesSaving">
          <option value="series">Series</option>
          <option value="movie">Movie</option>
          <option value="ova">OVA</option>
          <option value="ona">ONA</option>
        </select>
      </label>
      <label class="form-row">
        <span class="form-label">Description</span>
        <textarea v-model="editDescription" class="field" rows="3" :disabled="seriesSaving" @blur="editDescription = formatDescription(editDescription)" />
      </label>
      <label class="form-row">
        <span class="form-label">Cover URL</span>
        <input v-model="editCoverUrl" class="field" placeholder="https://…" :disabled="seriesSaving" />
      </label>
      <label class="check-row">
        <input v-model="editFavourite" type="checkbox" :disabled="seriesSaving" />
        <span>Favourite series</span>
      </label>
      <p v-if="seriesError" class="form-error" role="alert">{{ seriesError }}</p>
      <template #actions>
        <button type="button" class="btn btn--ghost" :disabled="seriesSaving" @click="closeSeriesEdit">
          Cancel
        </button>
        <button
          type="button"
          class="btn btn--primary"
          :disabled="!editTitle.trim() || seriesSaving"
          @click="saveSeries"
        >
          {{ seriesSaving ? 'Saving…' : 'Save' }}
        </button>
      </template>
    </AppModal>

    <AppModal
      :open="showEpisodeForm"
      kicker="Episode"
      :title="episodeEditingId ? 'Edit episode' : 'Add episode'"
      @close="closeEpisodeForm"
    >
      <div class="form-pair">
        <label class="form-row">
          <span class="form-label">Season</span>
          <input v-model="epSeason" class="field" type="number" min="1" :disabled="episodeSaving" />
        </label>
        <label class="form-row">
          <span class="form-label">Episode number</span>
          <input v-model="epNumber" class="field" type="number" min="1" :disabled="episodeSaving" />
        </label>
      </div>
      <label class="form-row">
        <span class="form-label">Title</span>
        <input v-model="epTitle" class="field" placeholder="Optional episode title" :disabled="episodeSaving" />
      </label>
      <label class="form-row">
        <span class="form-label">Air date</span>
        <input v-model="epAirDate" class="field" type="date" :disabled="episodeSaving" />
      </label>
      <p v-if="episodeError" class="form-error" role="alert">{{ episodeError }}</p>
      <template #actions>
        <button type="button" class="btn btn--ghost" :disabled="episodeSaving" @click="closeEpisodeForm">
          Cancel
        </button>
        <button
          type="button"
          class="btn btn--primary"
          :disabled="!episodeFormValid || episodeSaving"
          @click="saveEpisode"
        >
          {{ episodeSaving ? 'Saving…' : episodeEditingId ? 'Save' : 'Add episode' }}
        </button>
      </template>
    </AppModal>

    <ConfirmationDialog
      :open="showAnimeDelete"
      title="Delete series"
      :description="`“${anime.title}” and its ${anime.screenshotCount} ${anime.screenshotCount === 1 ? 'cut' : 'cuts'} will be removed from the archive — including any Drive files behind them. This cannot be undone.`"
      confirm-label="Delete series"
      @cancel="showAnimeDelete = false"
      @confirm="deleteSeries"
    />

    <ConfirmationDialog
      :open="!!episodeDeleteTarget"
      title="Delete episode"
      :description="
        episodeDeleteTarget
          ? `Episode ${episodeDeleteTarget.number} will be removed. Its ${episodeDeleteTarget.screenshotCount} ${episodeDeleteTarget.screenshotCount === 1 ? 'cut' : 'cuts'} stay in the archive, unfiled.`
          : ''
      "
      confirm-label="Delete episode"
      @cancel="episodeDeleteTarget = null"
      @confirm="confirmEpisodeDelete"
    />
  </div>

  <div v-else-if="animeFailed" class="missing">
    <EmptyState
      tone="error"
      title="Couldn’t load this series"
      description="The archive API did not answer, so the board could not be read."
    >
      <button type="button" class="btn btn--sm" @click="retry()">
        <RefreshCw :size="14" />
        Try again
      </button>
    </EmptyState>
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
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import {
  ArrowLeft,
  Check,
  Heart,
  Image as ImageIcon,
  Images,
  ListVideo,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Trash2,
  X,
} from '@lucide/vue'
import { api } from '~/services/api/client'
import { errorMessage } from '~/services/api/http'
import {
  invalidateAnimeData,
  queryKeys,
  useAnimeDetailQuery,
  useEpisodesQuery,
  useScreenshotsQuery,
} from '~/services/api/queries'
import type { Anime, Episode, MediaType, Screenshot } from '~/services/api/types'
import { animeNo, mediaNo } from '~/utils/catalog'
import { formatDescription } from '~/utils/description'
import {
  alphaBucket,
  collator,
  dateBucket,
  orderedGroupKeys,
  sizeBucket,
  stamp,
  timecodeBucket,
  timecodeSeconds,
  type SortDir,
} from '~/utils/explorer'
import AppModal from '~/components/ui/AppModal.vue'
import ConfirmationDialog from '~/components/ui/ConfirmationDialog.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'
import ExplorerToolbar from '~/components/ui/ExplorerToolbar.vue'
import { useAuth } from '~/composables/useAuth'

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const { isSignedIn } = useAuth()
const animeId = computed(() => String(route.params.id))
const {
  data: animeData,
  isPending: animePending,
  isError: animeError,
  refetch: refetchAnime,
} = useAnimeDetailQuery(animeId)
const { data: episodesData } = useEpisodesQuery(animeId)
const { data: shotsData, isPending: shotsPending, refetch: refetchShots } = useScreenshotsQuery(
  computed(() => ({ animeId: animeId.value })),
)
const anime = computed<Anime | null>(() => animeData.value ?? null)
const animeFailed = animeError
// The API already orders episodes, but a local sort keeps the reels E01 → end
// even if a cached response or aggregate ever hands them back unsorted.
const episodes = computed<Episode[]>(() =>
  [...(episodesData.value ?? [])].sort(
    (a, b) => (a.season ?? 1) - (b.season ?? 1) || a.number - b.number,
  ),
)
const shots = computed<Screenshot[]>(() => shotsData.value ?? [])
const artworkShots = computed(() => shots.value.filter((s) => s.kind === 'artwork'))
const loading = computed(() => animePending.value || shotsPending.value)
const viewerOpen = ref(false)
const viewerStart = ref('')
// Sentinel for the series artwork selection in the reel index (no Episode row).
const ARTWORK_REEL = '__artworks__'
const activeEpisode = ref<string | null>(null)
const activeEpisodeItem = computed(
  () => episodes.value.find((episode) => episode.id === activeEpisode.value) ?? null,
)
// If the last artwork is deleted while its view is selected, fall back to All.
watch(artworkShots, (rows) => {
  if (!rows.length && activeEpisode.value === ARTWORK_REEL) activeEpisode.value = null
})
const emptySelection = new Set<string>()

type SortField = 'name' | 'title' | 'modified' | 'created' | 'timecode' | 'size' | 'by' | 'tags'
type GroupField = 'none' | SortField

const SORT_FIELDS: { value: SortField; label: string }[] = [
  { value: 'name', label: 'Name' },
  { value: 'title', label: 'Title' },
  { value: 'modified', label: 'Date modified' },
  { value: 'created', label: 'Date created' },
  { value: 'timecode', label: 'Timecode' },
  { value: 'size', label: 'Size' },
  { value: 'by', label: 'By' },
  { value: 'tags', label: 'Tags' },
]
const GROUP_FIELDS: { value: GroupField; label: string }[] = [
  { value: 'none', label: 'None' },
  ...SORT_FIELDS,
]
const sortField = ref<SortField>('created')
const sortDir = ref<SortDir>('desc')
const groupBy = ref<GroupField>('none')

const cutBy = (shot: Screenshot) => shot.uploadedByName || shot.uploadedBy || ''
const cutTags = (shot: Screenshot) => (shot.tags ?? []).join(', ')

const cutTimecode = (shot: Screenshot) => timecodeSeconds(shot.timecode) ?? -1

// Bucket Name by media code range instead of an initial letter, so video and
// audio cuts get their own VID-/AUD- ranges rather than one "CUT-..." bucket.
const nameBucket = (shot: Screenshot) => {
  const code = mediaNo(shot)
  const prefix = code.split('-')[0] || 'CUT'
  const n = Number(code.replace(/\D/g, '') || 0)
  const low = Math.floor(n / 100) * 100
  return `${prefix}-${String(low).padStart(3, '0')}–${String(low + 99).padStart(3, '0')}`
}

const compareField = (a: Screenshot, b: Screenshot, field: SortField): number => {
  switch (field) {
    case 'name':
      return collator.compare(mediaNo(a), mediaNo(b))
    case 'title':
      return collator.compare(a.title || '', b.title || '')
    case 'modified':
      return stamp(a.updatedAt) - stamp(b.updatedAt)
    case 'created':
      return stamp(a.uploadedAt) - stamp(b.uploadedAt)
    case 'timecode':
      return cutTimecode(a) - cutTimecode(b)
    case 'size':
      return (a.fileSize ?? 0) - (b.fileSize ?? 0)
    case 'by':
      return collator.compare(cutBy(a), cutBy(b))
    default:
      return collator.compare(cutTags(a), cutTags(b))
  }
}

// The sort applies to whatever the reels are showing: "All" sorts every cut in
// the series, an episode reel sorts that episode's cuts. Default is Date
// created descending, which matches the API's own `-created_at` order; the sort
// is stable, so equal keys keep the server's tie-break order.
const filteredShots = computed(() => {
  const rows =
    activeEpisode.value === ARTWORK_REEL
      ? artworkShots.value
      : activeEpisode.value
        ? shots.value.filter((s) => s.episodeId === activeEpisode.value)
        : shots.value
  const direction = sortDir.value === 'asc' ? 1 : -1
  return [...rows].sort((a, b) => direction * compareField(a, b, sortField.value))
})

type ShotGroup = { key: string; items: Screenshot[] }

// Explorer-style grouping: groups follow the sort direction, titles bucket by
// initial letter, dates by relative window, sizes by range, timecodes by
// five-minute block, names by cut-number range, and multi-valued Tags put a
// cut under every tag it carries (Untagged when it has none). Group order is
// canonical ascending from each bucket table and flips for descending.
const groupedShots = computed<ShotGroup[]>(() => {
  const rows = filteredShots.value
  const field = groupBy.value
  if (field === 'none' || !rows.length) return []
  const buckets = new Map<string, Screenshot[]>()
  const add = (key: string, shot: Screenshot) => {
    const bucket = buckets.get(key)
    if (bucket) bucket.push(shot)
    else buckets.set(key, [shot])
  }
  for (const shot of rows) {
    if (field === 'created') add(dateBucket(shot.uploadedAt), shot)
    else if (field === 'modified') add(dateBucket(shot.updatedAt), shot)
    else if (field === 'size') add(sizeBucket(shot.fileSize), shot)
    else if (field === 'timecode') add(timecodeBucket(shot.timecode), shot)
    else if (field === 'by') add(cutBy(shot) || 'Unknown', shot)
    else if (field === 'tags') {
      const tags = shot.tags?.length ? shot.tags : ['Untagged']
      for (const tag of tags) add(tag, shot)
    } else if (field === 'name') add(nameBucket(shot), shot)
    else add(alphaBucket(shot.title || ''), shot)
  }
  const kind =
    field === 'created' || field === 'modified'
      ? 'date'
      : field === 'size'
        ? 'size'
        : field === 'timecode'
          ? 'timecode'
          : field === 'title'
            ? 'alpha'
            : 'value'
  return orderedGroupKeys(buckets, kind, sortDir.value).map((key) => ({
    key,
    items: buckets.get(key) ?? [],
  }))
})
const openViewer = (id: string) => {
  viewerStart.value = id
  viewerOpen.value = true
}
const retry = async () => {
  await Promise.all([refetchAnime(), refetchShots()])
}
const handleFav = async (id: string) => {
  if (!isSignedIn.value) return
  await api.toggleFavourite(id)
  await queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
}

// --- Series editing / deletion ---
const showSeriesEdit = ref(false)
const editTitle = ref('')
const editAltTitle = ref('')
const editMediaType = ref<MediaType>('series')
const editDescription = ref('')
const editCoverUrl = ref('')
const editFavourite = ref(false)
const seriesSaving = ref(false)
const seriesError = ref('')
const showAnimeDelete = ref(false)

const openSeriesEdit = () => {
  if (!isSignedIn.value || !anime.value) return
  editTitle.value = anime.value.title
  editAltTitle.value = anime.value.altTitle ?? ''
  editMediaType.value = anime.value.mediaType ?? 'series'
  editDescription.value = anime.value.description ?? ''
  editCoverUrl.value = anime.value.coverUrl ?? ''
  editFavourite.value = Boolean(anime.value.favourite)
  seriesError.value = ''
  showSeriesEdit.value = true
}
const closeSeriesEdit = () => {
  if (seriesSaving.value) return
  showSeriesEdit.value = false
  seriesError.value = ''
}
const saveSeries = async () => {
  if (!isSignedIn.value || !anime.value || !editTitle.value.trim() || seriesSaving.value) return
  seriesSaving.value = true
  seriesError.value = ''
  try {
    const updated = await api.updateAnime(anime.value.id, {
      title: editTitle.value.trim(),
      altTitle: editAltTitle.value.trim(),
      mediaType: editMediaType.value,
      description: editDescription.value,
      coverUrl: editCoverUrl.value.trim(),
      favourite: editFavourite.value,
    })
    if (!updated) {
      seriesError.value = 'This series is no longer available.'
      return
    }
    showSeriesEdit.value = false
    await invalidateAnimeData(queryClient)
  } catch (error) {
    seriesError.value = errorMessage(error, 'Could not save the series.')
  } finally {
    seriesSaving.value = false
  }
}
const openAnimeDelete = () => {
  if (!isSignedIn.value) return
  seriesError.value = ''
  showAnimeDelete.value = true
}
const deleteSeries = async () => {
  if (!isSignedIn.value || !anime.value) return
  showAnimeDelete.value = false
  seriesError.value = ''
  try {
    await api.deleteAnime(anime.value.id)
    await invalidateAnimeData(queryClient)
    await router.push('/anime')
  } catch (error) {
    seriesError.value = errorMessage(error, 'Could not delete the series.')
  }
}

// --- Episode management ---
const EPISODES_OVERLAY_QUERY = '(max-width: 1279px)'
const episodesOpen = ref(false)
const episodesButton = ref<HTMLButtonElement | null>(null)
const episodesPanel = ref<HTMLElement | null>(null)
const episodesCloseBtn = ref<HTMLButtonElement | null>(null)
const episodesSearchInput = ref<HTMLInputElement | null>(null)
const overlayEpisodes = ref(false)
let episodesMedia: MediaQueryList | null = null

const episodeQuery = ref('')
const filteredEpisodes = computed(() => {
  const query = episodeQuery.value.trim().toLowerCase()
  if (!query) return episodes.value
  // Numeric queries (5, e5, ep5, episode 5, s1 e5) match that exact episode
  // number instead of every episode whose number contains the digits.
  const numbered = query.match(/^(?:s(\d+)\s*)?(?:e(?:p(?:isode)?)?\s*)?(\d+)$/)
  if (numbered) {
    const season = numbered[1] ? Number(numbered[1]) : null
    const number = Number(numbered[2])
    return episodes.value.filter(
      (episode) =>
        episode.number === number && (season === null || (episode.season ?? 1) === season),
    )
  }
  return episodes.value.filter((episode) =>
    `s${episode.season ?? 1} e${episode.number} ${episode.title ?? ''}`
      .toLowerCase()
      .includes(query),
  )
})
type EpisodeSeasonGroup = { season: number; episodes: Episode[] }
const episodeSeasonGroups = computed<EpisodeSeasonGroup[]>(() => {
  const groups: EpisodeSeasonGroup[] = []
  for (const episode of filteredEpisodes.value) {
    const season = episode.season ?? 1
    const group = groups[groups.length - 1]
    if (group && group.season === season) group.episodes.push(episode)
    else groups.push({ season, episodes: [episode] })
  }
  return groups
})
const showSeasonHeadings = computed(() => episodeSeasonGroups.value.length > 1)
const episodeLabel = (episode: Episode) => {
  const label = `Season ${episode.season ?? 1}, Episode ${episode.number}`
  return episode.title ? `${label} — ${episode.title}` : label
}

const editingEpisodeTitle = ref(false)
const episodeTitleDraft = ref('')
const episodeTitleSaving = ref(false)
const episodeTitleError = ref('')
const episodeTitleInput = ref<HTMLInputElement | null>(null)
const startEpisodeTitleEdit = async () => {
  if (!isSignedIn.value || !activeEpisodeItem.value) return
  episodeTitleDraft.value = activeEpisodeItem.value.title ?? ''
  episodeTitleError.value = ''
  editingEpisodeTitle.value = true
  await nextTick()
  episodeTitleInput.value?.focus()
  episodeTitleInput.value?.select()
}
const cancelEpisodeTitleEdit = () => {
  if (episodeTitleSaving.value) return
  editingEpisodeTitle.value = false
  episodeTitleError.value = ''
}
const saveEpisodeTitle = async () => {
  const episode = activeEpisodeItem.value
  if (!isSignedIn.value || !episode || episodeTitleSaving.value) return
  const title = episodeTitleDraft.value.trim()
  if (title === (episode.title ?? '')) {
    editingEpisodeTitle.value = false
    episodeTitleError.value = ''
    return
  }
  episodeTitleSaving.value = true
  episodeTitleError.value = ''
  try {
    const updated = await api.updateEpisode(episode.id, { title })
    if (!updated) {
      episodeTitleError.value = 'This episode is no longer available.'
      return
    }
    editingEpisodeTitle.value = false
    await invalidateAnimeData(queryClient)
  } catch (error) {
    episodeTitleError.value = errorMessage(error, 'Could not save the episode title.')
  } finally {
    episodeTitleSaving.value = false
  }
}

const toggleEpisodesPanel = () => {
  if (episodesOpen.value) {
    closeEpisodesPanel()
    return
  }
  if (!episodes.value.length && !artworkShots.value.length) return
  episodeQuery.value = ''
  episodesOpen.value = true
}
const closeEpisodesPanel = () => {
  episodesOpen.value = false
}
const selectEpisode = (id: string | null) => {
  if (id !== activeEpisode.value && episodeTitleSaving.value) return
  if (id !== activeEpisode.value) {
    editingEpisodeTitle.value = false
    episodeTitleError.value = ''
    activeEpisode.value = id
  }
  if (overlayEpisodes.value) closeEpisodesPanel()
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
const onEpisodesKeydown = (event: KeyboardEvent) => {
  if (event.key === 'Escape') {
    event.preventDefault()
    closeEpisodesPanel()
    return
  }
  if (event.key !== 'Tab' || !episodesPanel.value?.contains(document.activeElement)) return
  const nodes = episodesPanel.value.querySelectorAll<HTMLElement>(FOCUSABLE)
  if (!nodes.length) return
  const first = nodes[0]!
  const last = nodes[nodes.length - 1]!
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}
const syncOverlayEpisodes = (event?: MediaQueryListEvent) => {
  overlayEpisodes.value = event ? event.matches : Boolean(episodesMedia?.matches)
}
onMounted(() => {
  if (!import.meta.client) return
  episodesMedia = window.matchMedia(EPISODES_OVERLAY_QUERY)
  syncOverlayEpisodes()
  episodesMedia.addEventListener('change', syncOverlayEpisodes)
})
onBeforeUnmount(() => {
  if (!import.meta.client) return
  episodesMedia?.removeEventListener('change', syncOverlayEpisodes)
  window.removeEventListener('keydown', onEpisodesKeydown)
})
watch([episodesOpen, overlayEpisodes], async ([open, overlay], [wasOpen]) => {
  if (!import.meta.client) return
  window.removeEventListener('keydown', onEpisodesKeydown)
  if (!open) {
    if (wasOpen) episodesButton.value?.focus()
    return
  }
  if (overlay) {
    window.addEventListener('keydown', onEpisodesKeydown)
    await nextTick()
    episodesCloseBtn.value?.focus()
  } else {
    await nextTick()
    episodesSearchInput.value?.focus()
  }
})
watch(activeEpisode, () => {
  if (!episodeTitleSaving.value) {
    editingEpisodeTitle.value = false
    episodeTitleError.value = ''
  }
})

const showEpisodeForm = ref(false)
const episodeEditingId = ref<string | null>(null)
const epSeason = ref('1')
const epNumber = ref('1')
const epTitle = ref('')
const epAirDate = ref('')
const episodeSaving = ref(false)
const episodeError = ref('')
const episodeDeleteTarget = ref<Episode | null>(null)

const parsedSeason = computed(() => Number(epSeason.value))
const parsedNumber = computed(() => Number(epNumber.value))
const episodeFormValid = computed(
  () =>
    Number.isInteger(parsedSeason.value) &&
    parsedSeason.value >= 1 &&
    Number.isInteger(parsedNumber.value) &&
    parsedNumber.value >= 1,
)

const nextEpisodeNumber = () => {
  const season1 = episodes.value.filter((e) => (e.season ?? 1) === 1)
  return season1.reduce((max, e) => Math.max(max, e.number), 0) + 1
}
const openEpisodeCreate = () => {
  if (!isSignedIn.value) return
  episodeEditingId.value = null
  epSeason.value = '1'
  epNumber.value = String(nextEpisodeNumber())
  epTitle.value = ''
  epAirDate.value = ''
  episodeError.value = ''
  showEpisodeForm.value = true
}
const openEpisodeEdit = (episode: Episode) => {
  if (!isSignedIn.value) return
  episodesOpen.value = false
  episodeEditingId.value = episode.id
  epSeason.value = String(episode.season ?? 1)
  epNumber.value = String(episode.number)
  epTitle.value = episode.title ?? ''
  epAirDate.value = episode.airDate ?? ''
  episodeError.value = ''
  showEpisodeForm.value = true
}
const closeEpisodeForm = () => {
  if (episodeSaving.value) return
  showEpisodeForm.value = false
  episodeError.value = ''
}
const saveEpisode = async () => {
  if (!isSignedIn.value || !anime.value || !episodeFormValid.value || episodeSaving.value) return
  episodeSaving.value = true
  episodeError.value = ''
  try {
    const payload = {
      season: parsedSeason.value,
      number: parsedNumber.value,
      title: epTitle.value.trim(),
      airDate: epAirDate.value || null,
    }
    if (episodeEditingId.value) {
      const updated = await api.updateEpisode(episodeEditingId.value, payload)
      if (!updated) {
        episodeError.value = 'This episode is no longer available.'
        return
      }
    } else {
      await api.createEpisode({ animeId: anime.value.id, ...payload })
    }
    showEpisodeForm.value = false
    await invalidateAnimeData(queryClient)
  } catch (error) {
    episodeError.value = errorMessage(error, 'Could not save the episode.')
  } finally {
    episodeSaving.value = false
  }
}
const askEpisodeDelete = (episode: Episode) => {
  if (!isSignedIn.value) return
  episodesOpen.value = false
  episodeDeleteTarget.value = episode
}
const confirmEpisodeDelete = async () => {
  if (!isSignedIn.value) return
  const target = episodeDeleteTarget.value
  episodeDeleteTarget.value = null
  if (!target) return
  episodeError.value = ''
  try {
    await api.deleteEpisode(target.id)
    if (activeEpisode.value === target.id) activeEpisode.value = null
    await invalidateAnimeData(queryClient)
  } catch (error) {
    episodeError.value = errorMessage(error, 'Could not delete the episode.')
  }
}
</script>

<style scoped>
.detail {
  display: flex;
  flex-direction: column;
  gap: 24px;
}
.back-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  align-self: flex-start;
  margin-left: -6px;
  padding: 6px;
  border-radius: var(--r-2);
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
  transition:
    color var(--dur-1) var(--ease),
    background-color var(--dur-1) var(--ease);
}
.back-link:hover {
  color: var(--accent);
  background: var(--elevated);
}
/* The cover and the lead share a row for as long as the lead can hold a 300px
   text column, so the half-screen column (~520–912px) still reads as a hero
   instead of a 160px stub above a wall of text. */
.detail__hero {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 16px 28px;
  padding-bottom: 24px;
  border-bottom: 1px solid var(--line);
}
.detail__cover {
  position: relative;
  flex: 0 0 auto;
  width: clamp(140px, 26%, 200px);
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
  flex: 1 1 300px;
  min-width: 0;
}
.detail__alt {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
  margin-top: 4px;
  overflow-wrap: anywhere;
}
.detail__desc {
  color: var(--text-2);
  font-size: 14px;
  line-height: 22px;
  max-width: 60ch;
  margin-top: 12px;
  overflow-wrap: anywhere;
  white-space: pre-line;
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
/* The section head carries the explorer toolbar (sort field, direction, group
   by), so centre the row and let it wrap on narrow screens instead of
   squeezing the title. */
.section-head {
  align-items: center;
  flex-wrap: wrap;
}
.section-tools {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 10px;
  min-width: 0;
}
.cut-groups {
  display: flex;
  flex-direction: column;
  gap: 22px;
}
.cut-group__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 8px;
  margin-bottom: 12px;
  border-bottom: 1px solid var(--line);
}
.cut-group__title {
  font-family: var(--font-display);
  font-size: 15px;
  line-height: 20px;
  font-weight: 600;
  color: var(--text-2);
  overflow-wrap: anywhere;
}
@media (max-width: 767px) {
  .section-tools {
    width: 100%;
    justify-content: flex-start;
  }
}
.episodes-head {
  align-items: flex-start;
  flex-wrap: wrap;
}
.episodes-head__lead {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
}
.episodes-heading {
  margin: 0;
  min-width: 0;
}
.episodes-capsule {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
  min-height: 38px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--surface);
  color: var(--text);
  font-family: var(--font-display);
  font-size: 15px;
  font-weight: 600;
  line-height: 20px;
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease);
}
.episodes-capsule:hover,
.episodes-capsule.is-open {
  background: var(--elevated);
  border-color: var(--line-strong);
}
.episodes-capsule__count {
  display: inline-grid;
  place-items: center;
  min-width: 22px;
  height: 20px;
  padding: 0 6px;
  border-radius: var(--r-pill);
  background: var(--raised);
  color: var(--text-2);
  font-family: var(--font-mono);
  font-size: 10px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
.ep-active {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  max-width: 100%;
}
.ep-active__code {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.ep-active__cuts {
  font-family: var(--font-sans);
  font-size: 11px;
  color: var(--text-muted);
}
.ep-active__row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
}
.ep-active__title {
  min-width: 0;
  font-family: var(--font-display);
  font-size: 17px;
  line-height: 23px;
  font-weight: 600;
  color: var(--text);
  overflow-wrap: anywhere;
}
.ep-active__title.is-untitled {
  color: var(--text-muted);
  font-weight: 500;
}
.ep-active__icon {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  border: 1px solid transparent;
  border-radius: var(--r-2);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.ep-active__icon:hover {
  background: var(--elevated);
  border-color: var(--line);
  color: var(--text);
}
.ep-active__icon:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.ep-active__icon--save {
  color: var(--accent);
}
.ep-active__form {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  width: 100%;
  max-width: 520px;
  min-width: 0;
}
.ep-active__input {
  flex: 1 1 180px;
  min-width: 0;
  height: 36px;
  font-size: 13px;
}
.detail__workspace {
  display: flex;
  align-items: flex-start;
  gap: 0;
}
.detail__workspace.is-episodes-open {
  gap: 20px;
}
.detail__workspace-main {
  flex: 1 1 auto;
  min-width: 0;
}
.ep-panel {
  flex: 0 0 292px;
  min-width: 0;
  overflow: hidden;
}
.ep-panel__inner {
  display: flex;
  flex-direction: column;
  width: 292px;
  max-height: calc(100dvh - 108px);
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--elevated);
}
.ep-panel__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  flex-shrink: 0;
  padding: 16px 14px 10px;
}
.ep-panel__heading {
  min-width: 0;
}
.ep-panel__title {
  font-family: var(--font-display);
  font-size: 17px;
  line-height: 22px;
  font-weight: 600;
}
.ep-panel__head-tools {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.ep-panel__count {
  display: inline-grid;
  place-items: center;
  min-width: 22px;
  height: 20px;
  padding: 0 6px;
  border-radius: var(--r-pill);
  background: var(--raised);
  color: var(--text-2);
  font-family: var(--font-mono);
  font-size: 10px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
.ep-panel__close {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border: 1px solid transparent;
  border-radius: var(--r-2);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.ep-panel__close:hover {
  background: var(--raised);
  color: var(--text);
}
.ep-panel__search {
  display: block;
  flex-shrink: 0;
  padding: 0 14px 12px;
}
.ep-panel__search-box {
  position: relative;
  display: block;
}
.ep-panel__search-icon {
  position: absolute;
  top: 50%;
  left: 10px;
  transform: translateY(-50%);
  color: var(--text-muted);
  pointer-events: none;
}
.ep-panel__search .field {
  width: 100%;
  height: 36px;
  padding-left: 32px;
  font-size: 12px;
}
.ep-panel__list {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 10px;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 0 14px 12px;
}
.ep-all {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-height: 36px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: var(--r-3);
  background: var(--surface);
  color: var(--text-2);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.ep-all:hover {
  background: var(--surface);
  border-color: var(--line-strong);
  color: var(--text);
}
.ep-all.is-active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}
.ep-all__label {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}
.ep-all__count {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.ep-all.is-active .ep-all__count {
  color: var(--accent);
}
.ep-panel__empty {
  padding: 14px 2px;
  font-size: 12px;
  line-height: 18px;
  color: var(--text-muted);
}
.ep-season {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.ep-season__title {
  font-family: var(--font-display);
  font-size: 10px;
  line-height: 14px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-muted);
}
.ep-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(36px, 1fr));
  gap: 6px;
}
.ep-num {
  display: grid;
  place-items: center;
  min-height: 36px;
  padding: 0 4px;
  border: 1px solid var(--line);
  border-radius: var(--r-1);
  background: var(--surface);
  color: var(--text-2);
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.ep-num:hover {
  background: var(--raised);
  border-color: var(--line-strong);
  color: var(--text);
}
.ep-num.is-active {
  background: var(--accent-fill);
  border-color: var(--accent-fill);
  color: var(--accent-ink);
}
.ep-panel__foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  flex-shrink: 0;
  padding: 10px 14px 14px;
  border-top: 1px solid var(--line);
}
.ep-panel-enter-active,
.ep-panel-leave-active {
  transition:
    opacity var(--dur-2) var(--ease),
    transform var(--dur-3) var(--ease);
}
.ep-panel-enter-from,
.ep-panel-leave-to {
  opacity: 0;
  transform: translateX(24px);
}
.ep-backdrop {
  display: none;
}
.ep-fade-enter-active,
.ep-fade-leave-active {
  transition: opacity var(--dur-2) var(--ease);
}
.ep-fade-enter-from,
.ep-fade-leave-to {
  opacity: 0;
}
@media (min-width: 1280px) {
  .ep-panel {
    position: sticky;
    top: 84px;
    align-self: flex-start;
  }
}
@media (max-width: 1279px) {
  .detail__workspace,
  .detail__workspace.is-episodes-open {
    display: block;
    gap: 0;
  }
  .ep-backdrop {
    position: fixed;
    inset: 0;
    z-index: var(--z-drawer);
    display: block;
    background: var(--scrim);
  }
  .ep-panel {
    position: fixed;
    top: 0;
    right: 0;
    bottom: 0;
    z-index: calc(var(--z-drawer) + 1);
    flex: none;
    width: min(360px, 90vw);
    overflow: visible;
  }
  .ep-panel__inner {
    width: 100%;
    height: 100%;
    max-height: none;
    border: 0;
    border-left: 1px solid var(--line);
    border-radius: 0;
    background: var(--surface);
    box-shadow: var(--shadow-lg);
    padding: env(safe-area-inset-top) env(safe-area-inset-right)
      env(safe-area-inset-bottom) 0;
  }
  .ep-panel-enter-active,
  .ep-panel-leave-active {
    transition: transform var(--dur-3) var(--ease);
  }
  .ep-panel-enter-from,
  .ep-panel-leave-to {
    opacity: 1;
    transform: translateX(100%);
  }
}
@media (hover: none) {
  .episodes-capsule {
    min-height: 44px;
  }
  .back-link {
    min-height: 44px;
  }
  .ep-active__icon,
  .ep-panel__close {
    width: 44px;
    height: 44px;
  }
  .ep-active__input {
    height: 44px;
  }
  .ep-panel__search .field {
    height: 44px;
  }
  .ep-all {
    min-height: 44px;
  }
  .ep-num {
    min-height: 44px;
  }
  .ep-grid {
    grid-template-columns: repeat(auto-fill, minmax(44px, 1fr));
  }
}
.missing,
.detail-loading {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
/* Phone shell: the lead can never sit beside the cover, so stack it. */
@media (max-width: 767px) {
  .detail__hero {
    gap: 16px;
  }
  .detail__cover {
    width: 160px;
  }
}
.detail__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}
.episodes-mgr__empty {
  font-size: 12px;
  line-height: 18px;
  color: var(--text-muted);
}
.form-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.form-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-2);
}
.form-row .field {
  width: 100%;
}
.form-pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.check-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--text-2);
}
.check-row input {
  width: 16px;
  height: 16px;
  accent-color: var(--accent-fill);
}
.form-error {
  font-size: 12px;
  line-height: 17px;
  color: var(--danger);
}
</style>
