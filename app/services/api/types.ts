export interface User {
  id: string
  name: string
  avatarUrl?: string
  role: 'owner' | 'collaborator'
}

export type MediaType = 'series' | 'movie' | 'ova' | 'ona'

export interface Anime {
  id: string
  title: string
  mediaType?: MediaType
  altTitle?: string
  description?: string
  coverUrl: string
  screenshotCount: number
  episodeCount: number
  favourite: boolean
  updatedAt: string
  createdAt: string
}

export interface AnimeCreateInput {
  title: string
  altTitle?: string
  mediaType?: MediaType
  description?: string
  coverUrl?: string
}

export interface AnimeUpdateInput {
  title?: string
  altTitle?: string
  mediaType?: MediaType
  description?: string
  coverUrl?: string
  favourite?: boolean
  coverImageId?: string | null
}

export interface Episode {
  id: string
  animeId: string
  number: number
  title?: string
  season?: number
  airDate?: string | null
  screenshotCount: number
}

export interface EpisodeCreateInput {
  animeId: string
  season?: number
  number: number
  title?: string
  airDate?: string | null
}

export interface EpisodeUpdateInput {
  season?: number
  number?: number
  title?: string
  airDate?: string | null
}

export interface Tag {
  id: string
  name: string
}

export type ImageKind = 'screenshot' | 'artwork'

export interface Screenshot {
  id: string
  kind: ImageKind
  animeId: string
  episodeId?: string
  season?: number | null
  episodeNumber?: number | null
  episodeTitle?: string
  title?: string
  sceneTitle?: string
  characters: string[]
  tags: string[]
  notes?: string
  description?: string
  timecode?: string
  storage?: 'local' | 'drive'
  thumbUrl: string
  thumbGridUrl?: string
  customCoverUrl?: string
  originalUrl: string
  favourite: boolean
  uploadedBy: string
  uploadedByName?: string
  uploadedAt: string
  updatedAt: string
  viewedAt?: string
  width?: number
  height?: number
  mimeType?: string
  fileSize?: number | null
  durationSeconds?: number | null
}

export interface ScreenshotUpdate {
  title?: string
  episodeTitle?: string
  sceneTitle?: string
  notes?: string
  description?: string
  timecode?: string
  favourite?: boolean
  animeId?: string
  episodeId?: string | null
  seriesName?: string
  mediaType?: MediaType
  season?: number
  episodeNumber?: number
  coverUrl?: string
  characters?: string[] | string
  tags?: string[] | string
}

export interface ScreenshotFilters {
  animeId?: string
  episodeId?: string
  kind?: ImageKind
  favourite?: boolean
  tag?: string
  collectionId?: string
  media?: 'video' | 'audio' | 'image'
}

/** Opt-in paginated screenshot list (`?page=`); absent param keeps the plain array. */
export interface ScreenshotPage {
  items: Screenshot[]
  total: number
  page: number
  pageSize: number
  hasMore: boolean
}

export type CollectionVisibility = 'private' | 'shared'

export interface Collection {
  id: string
  name: string
  description?: string
  coverUrl?: string
  screenshotIds: string[]
  visibility: CollectionVisibility
  createdAt: string
  updatedAt: string
}

export interface CollectionCreateInput {
  name: string
  description?: string
  coverUrl?: string
  cover?: File | null
  visibility?: CollectionVisibility
}

export interface CollectionUpdateInput {
  name?: string
  description?: string
  coverUrl?: string
  cover?: File | null
  removeCover?: boolean
  visibility?: CollectionVisibility
}

export interface ApiToken {
  id: string
  name: string
  prefix: string
  createdAt: string
  lastUsedAt?: string | null
}

export interface ApiTokenCreated extends ApiToken {
  token: string
}

export interface StorageInfo {
  provider: string
  connected: boolean
  totalBytes: number
  usedBytes: number
  volumes: { name: string; usedBytes: number; totalBytes: number }[]
}

export interface UploadItem {
  id: string
  file: File
  previewUrl: string
  progress: number
  status: 'queued' | 'uploading' | 'done' | 'error'
  error?: string
  coverFile?: File
  coverPreviewUrl?: string
  coverError?: string
  metadata: UploadMetadata
  // Media uploads: filled by the browser transcode step before sending.
  poster?: Blob
  durationSeconds?: number
  width?: number
  height?: number
  transcoding?: boolean
}

export interface AppUser {
  id: number
  username: string
  isStaff: boolean
}

export interface MemberProfile {
  id: string
  username: string
  name: string
  avatarUrl: string
  role: 'owner' | 'collaborator'
}

export interface UserSession {
  id: string
  device: 'mobile' | 'desktop'
  current: boolean
  startedAt: string | null
  lastSeenAt: string | null
}

export interface SessionRevokeResult {
  revoked: number
  sessions: UserSession[]
}

export interface GoogleStatus {
  connected: boolean
  googleAccountId: string | null
  status: 'connected' | 'disconnected' | 'reauth_required' | 'not_connected'
  reauthRequired: boolean
  hasRefreshToken: boolean
}

export interface DriveQuota {
  connectionId: number
  googleAccountId: string
  limit: number | null
  usage: number
  usageInDrive: number
  remainingBytes: number | null
  isUnlimited: boolean
}

export interface SearchResult {
  type: 'screenshot' | 'anime' | 'collection' | 'tag'
  id: string
  title: string
  subtitle?: string
  thumbUrl?: string
}

export interface DeleteFailure {
  id: string
  code: string
  message: string
}

export interface BulkDeleteResult {
  deleted: string[]
  failed: DeleteFailure[]
}

export interface BulkFavouriteResult {
  updated: string[]
  missing: string[]
}

export type BulkTagMode = 'add' | 'remove'

export interface BulkTagResult {
  updated: string[]
  missing: string[]
  tags: string[]
  mode: BulkTagMode
}

export type DriveConnectionStatus = GoogleStatus['status']

export interface AdminMember {
  id: string
  username: string
  name: string
  role: User['role']
  isStaff: boolean
  drive: {
    status: DriveConnectionStatus
    connected: boolean
    reauthRequired: boolean
    lastSyncedAt: string | null
  }
}

export interface AdminDriveSync {
  connection: string
  syncType: 'full' | 'incremental'
  status: 'running' | 'completed' | 'failed'
  startedAt: string
  completedAt: string | null
  filesProcessed: number
  errorCount: number
  errorDetails: string
}

export interface AdminBackupJob {
  id: number
  imageId: string
  imageTitle: string
  destination: string
  status: 'queued' | 'running' | 'verified' | 'failed'
  attempts: number
  lastError: string
  createdAt: string
  completedAt: string | null
}

export interface AdminBackupSummary {
  total: number
  queued: number
  running: number
  verified: number
  failed: number
  latest: AdminBackupJob
  jobs: AdminBackupJob[]
}

export interface AdminMemberUpdate {
  role?: User['role']
  name?: string
  isStaff?: boolean
}

export interface BackupRequeueResult {
  requeued: number
}

export interface AdminOverview {
  counts: {
    cuts: number
    series: number
    episodes: number
    collections: number
    favourites: number
    members: number
  }
  storage: StorageInfo
  members: AdminMember[]
  recentUploads: Screenshot[]
  driveSync: AdminDriveSync | null
  driveSyncs: AdminDriveSync[]
  backups: AdminBackupSummary | null
}

export interface SystemStatus {
  status: 'ok' | 'degraded'
  database: 'ok' | 'error'
  checkedAt: string
}

export type ActivityKind = 'upload' | 'sync' | 'admin'

export interface ActivityEntry {
  id: string
  kind: ActivityKind
  title: string
  detail: string
  status: string
  actor: string
  createdAt: string
}

export interface ActivityPage {
  entries: ActivityEntry[]
  kind: string
  limit: number
  offset: number
  total: number
}

export interface WipeResult {
  deleted: number
  failed: DeleteFailure[]
}

export interface ImportSectionResult {
  created: number
  updated: number
}

export interface ImportFilesResult {
  stored: number
  existing: number
  failed: number
  coversStored: number
}

export interface ImportResult {
  anime: ImportSectionResult
  episodes: ImportSectionResult
  tags: ImportSectionResult
  collections: ImportSectionResult
  images: ImportSectionResult
  warnings: string[]
  /** Present only for full-archive (.zip) bundle imports. */
  files?: ImportFilesResult
}

export interface ExportSummary {
  format: string
  images: number
  totalBytes: number
}

export interface BundleExportProgress {
  stage: 'metadata' | 'bundling' | 'finalizing' | 'ready' | 'downloading' | 'error'
  done?: number
  total?: number
  loaded?: number
  totalBytes?: number
  filename?: string
  message?: string
}

export interface UploadMetadata {
  kind?: ImageKind
  mediaType?: MediaType
  animeId?: string
  seriesName?: string
  episodeId?: string
  season?: number
  episodeNumber?: number
  episodeTitle?: string
  title?: string
  sceneTitle?: string
  notes?: string
  description?: string
  timecode?: string
  audioType?: string
  coverUrl?: string
  characters?: string[] | string
  tags?: string[] | string
}
