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
        <p v-if="anime.description" class="detail__desc">{{ anime.description }}</p>
        <div class="detail__stats">
          <span><b>{{ anime.screenshotCount }}</b> cuts</span>
          <span><b>{{ anime.episodeCount }}</b> episodes</span>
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

    <div class="section-head">
      <h2 v-if="episodes.length" class="section-title episodes-heading">
        <button
          type="button"
          class="episodes-capsule"
          aria-haspopup="dialog"
          @click="openEpisodeBrowser"
        >
          <ListVideo :size="15" aria-hidden="true" />
          <span>Episodes</span>
          <span class="episodes-capsule__count">{{ episodes.length }}</span>
          <span v-if="activeEpisodeItem" class="episodes-capsule__active">
            <span class="mono">S{{ String(activeEpisodeItem.season ?? 1).padStart(2, '0') }} ·
            E{{ String(activeEpisodeItem.number).padStart(2, '0') }}</span>
            <span v-if="activeEpisodeItem.title" class="episodes-capsule__title"> — {{ activeEpisodeItem.title }}</span>
          </span>
          <ChevronDown :size="14" aria-hidden="true" class="episodes-capsule__chevron" />
        </button>
      </h2>
      <h2 v-else class="section-title">Episodes</h2>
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
          @open="openViewer"
          @toggle-favourite="handleFav"
        />
      </section>
    </div>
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
        <textarea v-model="editDescription" class="field" rows="3" :disabled="seriesSaving" />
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
      :open="showEpisodeBrowser"
      :kicker="`${episodes.length} ${episodes.length === 1 ? 'episode' : 'episodes'}`"
      title="Episodes"
      @close="closeEpisodeBrowser"
    >
      <div class="ep-browser">
        <div class="ep-browser__toolbar">
          <label class="ep-browser__search">
            <span class="sr-only">Search episodes</span>
            <input
              v-model="episodeQuery"
              class="field"
              type="search"
              placeholder="Search number or title"
              @input="episodePage = 1"
            />
          </label>
          <button
            v-if="activeEpisode"
            type="button"
            class="btn btn--sm btn--ghost"
            @click="selectEpisode(null)"
          >
            <ListVideo :size="14" aria-hidden="true" />
            All cuts
          </button>
        </div>

        <p v-if="!filteredEpisodes.length" role="status" class="ep-browser__empty">
          No episodes match “{{ episodeQuery }}”.
        </p>
        <div v-else class="ep-browser__grid">
          <div
            v-for="e in pagedEpisodes"
            :key="e.id"
            class="ep-tile"
            :class="{ 'is-active': activeEpisode === e.id }"
          >
            <button
              type="button"
              class="ep-tile__select"
              :aria-current="activeEpisode === e.id ? 'true' : undefined"
              @click="selectEpisode(e.id)"
            >
              <span class="ep-tile__code">
                S{{ String(e.season ?? 1).padStart(2, '0') }} ·
                E{{ String(e.number).padStart(2, '0') }}
                <Check v-if="activeEpisode === e.id" :size="12" aria-hidden="true" />
              </span>
              <span class="ep-tile__title">{{ e.title || 'Untitled episode' }}</span>
              <span class="ep-tile__count">
                {{ e.screenshotCount }} {{ e.screenshotCount === 1 ? 'cut' : 'cuts' }}
              </span>
            </button>
            <div v-if="isSignedIn" class="ep-tile__actions">
              <button
                type="button"
                class="ep-tile__icon"
                :aria-label="`Edit episode ${e.number}`"
                @click="openEpisodeEdit(e)"
              >
                <Pencil :size="13" aria-hidden="true" />
              </button>
              <button
                type="button"
                class="ep-tile__icon ep-tile__icon--danger"
                :aria-label="`Delete episode ${e.number}`"
                @click="askEpisodeDelete(e)"
              >
                <Trash2 :size="13" aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
      </div>

      <template #actions>
        <span class="ep-browser__range" aria-live="polite">{{ episodeRange }}</span>
        <div v-if="episodePageCount > 1" class="ep-browser__pager">
          <button
            type="button"
            class="btn btn--sm btn--ghost"
            :disabled="currentEpisodePage <= 1"
            @click="episodePage = Math.max(1, currentEpisodePage - 1)"
          >
            Previous
          </button>
          <span class="ep-browser__page">{{ currentEpisodePage }} / {{ episodePageCount }}</span>
          <button
            type="button"
            class="btn btn--sm btn--ghost"
            :disabled="currentEpisodePage >= episodePageCount"
            @click="episodePage = Math.min(episodePageCount, currentEpisodePage + 1)"
          >
            Next
          </button>
        </div>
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
import { ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import {
  ArrowLeft,
  Check,
  ChevronDown,
  Heart,
  Images,
  ListVideo,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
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
import { animeNo, cutNo } from '~/utils/catalog'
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
const loading = computed(() => animePending.value || shotsPending.value)
const viewerOpen = ref(false)
const viewerStart = ref('')
const activeEpisode = ref<string | null>(null)
const activeEpisodeItem = computed(
  () => episodes.value.find((episode) => episode.id === activeEpisode.value) ?? null,
)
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

// Every slug starts with "CUT-", so an initial-letter bucket would put the whole
// series in one "C" group. Bucket Name by cut-number range instead.
const nameBucket = (id: string) => {
  const n = Number(String(id).replace(/\D/g, '') || 0)
  const low = Math.floor(n / 100) * 100
  return `CUT-${String(low).padStart(3, '0')}–${String(low + 99).padStart(3, '0')}`
}

const compareField = (a: Screenshot, b: Screenshot, field: SortField): number => {
  switch (field) {
    case 'name':
      return collator.compare(cutNo(a.id), cutNo(b.id))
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
  const rows = activeEpisode.value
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
    } else if (field === 'name') add(nameBucket(shot.id), shot)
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
const EPISODE_PAGE_SIZE = 12
const showEpisodeBrowser = ref(false)
const episodeQuery = ref('')
const episodePage = ref(1)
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
const episodePageCount = computed(() =>
  Math.max(1, Math.ceil(filteredEpisodes.value.length / EPISODE_PAGE_SIZE)),
)
const currentEpisodePage = computed(() =>
  Math.min(episodePage.value, episodePageCount.value),
)
const pagedEpisodes = computed(() => {
  const start = (currentEpisodePage.value - 1) * EPISODE_PAGE_SIZE
  return filteredEpisodes.value.slice(start, start + EPISODE_PAGE_SIZE)
})
const episodeRange = computed(() => {
  const total = filteredEpisodes.value.length
  if (!total) return '0 episodes'
  const start = (currentEpisodePage.value - 1) * EPISODE_PAGE_SIZE + 1
  const end = Math.min(currentEpisodePage.value * EPISODE_PAGE_SIZE, total)
  return `${start}–${end} of ${total} ${total === 1 ? 'episode' : 'episodes'}`
})
const openEpisodeBrowser = () => {
  if (!episodes.value.length) return
  episodeQuery.value = ''
  const activeIndex = episodes.value.findIndex((episode) => episode.id === activeEpisode.value)
  episodePage.value = activeIndex >= 0 ? Math.floor(activeIndex / EPISODE_PAGE_SIZE) + 1 : 1
  showEpisodeBrowser.value = true
}
const closeEpisodeBrowser = () => {
  showEpisodeBrowser.value = false
}
const selectEpisode = (id: string | null) => {
  activeEpisode.value = id
  showEpisodeBrowser.value = false
}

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
  showEpisodeBrowser.value = false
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
  showEpisodeBrowser.value = false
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
.episodes-capsule:hover {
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
.episodes-capsule__active {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.episodes-capsule__title {
  font-family: var(--font-sans);
}
.episodes-capsule__chevron {
  flex-shrink: 0;
  color: var(--text-muted);
}
@media (hover: none) {
  .episodes-capsule {
    min-height: 44px;
  }
  .back-link {
    min-height: 44px;
  }
}
.ep-browser {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.ep-browser__toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.ep-browser__search {
  flex: 1 1 180px;
  min-width: 0;
}
.ep-browser__search .field {
  width: 100%;
  height: 36px;
  font-size: 12px;
}
.ep-browser__empty {
  padding: 18px 0;
  font-size: 12px;
  line-height: 18px;
  color: var(--text-muted);
}
.ep-browser__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(112px, 1fr));
  gap: 8px;
}
.ep-tile {
  display: flex;
  flex-direction: column;
  min-width: 0;
  border: 1px solid var(--line);
  border-radius: var(--r-3);
  background: var(--elevated);
  transition:
    border-color var(--dur-1) var(--ease),
    background-color var(--dur-1) var(--ease);
}
.ep-tile:hover {
  border-color: var(--line-strong);
}
.ep-tile.is-active {
  border-color: var(--accent);
  background: var(--accent-soft);
}
.ep-tile__select {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  flex: 1;
  gap: 3px;
  width: 100%;
  min-width: 0;
  padding: 9px 10px 6px;
  border: 0;
  border-radius: inherit;
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;
}
.ep-tile__select:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
}
.ep-tile__code {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.ep-tile.is-active .ep-tile__code {
  color: var(--accent);
}
.ep-tile__title {
  max-width: 100%;
  font-size: 12px;
  font-weight: 500;
  line-height: 16px;
  color: var(--text);
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.ep-tile__count {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.ep-tile__actions {
  display: flex;
  justify-content: flex-end;
  gap: 2px;
  padding: 0 6px 6px;
}
.ep-tile__icon {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border: 0;
  border-radius: var(--r-2);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
}
.ep-tile__icon:hover {
  background: var(--raised);
  color: var(--text);
}
.ep-tile__icon--danger:hover {
  color: var(--danger);
}
.ep-browser__range {
  margin-right: auto;
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.ep-browser__pager {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  gap: 8px;
}
.ep-browser__page {
  padding: 0 4px;
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
@media (hover: none) {
  .ep-tile__icon {
    width: 44px;
    height: 44px;
  }
  .ep-browser__search .field {
    height: 44px;
  }
}
/* Phone footer: range gets its own line, Prev/page/Next share one equal row
   instead of wrapping raggedly under AppModal's generic full-width rule. */
@media (max-width: 479px) {
  .ep-browser__range {
    flex: 1 1 100%;
    margin-right: 0;
  }
  .ep-browser__pager {
    flex: 1 1 100%;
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
