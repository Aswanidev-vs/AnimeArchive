import { ref } from 'vue'
import { api } from '~/services/api/client'
import type { Anime } from '~/services/api/types'

/* One shared index of series, loaded once, so plates can resolve a title
   without each card owning a copy of the data or a hardcoded name list. */
const anime = ref<Anime[]>([])
const loaded = ref(false)
let pending: Promise<Anime[]> | null = null

export function useAnimeIndex() {
  const load = () => {
    if (loaded.value) return Promise.resolve(anime.value)
    if (!pending) {
      pending = api.listAnime().then((list) => {
        anime.value = list
        loaded.value = true
        return list
      })
    }
    return pending
  }

  const find = (id: string) => anime.value.find((a) => a.id === id)
  const seriesName = (id: string) => find(id)?.title ?? 'Series'
  const seriesAlt = (id: string) => find(id)?.altTitle ?? ''

  return { anime, loaded, load, find, seriesName, seriesAlt }
}
