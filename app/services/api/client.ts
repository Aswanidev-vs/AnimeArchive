/**
 * HTTP implementation of the archive `ApiClient`.
 *
 * The interface is unchanged from the mock it replaces, so every page and
 * composable keeps calling `api.*` and never learns where the data lives.
 */

import { apiBase, ensureCsrfToken, errorMessage, isNotFound, request, requestOrNull } from './http'
import { clearMediaCache } from '~/services/media/cache'
import type {
  ActivityPage,
  AdminDriveSync,
  AdminMember,
  AdminMemberUpdate,
  AdminOverview,
  Anime,
  AnimeCreateInput,
  AnimeUpdateInput,
  ApiToken,
  ApiTokenCreated,
  AppUser,
  BackupRequeueResult,
  BulkDeleteResult,
  BulkFavouriteResult,
  BulkTagMode,
  BulkTagResult,
  Collection,
  CollectionCreateInput,
  CollectionUpdateInput,
  DriveQuota,
  Episode,
  EpisodeCreateInput,
  EpisodeUpdateInput,
  BundleExportProgress,
  ExportSummary,
  GoogleStatus,
  ImportResult,
  MemberProfile,
  Screenshot,
  ScreenshotFilters,
  ScreenshotPage,
  ScreenshotUpdate,
  SearchResult,
  SessionRevokeResult,
  StorageInfo,
  SystemStatus,
  UploadItem,
  UserSession,
  WipeResult,
} from './types'

export interface ApiClient {
  listScreenshots(filters?: ScreenshotFilters): Promise<Screenshot[]>
  listScreenshotsPage(filters?: ScreenshotFilters, page?: number, pageSize?: number): Promise<ScreenshotPage>
  getScreenshot(id: string): Promise<Screenshot | null>
  updateScreenshot(id: string, patch: ScreenshotUpdate): Promise<Screenshot | null>
  deleteScreenshot(id: string): Promise<void>
  toggleFavourite(id: string): Promise<Screenshot | null>
  upload(item: UploadItem): Promise<Screenshot>
  listAnime(): Promise<Anime[]>
  getAnime(id: string): Promise<Anime | null>
  createAnime(data: AnimeCreateInput): Promise<Anime>
  updateAnime(id: string, patch: AnimeUpdateInput): Promise<Anime | null>
  deleteAnime(id: string): Promise<void>
  listEpisodes(animeId: string): Promise<Episode[]>
  createEpisode(data: EpisodeCreateInput): Promise<Episode>
  updateEpisode(id: string, patch: EpisodeUpdateInput): Promise<Episode | null>
  deleteEpisode(id: string): Promise<void>
  listCollections(): Promise<Collection[]>
  getCollection(id: string): Promise<Collection | null>
  createCollection(data: CollectionCreateInput): Promise<Collection>
  updateCollection(id: string, patch: CollectionUpdateInput): Promise<Collection | null>
  deleteCollection(id: string): Promise<void>
  addToCollection(collectionId: string, screenshotId: string): Promise<void>
  removeFromCollection(collectionId: string, screenshotId: string): Promise<void>
  search(query: string): Promise<SearchResult[]>
  getStorageInfo(): Promise<StorageInfo>
  appSession(): Promise<AppUser | null>
  appLogin(username: string, password: string): Promise<AppUser>
  appLogout(): Promise<void>
  listMembers(): Promise<MemberProfile[]>
  uploadProfileAvatar(file: File): Promise<MemberProfile>
  uploadCustomCover(id: string, file: File): Promise<Screenshot>
  removeCustomCover(id: string): Promise<Screenshot>
  removeProfileAvatar(): Promise<MemberProfile>
  listAppSessions(): Promise<UserSession[]>
  revokeOtherSessions(): Promise<SessionRevokeResult>
  revokeAppSession(id: string): Promise<SessionRevokeResult>
  appChangePassword(currentPassword: string, newPassword: string, confirmPassword: string): Promise<void>
  listApiTokens(): Promise<ApiToken[]>
  createApiToken(name: string): Promise<ApiTokenCreated>
  revokeApiToken(id: string): Promise<void>
  googleStatus(): Promise<GoogleStatus>
  googleLoginUrl(): Promise<string>
  googleDisconnect(): Promise<void>
  driveStorage(): Promise<DriveQuota>
  exportArchive(mode?: 'json' | 'zip', onProgress?: (loaded: number, total: number) => void): Promise<void>
  exportBundleWithProgress(onProgress: (event: BundleExportProgress) => void): Promise<void>
  exportBundleSummary(): Promise<ExportSummary>
  importArchive(file: File): Promise<ImportResult>
  bulkDeleteScreenshots(ids: string[]): Promise<BulkDeleteResult>
  bulkFavouriteScreenshots(ids: string[], favourite: boolean): Promise<BulkFavouriteResult>
  bulkTagScreenshots(ids: string[], tags: string[], mode: BulkTagMode): Promise<BulkTagResult>
  adminOverview(): Promise<AdminOverview>
  updateAdminMember(publicId: string, patch: AdminMemberUpdate): Promise<AdminMember>
  requeueBackups(ids?: number[]): Promise<BackupRequeueResult>
  triggerDriveSync(syncType?: 'full' | 'incremental'): Promise<AdminDriveSync>
  backfillThumbnails(onProgress?: (p: { done: number; total: number; message: string }) => void): Promise<{ done: number; total: number; message: string; status?: string; updated?: number; skipped?: number; failed?: number }>
  systemStatus(): Promise<SystemStatus>
  adminActivity(kind: string, limit: number, offset?: number): Promise<ActivityPage>
  wipeArchive(confirm: string): Promise<WipeResult>
}

/** Django filters reject `undefined`, `null` and empty strings, so drop them. */
function toQuery(filters: object): Record<string, string> {
  const query: Record<string, string> = {}
  for (const [key, value] of Object.entries(filters)) {
    if (value === undefined || value === null || value === '') continue
    query[key] = String(value)
  }
  return query
}

function asList(value: unknown): string[] | undefined {
  if (Array.isArray(value)) return value.map(String)
  if (typeof value === 'string') {
    return value.split(',').map((item) => item.trim()).filter(Boolean)
  }
  return undefined
}

function appendList(form: FormData, key: string, value: unknown) {
  const list = asList(value)
  if (list && list.length) form.append(key, JSON.stringify(list))
}

async function uploadWithProgress(item: UploadItem, form: FormData): Promise<Screenshot> {
  // Resolve the CSRF token before opening the request: cross-subdomain
  // deployments cannot read the API cookie, so the token comes from the
  // session/login response cached by http.ts.
  const token = await ensureCsrfToken()
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${apiBase()}/screenshots/`)
    xhr.withCredentials = true
    if (token) xhr.setRequestHeader('X-CSRFToken', token)
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        item.progress = Math.round((event.loaded / event.total) * 100)
      }
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as Screenshot)
        } catch {
          reject(new Error('The archive returned a response it could not read.'))
        }
        return
      }
      let message = `Upload failed (${xhr.status})`
      try {
        message = errorMessage({ data: JSON.parse(xhr.responseText) }, message)
      } catch {
        /* keep the status-code message */
      }
      reject(new Error(message))
    }
    xhr.onerror = () => reject(new Error('The archive could not be reached during upload.'))
    xhr.send(form)
  })
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

async function fetchBlobWithProgress(
  url: string,
  onProgress?: (loaded: number, total: number) => void,
): Promise<Blob> {
  const response = await fetch(url, { credentials: 'include' })
  if (!response.ok || !response.body) throw new Error(`Export failed (${response.status})`)
  const total = Number(response.headers.get('content-length')) || 0
  const reader = response.body.getReader()
  const chunks: BlobPart[] = []
  let loaded = 0
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    if (!value) continue
    chunks.push(value)
    loaded += value.length
    onProgress?.(loaded, total)
  }
  return new Blob(chunks, { type: response.headers.get('content-type') || undefined })
}

export const api: ApiClient = {
  async listScreenshots(filters = {}) {
    return await request<Screenshot[]>('/screenshots/', { query: toQuery(filters) })
  },

  async listScreenshotsPage(filters = {}, page = 1, pageSize = 60) {
    return await request<ScreenshotPage>('/screenshots/', {
      query: toQuery({ ...filters, page, pageSize }),
    })
  },

  async getScreenshot(id) {
    return await requestOrNull<Screenshot>(`/screenshots/${id}/`)
  },

  async updateScreenshot(id, patch) {
    const body: Record<string, unknown> = {}
    const writable = [
      'title',
      'episodeTitle',
      'sceneTitle',
      'notes',
      'description',
      'timecode',
      'favourite',
      'animeId',
      'episodeId',
      'seriesName',
      'mediaType',
      'season',
      'episodeNumber',
      'coverUrl',
    ] as const
    for (const key of writable) {
      if (patch[key] !== undefined) body[key] = patch[key]
    }
    const characters = asList(patch.characters)
    if (characters) body.characters = characters
    const tags = asList(patch.tags)
    if (tags) body.tags = tags

    try {
      return await request<Screenshot>(`/screenshots/${id}/`, { method: 'PATCH', body })
    } catch (error) {
      if (isNotFound(error)) return null
      throw error
    }
  },

  async deleteScreenshot(id) {
    await request(`/screenshots/${id}/`, { method: 'DELETE' })
  },

  async toggleFavourite(id) {
    try {
      return await request<Screenshot>(`/screenshots/${id}/toggle_favourite/`, { method: 'POST' })
    } catch (error) {
      if (isNotFound(error)) return null
      throw error
    }
  },

  async upload(item) {
    const form = new FormData()
    form.append('original', item.file, item.file.name || 'frame')

    const metadata = item.metadata ?? {}
    const kind = metadata.kind ?? 'screenshot'
    form.append('kind', kind)
    if (metadata.animeId) form.append('animeId', String(metadata.animeId))
    else if (metadata.seriesName) form.append('seriesName', String(metadata.seriesName))
    // Artworks belong to the series, not an episode reel: never send episode
    // fields for them even if the queue was switched from screenshot mode.
    if (kind === 'screenshot') {
      if (metadata.episodeId) form.append('episodeId', String(metadata.episodeId))
      else if (metadata.episodeNumber != null) {
        form.append('episodeNumber', String(metadata.episodeNumber))
      }
    }
    if (metadata.mediaType) form.append('mediaType', String(metadata.mediaType))
    if (metadata.coverUrl) form.append('coverUrl', String(metadata.coverUrl))
    if (kind === 'screenshot' && metadata.season != null) {
      form.append('season', String(metadata.season))
    }
    if (kind === 'screenshot' && metadata.episodeTitle) {
      form.append('episodeTitle', String(metadata.episodeTitle))
    }
    if (kind === 'screenshot' && metadata.timecode) {
      form.append('timecode', String(metadata.timecode))
    }
    for (const key of ['title', 'sceneTitle', 'notes', 'description'] as const) {
      if (metadata[key]) form.append(key, String(metadata[key]))
    }
    appendList(form, 'characters', metadata.characters)
    appendList(form, 'tags', metadata.tags)
    if (item.poster) form.append('poster', item.poster, 'poster.jpg')
    if (item.durationSeconds != null) form.append('durationSeconds', String(item.durationSeconds))
    if (item.width) form.append('width', String(item.width))
    if (item.height) form.append('height', String(item.height))

    return await uploadWithProgress(item, form)
  },

  async listAnime() {
    return await request<Anime[]>('/anime/')
  },

  async getAnime(id) {
    return await requestOrNull<Anime>(`/anime/${id}/`)
  },

  async createAnime(data) {
    return await request<Anime>('/anime/', { method: 'POST', body: data })
  },

  async updateAnime(id, patch) {
    try {
      return await request<Anime>(`/anime/${id}/`, { method: 'PATCH', body: patch })
    } catch (error) {
      if (isNotFound(error)) return null
      throw error
    }
  },

  async deleteAnime(id) {
    await request(`/anime/${id}/`, { method: 'DELETE' })
  },

  async listEpisodes(animeId) {
    return await request<Episode[]>(`/anime/${animeId}/episodes/`)
  },

  async createEpisode(data) {
    return await request<Episode>('/episodes/', { method: 'POST', body: data })
  },

  async updateEpisode(id, patch) {
    try {
      return await request<Episode>(`/episodes/${id}/`, { method: 'PATCH', body: patch })
    } catch (error) {
      if (isNotFound(error)) return null
      throw error
    }
  },

  async deleteEpisode(id) {
    await request(`/episodes/${id}/`, { method: 'DELETE' })
  },

  async listCollections() {
    return await request<Collection[]>('/collections/')
  },

  async getCollection(id) {
    return await requestOrNull<Collection>(`/collections/${id}/`)
  },

  async createCollection(data) {
    if (data.cover) {
      const form = new FormData()
      form.append('name', data.name)
      form.append('description', data.description ?? '')
      if (data.coverUrl !== undefined) form.append('coverUrl', data.coverUrl)
      if (data.visibility) form.append('visibility', data.visibility)
      form.append('cover', data.cover, data.cover.name || 'cover')
      return await request<Collection>('/collections/', { method: 'POST', body: form })
    }
    return await request<Collection>('/collections/', {
      method: 'POST',
      body: {
        name: data.name,
        description: data.description ?? '',
        coverUrl: data.coverUrl ?? '',
        ...(data.visibility ? { visibility: data.visibility } : {}),
      },
    })
  },

  async updateCollection(id, patch) {
    if (patch.cover) {
      const form = new FormData()
      if (patch.name !== undefined) form.append('name', patch.name)
      if (patch.description !== undefined) form.append('description', patch.description)
      if (patch.coverUrl !== undefined) form.append('coverUrl', patch.coverUrl)
      if (patch.visibility !== undefined) form.append('visibility', patch.visibility)
      form.append('cover', patch.cover, patch.cover.name || 'cover')
      try {
        return await request<Collection>(`/collections/${id}/`, { method: 'PATCH', body: form })
      } catch (error) {
        if (isNotFound(error)) return null
        throw error
      }
    }

    const body: Record<string, unknown> = {}
    if (patch.name !== undefined) body.name = patch.name
    if (patch.description !== undefined) body.description = patch.description
    if (patch.coverUrl !== undefined) body.coverUrl = patch.coverUrl
    if (patch.removeCover) body.removeCover = true
    if (patch.visibility !== undefined) body.visibility = patch.visibility

    try {
      return await request<Collection>(`/collections/${id}/`, { method: 'PATCH', body })
    } catch (error) {
      if (isNotFound(error)) return null
      throw error
    }
  },

  async deleteCollection(id) {
    await request(`/collections/${id}/`, { method: 'DELETE' })
  },

  async addToCollection(collectionId, screenshotId) {
    await request(`/collections/${collectionId}/add_image/`, {
      method: 'POST',
      body: { imageId: screenshotId },
    })
  },

  async removeFromCollection(collectionId, screenshotId) {
    await request(`/collections/${collectionId}/remove_image/`, {
      method: 'POST',
      body: { imageId: screenshotId },
    })
  },

  async search(query) {
    if (!query.trim()) return []
    return await request<SearchResult[]>('/search/', { query: { q: query.trim() } })
  },

  async getStorageInfo() {
    return await request<StorageInfo>('/storage/')
  },

  async appSession() {
    try {
      return await request<AppUser>('/auth/app-session/')
    } catch (error) {
      const statusCode = (error as { statusCode?: number; status?: number } | null)?.statusCode
        ?? (error as { statusCode?: number; status?: number } | null)?.status
      if (statusCode === 401) return null
      throw error
    }
  },

  async appLogin(username, password) {
    return await request<AppUser>('/auth/app-login/', {
      method: 'POST',
      body: { username, password },
    })
  },

  async appLogout() {
    try {
      await request('/auth/app-logout/', { method: 'POST' })
    } finally {
      // Cached media blobs are private Drive content; never leave them
      // behind for the next account on this browser, even if logout fails.
      await clearMediaCache()
    }
  },

  async listMembers() {
    return await request<MemberProfile[]>('/members/')
  },

  async uploadProfileAvatar(file) {
    const form = new FormData()
    form.append('avatar', file, file.name || 'avatar')
    return await request<MemberProfile>('/auth/profile/', { method: 'POST', body: form })
  },

  async removeProfileAvatar() {
    return await request<MemberProfile>('/auth/profile/', { method: 'DELETE' })
  },

  async uploadCustomCover(id, file) {
    const form = new FormData()
    form.append('file', file, file.name || 'cover')
    return await request<Screenshot>(`/screenshots/${id}/custom-cover/`, {
      method: 'POST',
      body: form,
    })
  },

  async removeCustomCover(id) {
    return await request<Screenshot>(`/screenshots/${id}/custom-cover/`, { method: 'DELETE' })
  },

  async listAppSessions() {
    return await request<UserSession[]>('/auth/app-sessions/')
  },

  async revokeOtherSessions() {
    return await request<SessionRevokeResult>('/auth/app-sessions/', { method: 'DELETE' })
  },

  async revokeAppSession(id) {
    return await request<SessionRevokeResult>(
      `/auth/app-sessions/${encodeURIComponent(id)}/`,
      { method: 'DELETE' },
    )
  },

  async appChangePassword(currentPassword, newPassword, confirmPassword) {
    await request('/auth/app-change-password/', {
      method: 'POST',
      body: { currentPassword, newPassword, confirmPassword },
    })
  },

  async listApiTokens() {
    return await request<ApiToken[]>('/auth/api-tokens/')
  },

  async createApiToken(name) {
    return await request<ApiTokenCreated>('/auth/api-tokens/', {
      method: 'POST',
      body: { name },
    })
  },

  async revokeApiToken(id) {
    await request(`/auth/api-tokens/${id}/`, { method: 'DELETE' })
  },

  async googleStatus() {
    const raw = await request<Record<string, any>>('/auth/google/status/')
    return {
      connected: Boolean(raw.connected),
      googleAccountId: raw.google_account_id ?? null,
      status: raw.status,
      reauthRequired: Boolean(raw.reauth_required),
      hasRefreshToken: Boolean(raw.has_refresh_token),
    }
  },

  async googleLoginUrl() {
    const raw = await request<{ authorization_url: string }>('/auth/google/login/')
    return raw.authorization_url
  },

  async googleDisconnect() {
    await request('/auth/google/disconnect/', { method: 'POST' })
  },

  async driveStorage() {
    const raw = await request<Record<string, any>>('/drive/storage/')
    return {
      connectionId: raw.connection_id,
      googleAccountId: raw.google_account_id,
      limit: raw.limit ?? null,
      usage: raw.usage ?? 0,
      usageInDrive: raw.usageInDrive ?? 0,
      remainingBytes: raw.remaining_bytes ?? null,
      isUnlimited: Boolean(raw.is_unlimited),
    }
  },

  async exportArchive(mode: 'json' | 'zip' = 'json', onProgress?: (loaded: number, total: number) => void) {
    const filename = `animearchive-export-${new Date().toISOString().slice(0, 10)}.${mode === 'zip' ? 'zip' : 'json'}`
    if (!onProgress) {
      const path = mode === 'zip' ? '/export/?mode=zip' : '/export/'
      saveBlob(await request<Blob>(path, { responseType: 'blob' }), filename)
      return
    }
    const path = mode === 'zip' ? '/export/?mode=zip' : '/export/'
    saveBlob(await fetchBlobWithProgress(`${apiBase()}${path}`, onProgress), filename)
  },

  async exportBundleWithProgress(onProgress) {
    const response = await fetch(`${apiBase()}/export/bundle-progress/`, {
      credentials: 'include',
    })
    if (!response.ok || !response.body) throw new Error(`Export failed (${response.status})`)
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    const readyBox: { value: (BundleExportProgress & { token?: string }) | null } = { value: null }
    const handleLine = (line: string) => {
      if (!line.trim()) return
      const event = JSON.parse(line) as BundleExportProgress & { token?: string }
      if (event.stage === 'error') throw new Error(event.message || 'Could not export the full archive.')
      onProgress(event)
      if (event.stage === 'ready') readyBox.value = event
    }
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() ?? ''
      for (const line of lines) handleLine(line)
    }
    buffer += decoder.decode()
    if (buffer.trim()) handleLine(buffer)
    if (!readyBox.value?.token) throw new Error('The archive bundle was not ready.')
    const blob = await fetchBlobWithProgress(
      `${apiBase()}/export/bundle-download/${readyBox.value.token}/`,
      (loaded, totalBytes) => onProgress({ stage: 'downloading', loaded, totalBytes }),
    )
    saveBlob(blob, readyBox.value.filename || 'animearchive-bundle.zip')
  },

  async exportBundleSummary() {
    return await request<ExportSummary>('/export/?mode=zip&summary=1')
  },

  async importArchive(file) {
    const form = new FormData()
    form.append('file', file, file.name)
    return await request<ImportResult>('/import/', { method: 'POST', body: form })
  },

  async bulkDeleteScreenshots(ids) {
    return await request<BulkDeleteResult>('/screenshots/bulk_delete/', {
      method: 'POST',
      body: { imageIds: ids },
    })
  },

  async bulkFavouriteScreenshots(ids, favourite) {
    return await request<BulkFavouriteResult>('/screenshots/bulk_favourite/', {
      method: 'POST',
      body: { imageIds: ids, favourite },
    })
  },

  async bulkTagScreenshots(ids, tags, mode) {
    return await request<BulkTagResult>('/screenshots/bulk_tag/', {
      method: 'POST',
      body: { imageIds: ids, tags, mode },
    })
  },

  async adminOverview() {
    return await request<AdminOverview>('/admin/overview/')
  },

  async updateAdminMember(publicId, patch) {
    return await request<AdminMember>(`/admin/members/${encodeURIComponent(publicId)}/`, {
      method: 'PATCH',
      body: patch,
    })
  },

  async requeueBackups(ids) {
    return await request<BackupRequeueResult>('/admin/backups/requeue/', {
      method: 'POST',
      body: ids ? { ids } : {},
    })
  },

  async triggerDriveSync(syncType = 'full') {
    return await request<AdminDriveSync>('/admin/drive/sync/', {
      method: 'POST',
      body: { syncType },
    })
  },

  async backfillThumbnails(onProgress?: (p: { done: number; total: number; message: string }) => void) {
    const base = apiBase()
    const token = await ensureCsrfToken()
    const headers: Record<string, string> = {}
    if (token) headers['X-CSRFToken'] = token
    const res = await fetch(`${base}/admin/thumbnails/backfill/`, {
      method: 'POST',
      credentials: 'include',
      headers,
    })
    if (!res.ok || !res.body) {
      throw new Error(`Backfill failed (${res.status})`)
    }
    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let last: { done: number; total: number; message: string; status?: string } = { done: 0, total: 0, message: '' }
    let sawDone = false
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() ?? ''
      for (const line of lines) {
        if (!line.trim()) continue
        try {
          const obj = JSON.parse(line)
          last = { ...last, ...obj }
          if (obj.status === 'done') sawDone = true
          onProgress?.({ done: last.done, total: last.total, message: last.message })
        } catch {
          /* ignore non-JSON lines */
        }
      }
    }
    if (buffer.trim()) {
      try {
        const obj = JSON.parse(buffer)
        last = { ...last, ...obj }
        if (obj.status === 'done') sawDone = true
        onProgress?.({ done: last.done, total: last.total, message: last.message })
      } catch {
        /* ignore */
      }
    }
    if (!sawDone) {
      throw new Error('Backfill stream ended without a completion line.')
    }
    return last
  },

  async systemStatus() {
    return await request<SystemStatus>('/status/')
  },

  async adminActivity(kind, limit, offset = 0) {
    return await request<ActivityPage>('/admin/activity/', {
      query: { kind, limit: String(limit), offset: String(offset) },
    })
  },

  async wipeArchive(confirm) {
    return await request<WipeResult>('/screenshots/wipe/', {
      method: 'POST',
      body: { confirm },
    })
  },
}
