<template>
  <div class="gallery">
    <PageHeader
      kicker="Archive / Gallery"
      title="Gallery"
      :description="`${items.length} cuts in the vault`"
    >
      <template v-if="selected.size" #actions>
        <div class="selection">
          <span class="selection__count">{{ selected.size }} selected</span>
          <button class="btn btn--sm btn--ghost" @click="clearSelection">Clear</button>
        </div>
      </template>
    </PageHeader>

    <div class="gallery__toolbar">
      <FilterBar
        :anime-list="animeList"
        :tags="tags"
        :mode="viewMode"
        @update:filters="onFilters"
        @update:mode="viewMode = $event as any"
      />
    </div>

    <GalleryGrid
      :items="items"
      :loading="loading"
      :mode="viewMode"
      :selected="selected"
      @toggle-select="toggleSelect"
      @toggle-favourite="handleFav"
      @open="openViewer"
    />

    <ImageViewer
      v-if="viewerOpen"
      :items="items"
      :start-id="viewerStart"
      @close="viewerOpen = false"
      @deleted="onDeleted"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useGallery } from '~/composables/useGallery'
import { useAnimeQuery } from '~/services/api/queries'

const { items, loading, viewMode, selected, filters, toggleSelect, clearSelection, toggleFavourite } =
  useGallery()
const { data: animeData } = useAnimeQuery()
const animeList = computed(() => animeData.value ?? [])
const tags = computed(() => Array.from(new Set(items.value.flatMap((s) => s.tags))))
const viewerOpen = ref(false)
const viewerStart = ref('')

const onFilters = (f: any) => {
  filters.value = f
}
const handleFav = async (id: string) => {
  await toggleFavourite(id)
}
const openViewer = (id: string) => {
  viewerStart.value = id
  viewerOpen.value = true
}
const onDeleted = (id: string) => {
  if (selected.value.has(id)) {
    selected.value.delete(id)
    selected.value = new Set(selected.value)
  }
}
watch(items, (list) => {
  if (viewerOpen.value && !list.length) viewerOpen.value = false
})
</script>

<style scoped>
.gallery {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.gallery__toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
}
.selection {
  display: flex;
  align-items: center;
  gap: 8px;
}
.selection__count {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
}
</style>
