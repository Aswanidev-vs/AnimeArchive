<template>
  <div class="anime-page">
    <PageHeader kicker="Index / Anime" title="Anime library" :description="`${list.length} series boards`">
      <template #actions>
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
        <NuxtLink to="/upload" class="btn btn--primary btn--sm">Upload screenshots</NuxtLink>
      </EmptyState>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { Search, RefreshCw } from '@lucide/vue'
import { useAnimeQuery } from '~/services/api/queries'
import type { Anime } from '~/services/api/types'
import {
  alphaBucket,
  collator,
  dateBucket,
  orderedGroupKeys,
  stamp,
  type SortDir,
} from '~/utils/explorer'
import LoadingSkeleton from '~/components/ui/LoadingSkeleton.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'
import ExplorerToolbar from '~/components/ui/ExplorerToolbar.vue'

const { data: animeData, isPending: animePending, isError: animeFailed, refetch } = useAnimeQuery()
const list = computed(() => animeData.value ?? [])
const q = ref('')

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
</style>
