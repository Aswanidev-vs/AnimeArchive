import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { keepPreviousData, useInfiniteQuery, useQuery, type QueryClient } from '@tanstack/vue-query'
import { api } from './client'
import type { ScreenshotFilters } from './types'

function normalizeFilters(filters: ScreenshotFilters): Record<string, string | boolean> {
  const normalized: Record<string, string | boolean> = {}
  if (filters.animeId) normalized.animeId = filters.animeId
  if (filters.episodeId) normalized.episodeId = filters.episodeId
  if (filters.kind) normalized.kind = filters.kind
  if (filters.favourite !== undefined) normalized.favourite = filters.favourite
  if (filters.tag) normalized.tag = filters.tag
  if (filters.collectionId) normalized.collectionId = filters.collectionId
  if (filters.media) normalized.media = filters.media
  return normalized
}

export const queryKeys = {
  screenshots: ['screenshots'] as const,
  screenshotsList: (filters: ScreenshotFilters = {}) =>
    ['screenshots', 'list', normalizeFilters(filters)] as const,
  // Infinite (paginated) variant must not share the plain-array cache entry:
  // TanStack stores one shape per key, so InfiniteData vs Screenshot[] collide.
  screenshotsInfiniteList: (filters: ScreenshotFilters = {}) =>
    ['screenshots', 'infinite', normalizeFilters(filters)] as const,
  anime: ['anime'] as const,
  animeDetail: (id: string) => ['anime', 'detail', id] as const,
  episodes: (animeId: string) => ['anime', 'detail', animeId, 'episodes'] as const,
  collections: ['collections'] as const,
  collection: (id: string) => ['collections', 'detail', id] as const,
  apiTokens: ['apiTokens'] as const,
  storage: ['storage'] as const,
  adminOverview: ['adminOverview'] as const,
  systemStatus: ['systemStatus'] as const,
  adminActivity: (kind: string, limit: number) => ['adminActivity', kind, limit] as const,
  session: ['session'] as const,
  members: ['members'] as const,
  appSessions: ['appSessions'] as const,
  google: ['google'] as const,
  googleStatus: ['google', 'status'] as const,
  googleQuota: ['google', 'quota'] as const,
}

export function useAnimeQuery() {
  return useQuery({ queryKey: queryKeys.anime, queryFn: () => api.listAnime() })
}

export function useAnimeDetailQuery(id: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => queryKeys.animeDetail(String(toValue(id)))),
    queryFn: () => api.getAnime(String(toValue(id))),
  })
}

export function useEpisodesQuery(animeId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => queryKeys.episodes(String(toValue(animeId)))),
    queryFn: () => api.listEpisodes(String(toValue(animeId))),
  })
}

export function useScreenshotsQuery(filters: MaybeRefOrGetter<ScreenshotFilters> = {}) {
  return useQuery({
    queryKey: computed(() => queryKeys.screenshotsList(toValue(filters))),
    queryFn: () => api.listScreenshots(toValue(filters)),
  })
}

export function useCollectionsQuery() {
  return useQuery({ queryKey: queryKeys.collections, queryFn: () => api.listCollections() })
}

export function useCollectionQuery(id: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => queryKeys.collection(String(toValue(id)))),
    queryFn: () => api.getCollection(String(toValue(id))),
  })
}

export function useApiTokensQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: queryKeys.apiTokens,
    queryFn: () => api.listApiTokens(),
    enabled: computed(() => Boolean(toValue(enabled))),
    staleTime: 0,
  })
}

export function useStorageQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: queryKeys.storage,
    queryFn: () => api.getStorageInfo(),
    enabled: computed(() => Boolean(toValue(enabled))),
  })
}

export function useAdminOverviewQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: queryKeys.adminOverview,
    queryFn: () => api.adminOverview(),
    enabled: computed(() => Boolean(toValue(enabled))),
  })
}

export function useSystemStatusQuery() {
  return useQuery({ queryKey: queryKeys.systemStatus, queryFn: () => api.systemStatus() })
}

export function useAdminActivityQuery(
  kind: MaybeRefOrGetter<string>,
  limit: MaybeRefOrGetter<number>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useInfiniteQuery({
    queryKey: computed(() => queryKeys.adminActivity(String(toValue(kind)), Number(toValue(limit)))),
    queryFn: ({ pageParam }) =>
      api.adminActivity(String(toValue(kind)), Number(toValue(limit)), pageParam),
    initialPageParam: 0,
    getNextPageParam: (lastPage) => {
      const next = lastPage.offset + lastPage.entries.length
      return lastPage.entries.length > 0 && next < lastPage.total ? next : undefined
    },
    enabled: computed(() => Boolean(toValue(enabled))),
    // Keep the current rows visible while a new filter or page loads
    // instead of flashing the empty/pending state.
    placeholderData: keepPreviousData,
  })
}

export function useSessionQuery() {
  return useQuery({
    queryKey: queryKeys.session,
    queryFn: async () => (await api.appSession()) ?? null,
    staleTime: Infinity,
    retry: false,
  })
}

export function useMembersQuery() {
  return useQuery({
    queryKey: queryKeys.members,
    queryFn: () => api.listMembers(),
    staleTime: 60_000,
  })
}

export function useAppSessionsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: queryKeys.appSessions,
    queryFn: () => api.listAppSessions(),
    enabled: computed(() => Boolean(toValue(enabled))),
    staleTime: 0,
  })
}

export function useGoogleStatusQuery(enabled: MaybeRefOrGetter<boolean>) {
  return useQuery({
    queryKey: queryKeys.googleStatus,
    queryFn: () => api.googleStatus(),
    enabled: computed(() => Boolean(toValue(enabled))),
    staleTime: 30_000,
  })
}

export function useGoogleQuotaQuery(enabled: MaybeRefOrGetter<boolean>) {
  return useQuery({
    queryKey: queryKeys.googleQuota,
    queryFn: () => api.driveStorage(),
    enabled: computed(() => Boolean(toValue(enabled))),
    staleTime: 30_000,
  })
}

export async function invalidateScreenshotData(queryClient: QueryClient) {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.screenshots }),
    queryClient.invalidateQueries({ queryKey: queryKeys.anime }),
    queryClient.invalidateQueries({ queryKey: queryKeys.collections }),
    queryClient.invalidateQueries({ queryKey: queryKeys.storage }),
  ])
}

export async function invalidateAnimeData(queryClient: QueryClient) {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.anime }),
    queryClient.invalidateQueries({ queryKey: queryKeys.screenshots }),
    queryClient.invalidateQueries({ queryKey: queryKeys.collections }),
    queryClient.invalidateQueries({ queryKey: queryKeys.adminOverview }),
    queryClient.invalidateQueries({ queryKey: queryKeys.storage }),
  ])
}

export async function invalidateCollectionData(queryClient: QueryClient) {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.collections }),
    queryClient.invalidateQueries({ queryKey: queryKeys.screenshots }),
    // Cover uploads/deletes move Drive bytes, so storage totals change too.
    queryClient.invalidateQueries({ queryKey: queryKeys.storage }),
  ])
}

export async function invalidateUploadData(queryClient: QueryClient) {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.screenshots }),
    queryClient.invalidateQueries({ queryKey: queryKeys.anime }),
    queryClient.invalidateQueries({ queryKey: queryKeys.collections }),
    queryClient.invalidateQueries({ queryKey: queryKeys.storage }),
  ])
}

export async function invalidateGoogleData(queryClient: QueryClient) {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.google }),
    queryClient.invalidateQueries({ queryKey: queryKeys.screenshots }),
    queryClient.invalidateQueries({ queryKey: queryKeys.storage }),
  ])
}

export async function toggleFavouriteAndInvalidate(queryClient: QueryClient, id: string) {
  const updated = await api.toggleFavourite(id)
  await queryClient.invalidateQueries({ queryKey: queryKeys.screenshots })
  return updated
}
