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

    <div v-if="episodes.length" class="reels">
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
      <h2 class="section-title">Episodes</h2>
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
    <ul v-else class="episodes-mgr__list">
      <li v-for="e in episodes" :key="e.id" class="episode-row">
        <span class="episode-row__no">
          S{{ String(e.season ?? 1).padStart(2, '0') }}·E{{ String(e.number).padStart(2, '0') }}
        </span>
        <span class="episode-row__title">{{ e.title || 'Untitled episode' }}</span>
        <span class="episode-row__count">
          {{ e.screenshotCount }} {{ e.screenshotCount === 1 ? 'cut' : 'cuts' }}
        </span>
        <span v-if="isSignedIn" class="episode-row__actions">
          <button
            type="button"
            class="btn btn--sm btn--ghost"
            :aria-label="`Edit episode ${e.number}`"
            @click="openEpisodeEdit(e)"
          >
            <Pencil :size="14" />
          </button>
          <button
            type="button"
            class="btn btn--sm btn--ghost btn--danger"
            :aria-label="`Delete episode ${e.number}`"
            @click="askEpisodeDelete(e)"
          >
            <Trash2 :size="14" />
          </button>
        </span>
      </li>
    </ul>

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
import { ArrowLeft, Heart, Images, Pencil, Plus, RefreshCw, Trash2 } from '@lucide/vue'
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
/* Episode titles can be long; let a reel shrink rather than push the row out. */
.reel__title {
  min-width: 0;
  max-width: 42vw;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
@media (hover: none) {
  .reel {
    height: 44px;
    padding: 0 14px;
  }
  .back-link {
    min-height: 44px;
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
.episodes-mgr__list {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--surface);
  overflow: hidden;
}
.episode-row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 40px;
  padding: 6px 12px;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
}
.episode-row:last-child {
  border-bottom: none;
}
.episode-row__no {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.episode-row__title {
  flex: 1;
  min-width: 0;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.episode-row__count {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.episode-row__actions {
  display: inline-flex;
  gap: 4px;
  flex-shrink: 0;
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
@media (hover: none) {
  .episode-row {
    min-height: 52px;
  }
}
</style>
