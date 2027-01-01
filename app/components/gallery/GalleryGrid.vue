<template>
  <!-- Skeletons reuse the real column templates so nothing jumps on load. -->
  <div v-if="loading" ref="root" :class="gridClass" :style="gridStyle">
    <template v-if="mode === 'masonry'">
      <div v-for="n in columnCount" :key="n" class="masonry__col">
        <LoadingSkeleton v-for="i in 4" :key="i" aspect-ratio="4 / 3" />
      </div>
    </template>
    <template v-else>
      <LoadingSkeleton
        v-for="i in 8"
        :key="i"
        :aspect-ratio="mode === 'compact' ? '16 / 10' : '4 / 3'"
      />
    </template>
  </div>

  <div v-else-if="!items.length" class="empty-wrap">
    <EmptyState :title="emptyTitle" :description="emptyDescription">
      <slot name="empty-action">
        <NuxtLink v-if="editable" to="/upload" class="btn btn--primary btn--sm">Upload</NuxtLink>
      </slot>
    </EmptyState>
  </div>

  <div v-else-if="mode === 'masonry'" ref="root" class="masonry" :style="gridStyle">
    <div v-for="(column, index) in columns" :key="index" class="masonry__col">
      <GalleryImageCard
        v-for="item in column"
        :key="item.id"
        :item="item"
        :selected="selected.has(item.id)"
        :selectable="selectable"
        :editable="editable"
        :selecting="selecting"
        :use-custom-cover="useCustomCover"
        mode="masonry"
        @toggle-select="emit('toggle-select', $event)"
        @toggle-favourite="emit('toggle-favourite', $event)"
        @open="emit('open', $event)"
      />
    </div>
  </div>

  <div v-else ref="root" :class="gridClass" :style="gridStyle">
    <GalleryImageCard
      v-for="item in items"
      :key="item.id"
      :item="item"
      :selected="selected.has(item.id)"
      :selectable="selectable"
      :editable="editable"
      :selecting="selecting"
      :use-custom-cover="useCustomCover"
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

const props = withDefaults(
  defineProps<{
    items: Screenshot[]
    loading?: boolean
    mode?: 'masonry' | 'grid' | 'compact'
    selected: Set<string>
    selectable?: boolean
    editable?: boolean
    selecting?: boolean
    useCustomCover?: boolean
    emptyTitle?: string
    emptyDescription?: string
    maxColumns?: number
  }>(),
  {
    loading: false,
    mode: 'masonry',
    selectable: true,
    editable: true,
    selecting: false,
    useCustomCover: false,
    emptyTitle: 'No cuts here yet',
    emptyDescription: 'Upload a screenshot and it will be filed here as a cut.',
  },
)

const emit = defineEmits<{
  'toggle-select': [id: string]
  'toggle-favourite': [id: string]
  open: [id: string]
}>()

const root = ref<HTMLElement | null>(null)
const columnCount = ref(3)
const gaps = ref({ row: 20, col: 16 })
let observer: ResizeObserver | null = null

// Measured against the grid itself (not the viewport): the sidebar and the
// page gutters eat most of a tablet screen, so viewport breakpoints lie.
// The thresholds sit clear of the shell's own jumps so a one-pixel nudge never
// changes the column count: the rail band spans 632–943px and the expanded
// shell starts at 776px, so 600 and 1000 both sit outside the overlap and the
// counts hold across the 768 and 1080 boundaries. Four columns only once the
// content clears 1000px, so wide windows get fuller plates instead of three
// stretched ones.
const COLS_3_FROM = 600
const COLS_4_FROM = 1000
const measure = () => {
  const width = root.value?.clientWidth || window.innerWidth
  const natural = width < COLS_3_FROM ? 2 : width < COLS_4_FROM ? 3 : 4
  const cap = props.maxColumns && props.maxColumns > 0 ? props.maxColumns : 4
  columnCount.value = Math.max(1, Math.min(natural, cap))
  // Gutters follow the plate size too, so a two-column row does not sit tight.
  gaps.value = width < 420 ? { row: 16, col: 12 } : { row: 20, col: 16 }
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
watch(() => props.maxColumns, measure)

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

const gridClass = computed(() =>
  props.mode === 'masonry' ? 'masonry' : props.mode === 'compact' ? 'grid-compact' : 'grid-uniform',
)
const gridStyle = computed(() => ({
  '--cols': columnCount.value,
  '--gap-row': `${gaps.value.row}px`,
  '--gap-col': `${gaps.value.col}px`,
}))
</script>

<style scoped>
.masonry {
  display: grid;
  grid-template-columns: repeat(var(--cols, 3), minmax(0, 1fr));
  gap: var(--gap-row, 20px) var(--gap-col, 16px);
  align-items: start;
}
.masonry__col {
  display: flex;
  flex-direction: column;
  gap: var(--gap-row, 20px);
  min-width: 0;
}
.grid-uniform {
  display: grid;
  grid-template-columns: repeat(var(--cols, 3), minmax(0, 1fr));
  gap: var(--gap-row, 20px) var(--gap-col, 16px);
}
.grid-compact {
  display: grid;
  grid-template-columns: repeat(var(--cols, 3), minmax(0, 1fr));
  gap: var(--gap-col, 16px);
}
.empty-wrap {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
/* Grid cards carry a title, tags and counts under the frame, so a 140px
   column would ellipsise all of it. One column until the text has room. */
@media (max-width: 479px) {
  .grid-uniform {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
