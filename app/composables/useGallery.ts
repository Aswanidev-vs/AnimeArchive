import { computed, ref } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { api } from '~/services/api/client'
import { queryKeys } from '~/services/api/queries'
import type { Screenshot, ScreenshotFilters } from '~/services/api/types'

export type ViewMode = 'masonry' | 'grid' | 'compact'

export function useGallery() {
  const queryClient = useQueryClient()
  const viewMode = ref<ViewMode>('masonry')
  const selected = ref<Set<string>>(new Set())
  const filters = ref<ScreenshotFilters>({})

  const query = useQuery({
    queryKey: computed(() => queryKeys.screenshotsList(filters.value)),
    queryFn: () => api.listScreenshots(filters.value),
  })
  const items = computed<Screenshot[]>(() => query.data.value ?? [])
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
