<template>
  <div class="anime-page">
    <PageHeader kicker="Index / Anime" title="Anime library" :description="`${list.length} series boards`">
      <template #actions>
        <button v-if="isSignedIn" type="button" class="btn btn--primary btn--sm" @click="openCreate">
          <Plus :size="16" />
          New series
        </button>
        <label class="search-field">
          <Search :size="14" />
          <input
            v-model="q"
            class="search-field__input"
            placeholder="Search series"
            aria-label="Search series"
            autocomplete="off"
            spellcheck="false"
          />
        </label>
        <ExplorerToolbar
          v-model:sort-field="sortField"
          v-model:sort-dir="sortDir"
          v-model:group-by="groupBy"
          :sort-options="SORT_FIELDS"
          :group-options="GROUP_FIELDS"
        />
      </template>
    </PageHeader>

    <div v-if="animePending" class="grid-shell">
      <div class="anime-grid">
        <LoadingSkeleton v-for="i in 8" :key="i" aspect-ratio="2 / 3" />
      </div>
    </div>
    <div v-else-if="animeFailed" class="empty">
      <EmptyState
        tone="error"
        title="Couldn’t load the library"
        description="The archive API did not answer. Every board is still safe — try again in a moment."
      >
        <button type="button" class="btn btn--sm" @click="refetch()">
          <RefreshCw :size="14" />
          Try again
        </button>
      </EmptyState>
    </div>
    <div v-else-if="filtered.length && groupBy === 'none'" class="grid-shell">
      <div class="anime-grid">
        <AnimeCard v-for="a in filtered" :key="a.id" :anime="a" />
      </div>
    </div>
    <div v-else-if="filtered.length" class="lib-groups">
      <section v-for="group in grouped" :key="`${groupBy}:${group.key}`" class="lib-group">
        <header class="lib-group__head">
          <h2 class="lib-group__title">{{ group.key }}</h2>
          <span class="code">{{ group.items.length }}</span>
        </header>
        <div class="grid-shell">
          <div class="anime-grid">
            <AnimeCard v-for="a in group.items" :key="a.id" :anime="a" />
          </div>
        </div>
      </section>
    </div>
    <div v-else class="empty">
      <EmptyState
        v-if="q.trim()"
        title="No series match"
        :description="`Nothing in the index for “${q.trim()}”.`"
      >
        <button type="button" class="btn btn--sm" @click="q = ''">Clear search</button>
      </EmptyState>
      <EmptyState
        v-else
        title="No series boards yet"
        description="Upload a screenshot and its series board is created for you."
      >
        <NuxtLink v-if="isSignedIn" to="/upload" class="btn btn--primary btn--sm">Upload</NuxtLink>
      </EmptyState>
    </div>

    <AppModal :open="showCreate" kicker="Series" title="New series" @close="closeCreate">
      <label class="form-row">
        <span class="form-label">Title</span>
        <input v-model="newTitle" class="field" placeholder="e.g. Neon Kowloon" :disabled="creating" />
      </label>
      <label class="form-row">
        <span class="form-label">Alternative title</span>
        <input v-model="newAltTitle" class="field" placeholder="Optional romaji or alias" :disabled="creating" />
      </label>
      <label class="form-row">
        <span class="form-label">Type</span>
        <select v-model="newMediaType" class="field" :disabled="creating">
          <option value="series">Series</option>
          <option value="movie">Movie</option>
          <option value="ova">OVA</option>
          <option value="ona">ONA</option>
        </select>
      </label>
      <label class="form-row">
        <span class="form-label">Description</span>
        <textarea v-model="newDescription" class="field" rows="3" :disabled="creating" @blur="newDescription = formatDescription(newDescription)" />
      </label>
      <label class="form-row">
        <span class="form-label">Cover URL</span>
        <input v-model="newCoverUrl" class="field" placeholder="https://…" :disabled="creating" />
      </label>
      <p v-if="createError" class="form-error" role="alert">{{ createError }}</p>
      <template #actions>
        <button type="button" class="btn btn--ghost" :disabled="creating" @click="closeCreate">Cancel</button>
        <button
          type="button"
          class="btn btn--primary"
          :disabled="!newTitle.trim() || creating"
          @click="createSeries"
        >
          {{ creating ? 'Creating…' : 'Create series' }}
        </button>
      </template>
    </AppModal>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import { Search, RefreshCw, Plus } from '@lucide/vue'
import { api } from '~/services/api/client'
import { errorMessage } from '~/services/api/http'
import { queryKeys, useAnimeQuery } from '~/services/api/queries'
import type { Anime, MediaType } from '~/services/api/types'
import {
  alphaBucket,
  collator,
  dateBucket,
  orderedGroupKeys,
  stamp,
  type SortDir,
} from '~/utils/explorer'
import AppModal from '~/components/ui/AppModal.vue'
import LoadingSkeleton from '~/components/ui/LoadingSkeleton.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'
import ExplorerToolbar from '~/components/ui/ExplorerToolbar.vue'
import { useAuth } from '~/composables/useAuth'
import { formatDescription } from '~/utils/description'

const router = useRouter()
const queryClient = useQueryClient()
const { isSignedIn } = useAuth()
const { data: animeData, isPending: animePending, isError: animeFailed, refetch } = useAnimeQuery()
const list = computed(() => animeData.value ?? [])
const q = ref('')

const showCreate = ref(false)
const newTitle = ref('')
const newAltTitle = ref('')
const newMediaType = ref<MediaType>('series')
const newDescription = ref('')
const newCoverUrl = ref('')
const creating = ref(false)
const createError = ref('')

const resetCreate = () => {
  newTitle.value = ''
  newAltTitle.value = ''
  newMediaType.value = 'series'
  newDescription.value = ''
  newCoverUrl.value = ''
  createError.value = ''
}
const openCreate = () => {
  if (!isSignedIn.value) return
  resetCreate()
  showCreate.value = true
}
const closeCreate = () => {
  if (creating.value) return
  showCreate.value = false
  resetCreate()
}
const createSeries = async () => {
  if (!isSignedIn.value || !newTitle.value.trim() || creating.value) return
  creating.value = true
  createError.value = ''
  try {
    const created = await api.createAnime({
      title: newTitle.value.trim(),
      altTitle: newAltTitle.value.trim(),
      mediaType: newMediaType.value,
      description: newDescription.value,
      coverUrl: newCoverUrl.value.trim(),
    })
    await queryClient.invalidateQueries({ queryKey: queryKeys.anime })
    showCreate.value = false
    resetCreate()
    await router.push(`/anime/${created.id}`)
  } catch (error) {
    createError.value = errorMessage(error, 'Could not create the series.')
  } finally {
    creating.value = false
  }
}

type LibrarySort = 'title' | 'modified' | 'created' | 'type'
type LibraryGroup = 'none' | LibrarySort

const SORT_FIELDS: { value: LibrarySort; label: string }[] = [
  { value: 'title', label: 'Title' },
  { value: 'modified', label: 'Date modified' },
  { value: 'created', label: 'Date created' },
  { value: 'type', label: 'Type' },
]
const GROUP_FIELDS: { value: LibraryGroup; label: string }[] = [
  { value: 'none', label: 'None' },
  ...SORT_FIELDS,
]
const sortField = ref<LibrarySort>('modified')
const sortDir = ref<SortDir>('desc')
const groupBy = ref<LibraryGroup>('none')

const MEDIA_TYPE_LABELS: Record<string, string> = {
  series: 'Series',
  movie: 'Movie',
  ova: 'OVA',
  ona: 'ONA',
}
const typeLabel = (anime: Anime) => MEDIA_TYPE_LABELS[anime.mediaType || 'series'] ?? 'Series'

const compareField = (a: Anime, b: Anime, field: LibrarySort): number => {
  switch (field) {
    case 'title':
      return collator.compare(a.title, b.title)
    case 'modified':
      return stamp(a.updatedAt) - stamp(b.updatedAt)
    case 'created':
      return stamp(a.createdAt) - stamp(b.createdAt)
    default:
      return collator.compare(typeLabel(a), typeLabel(b))
  }
}

// Default is Date modified descending, matching the API's own `-updated_at`
// order so the first paint stays put; ties fall back to title.
const filtered = computed(() => {
  const term = q.value.trim().toLowerCase()
  const rows = list.value.filter((a) => a.title.toLowerCase().includes(term))
  const direction = sortDir.value === 'asc' ? 1 : -1
  return [...rows].sort(
    (a, b) =>
      direction * compareField(a, b, sortField.value) ||
      a.title.localeCompare(b.title, undefined, { sensitivity: 'base' }),
  )
})

type SeriesGroup = { key: string; items: Anime[] }

const grouped = computed<SeriesGroup[]>(() => {
  const rows = filtered.value
  const field = groupBy.value
  if (field === 'none' || !rows.length) return []
  const buckets = new Map<string, Anime[]>()
  const add = (key: string, anime: Anime) => {
    const bucket = buckets.get(key)
    if (bucket) bucket.push(anime)
    else buckets.set(key, [anime])
  }
  for (const anime of rows) {
    if (field === 'modified') add(dateBucket(anime.updatedAt), anime)
    else if (field === 'created') add(dateBucket(anime.createdAt), anime)
    else if (field === 'type') add(typeLabel(anime), anime)
    else add(alphaBucket(anime.title), anime)
  }
  const kind = field === 'title' ? 'alpha' : field === 'type' ? 'value' : 'date'
  return orderedGroupKeys(buckets, kind, sortDir.value).map((key) => ({
    key,
    items: buckets.get(key) ?? [],
  }))
})
</script>

<style scoped>
/* The grid measures its own column instead of guessing from the viewport: the
   rail and page gutters shift with the shell, so a viewport breakpoint lands
   mid-band and flips columns on a one-pixel nudge. Phones hold two columns;
   from 560px the grid fills with compact poster tracks (~170–230px wide) so
   wide windows get more cards instead of four oversized ones. */
.grid-shell {
  container-type: inline-size;
}
.anime-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px 12px;
}
@container (min-width: 560px) {
  .anime-grid {
    grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
    gap: 24px 20px;
  }
}
.search-field {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 40px;
  padding: 0 12px;
  min-width: 220px;
  max-width: 100%;
  border: 1px solid var(--line);
  border-radius: var(--radius-field);
  background: var(--surface);
  color: var(--text-muted);
  transition: border-color var(--dur-1) var(--ease);
}
.search-field:focus-within {
  border-color: var(--accent);
}
.search-field__input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text);
  font-size: 13px;
}
.empty {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
.lib-groups {
  display: flex;
  flex-direction: column;
  gap: 22px;
}
.lib-group__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 8px;
  margin-bottom: 12px;
  border-bottom: 1px solid var(--line);
}
.lib-group__title {
  font-family: var(--font-display);
  font-size: 15px;
  line-height: 20px;
  font-weight: 600;
  color: var(--text-2);
  overflow-wrap: anywhere;
}
@media (hover: none) {
  .search-field {
    height: 44px;
  }
}
@media (max-width: 767px) {
  .search-field {
    width: 100%;
    min-width: 0;
  }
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
.form-error {
  font-size: 12px;
  line-height: 17px;
  color: var(--danger);
}
</style>
