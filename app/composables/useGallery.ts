import { computed, ref } from 'vue'
import { keepPreviousData, useInfiniteQuery, useQueryClient } from '@tanstack/vue-query'
import { api } from '~/services/api/client'
import { queryKeys } from '~/services/api/queries'
import type { Screenshot, ScreenshotFilters } from '~/services/api/types'

export type ViewMode = 'masonry' | 'grid' | 'compact'

const GALLERY_PAGE_SIZE = 60

export function useGallery() {
  const queryClient = useQueryClient()
  const viewMode = ref<ViewMode>('masonry')
  const selected = ref<Set<string>>(new Set())
  const filters = ref<ScreenshotFilters>({})

  // Infinite scroll over the opt-in paginated endpoint. The first page is 60
  // cuts regardless of archive size; further pages load on demand. Other
  // surfaces keep using the plain-array `useScreenshotsQuery`.
  const query = useInfiniteQuery({
    queryKey: computed(() => queryKeys.screenshotsInfiniteList(filters.value)),
    queryFn: ({ pageParam }) =>
      api.listScreenshotsPage(filters.value, pageParam, GALLERY_PAGE_SIZE),
    initialPageParam: 1,
    getNextPageParam: (lastPage) => (lastPage.hasMore ? lastPage.page + 1 : undefined),
    // Keep the current cuts visible while a new filter's first page loads
    // instead of flashing the empty/pending state.
    placeholderData: keepPreviousData,
  })
  const items = computed<Screenshot[]>(
    () => query.data.value?.pages.flatMap((page) => page.items) ?? [],
  )
  const total = computed(() => query.data.value?.pages[0]?.total ?? 0)
  const hasNextPage = computed(() => query.hasNextPage.value)
  const isFetchingNextPage = computed(() => query.isFetchingNextPage.value)
  const loadMore = () => {
    if (query.hasNextPage.value && !query.isFetchingNextPage.value) {
      void query.fetchNextPage()
    }
  }
  const loading = computed(() => query.isPending.value)
  const isError = computed(() => query.isError.value)
  const refetch = () => query.refetch()

  const toggleSelect = (id: string) => {
    if (selected.value.has(id)) selected.value.delete(id)
    else selected.value.add(id)
    selected.value = new Set(selected.value)
  }

  const clearSelection = () => { selected.value = new Set() }

  const toggleFavourite = async (id: string) => {
    const updated = await api.toggleFavourite(id)
    await queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
    return updated
  }

  return {
    items,
    total,
    hasNextPage,
    isFetchingNextPage,
    loadMore,
    loading,
    isError,
    refetch,
    viewMode,
    selected,
    filters,
    toggleSelect,
    clearSelection,
    toggleFavourite,
  }
}
