<template>
  <div v-if="loading" class="skeleton-grid">
    <LoadingSkeleton v-for="i in 8" :key="i" :aspect-ratio="mode === 'compact' ? '16 / 10' : '4 / 3'" />
  </div>

  <div v-else-if="!items.length" class="empty-wrap">
    <EmptyState
      title="No cuts here yet"
      description="Upload a screenshot and it will be filed here as a cut."
    >
      <NuxtLink to="/upload" class="btn btn--primary btn--sm">Upload screenshots</NuxtLink>
    </EmptyState>
  </div>

  <div
    v-else-if="mode === 'masonry'"
    ref="root"
    class="masonry"
    :style="{ '--cols': columnCount }"
  >
    <div v-for="(column, index) in columns" :key="index" class="masonry__col">
      <GalleryImageCard
        v-for="item in column"
        :key="item.id"
        :item="item"
        :selected="selected.has(item.id)"
        mode="masonry"
        @toggle-select="emit('toggle-select', $event)"
        @toggle-favourite="emit('toggle-favourite', $event)"
        @open="emit('open', $event)"
      />
    </div>
  </div>

  <div v-else :class="gridClass">
    <GalleryImageCard
      v-for="item in items"
      :key="item.id"
      :item="item"
      :selected="selected.has(item.id)"
      :mode="mode"
      @toggle-select="emit('toggle-select', $event)"
      @toggle-favourite="emit('toggle-favourite', $event)"
      @open="emit('open', $event)"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Screenshot } from '~/services/api/types'
import GalleryImageCard from './GalleryImageCard.vue'
import EmptyState from './EmptyState.vue'
import LoadingSkeleton from '~/components/ui/LoadingSkeleton.vue'
import { useAnimeIndex } from '~/composables/useAnimeIndex'

const props = defineProps<{
  items: Screenshot[]
  loading?: boolean
  mode?: 'masonry' | 'grid' | 'compact'
  selected: Set<string>
}>()

const emit = defineEmits<{
  'toggle-select': [id: string]
  'toggle-favourite': [id: string]
  open: [id: string]
}>()

const { load } = useAnimeIndex()
onMounted(load)

const root = ref<HTMLElement | null>(null)
const columnCount = ref(3)
let observer: ResizeObserver | null = null

const measure = () => {
  const width = root.value?.clientWidth ?? 0
  columnCount.value = width < 640 ? 2 : width < 1000 ? 2 : 3
}

onMounted(() => {
  measure()
  if (root.value) {
    observer = new ResizeObserver(measure)
    observer.observe(root.value)
  }
})
watch(root, (el) => {
  observer?.disconnect()
  observer = null
  if (!el) return
  measure()
  observer = new ResizeObserver(measure)
  observer.observe(el)
})
onBeforeUnmount(() => observer?.disconnect())

// Greedy shortest-column placement keeps columns even and preserves card ratios.
const columns = computed(() => {
  const buckets: Screenshot[][] = Array.from({ length: columnCount.value }, () => [])
  const heights = new Array<number>(columnCount.value).fill(0)
  for (const item of props.items) {
    const target = heights.indexOf(Math.min(...heights))
    buckets[target]!.push(item)
    const ratio = item.width && item.height ? item.height / item.width : 1.33
    heights[target]! += ratio + 0.34
  }
  return buckets
})

const gridClass = computed(() => (props.mode === 'compact' ? 'grid-compact' : 'grid-uniform'))
</script>

<style scoped>
.masonry {
  display: grid;
  grid-template-columns: repeat(var(--cols, 3), minmax(0, 1fr));
  gap: 20px 16px;
  align-items: start;
}
.masonry__col {
  display: flex;
  flex-direction: column;
  gap: 20px;
  min-width: 0;
}
.grid-uniform {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 20px;
}
.grid-compact {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 16px;
}
.skeleton-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 20px;
}
.empty-wrap {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
@media (max-width: 767px) {
  .masonry {
    gap: 16px 12px;
  }
  .masonry__col {
    gap: 16px;
  }
  .grid-uniform {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .grid-compact {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .skeleton-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
}
</style>
