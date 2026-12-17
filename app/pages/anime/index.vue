<template>
  <div class="anime-page">
    <PageHeader kicker="Index / Anime" title="Anime library" :description="`${list.length} series boards`">
      <template #actions>
        <label class="search-field">
          <Search :size="14" />
          <input v-model="q" class="search-field__input" placeholder="Search series" aria-label="Search series" />
        </label>
      </template>
    </PageHeader>

    <div v-if="animePending" class="anime-grid">
      <LoadingSkeleton v-for="i in 8" :key="i" aspect-ratio="2 / 3" />
    </div>
    <div v-else-if="filtered.length" class="anime-grid">
      <AnimeCard v-for="a in filtered" :key="a.id" :anime="a" />
    </div>
    <div v-else class="empty">
      <EmptyState title="No series match" :description="`Nothing in the index for “${q}”.`" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { Search } from '@lucide/vue'
import { useAnimeQuery } from '~/services/api/queries'
import LoadingSkeleton from '~/components/ui/LoadingSkeleton.vue'

const { data: animeData, isPending: animePending } = useAnimeQuery()
const list = computed(() => animeData.value ?? [])
const q = ref('')
const filtered = computed(() =>
  list.value.filter((a) => a.title.toLowerCase().includes(q.value.toLowerCase())),
)
</script>

<style scoped>
.anime-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 24px 20px;
}
.search-field {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 40px;
  padding: 0 12px;
  min-width: 220px;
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
@media (max-width: 767px) {
  .anime-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 20px 12px;
  }
  .search-field {
    width: 100%;
    min-width: 0;
  }
}
</style>
