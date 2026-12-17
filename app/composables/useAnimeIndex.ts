import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { api } from '~/services/api/client'
import { queryKeys } from '~/services/api/queries'

export function useAnimeIndex() {
  const query = useQuery({
    queryKey: queryKeys.anime,
    queryFn: () => api.listAnime(),
  })
  const anime = computed(() => query.data.value ?? [])

  const find = (id: string) => anime.value.find((item) => item.id === id)
  const seriesName = (id: string) => find(id)?.title ?? 'Series'
  const seriesAlt = (id: string) => find(id)?.altTitle ?? ''

  return { anime, find, seriesName, seriesAlt }
}
