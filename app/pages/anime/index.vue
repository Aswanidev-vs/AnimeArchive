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
    <div v-else-if="filtered.length" class="grid-shell">
      <div class="anime-grid">
        <AnimeCard v-for="a in filtered" :key="a.id" :anime="a" />
      </div>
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
import LoadingSkeleton from '~/components/ui/LoadingSkeleton.vue'
import EmptyState from '~/components/gallery/EmptyState.vue'

const { data: animeData, isPending: animePending, isError: animeFailed, refetch } = useAnimeQuery()
const list = computed(() => animeData.value ?? [])
const q = ref('')
const filtered = computed(() =>
  list.value.filter((a) => a.title.toLowerCase().includes(q.value.trim().toLowerCase())),
)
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
