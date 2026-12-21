import { QueryCache, QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { isApiUnreachable } from '~/services/api/http'

function errorStatus(error: unknown): number | undefined {
  const value = error as { statusCode?: number; status?: number } | null
  return value?.statusCode ?? value?.status
}

export default defineNuxtPlugin((nuxtApp) => {
  const queryClient = new QueryClient({
    queryCache: new QueryCache({
      onError: (error) => {
        if (!isApiUnreachable(error)) return
        window.dispatchEvent(
          new CustomEvent<string>('aa:api-unreachable', { detail: error.message }),
        )
      },
    }),
    defaultOptions: {
      queries: {
        // Catalogue data changes only through this app's own mutations, which
        // invalidate explicitly — a five-minute freshness window keeps repeat
        // navigations off the API (request-budget friendly on Edge hosting)
        // without serving stale lists after edits.
        staleTime: 300_000,
        gcTime: 30 * 60_000,
        refetchOnWindowFocus: false,
        retry: (failureCount, error) => {
          if (isApiUnreachable(error)) return false
          const status = errorStatus(error)
          if (status && status >= 400 && status < 500) return false
          return failureCount < 1
        },
      },
      mutations: { retry: false },
    },
  })

  nuxtApp.vueApp.use(VueQueryPlugin, { queryClient })
  return { provide: { queryClient } }
})
