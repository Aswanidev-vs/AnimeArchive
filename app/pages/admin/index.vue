<template>
  <div class="admin">
    <PageHeader
      kicker="Archive / Admin"
      title="Admin overview"
      description="What the archive holds, where the bytes live, and who can reach them"
    >
      <template #actions>
        <a v-if="isStaff" :href="adminUrl" class="btn btn--primary" target="_blank" rel="noopener">
          <ShieldCheck :size="16" />
          Open Django admin
          <ExternalLink :size="14" />
        </a>
      </template>
    </PageHeader>

    <p v-if="sessionPending" class="admin__loading" role="status">Checking session…</p>

    <!-- Staff-only surface: explain the gate instead of firing a 403 request -->
    <section v-else-if="!isStaff" class="state-panel">
      <EmptyState
        title="Staff only"
        :description="
          isSignedIn
            ? 'This account is not an admin. Ask an owner to grant admin access.'
            : 'Sign in with a staff account to open the admin console.'
        "
      >
        <NuxtLink v-if="!isSignedIn" to="/settings" class="btn btn--primary btn--sm">
          Sign in
        </NuxtLink>
        <NuxtLink v-else to="/gallery" class="btn btn--sm">Back to the gallery</NuxtLink>
      </EmptyState>
    </section>

    <!-- One failed query makes every figure lie, so report it once and retry -->
    <section v-else-if="failed" class="state-panel" aria-live="polite">
      <EmptyState
        tone="error"
        title="The overview did not answer"
        description="The archive API could not be reached, so these figures would be wrong. Your cuts are safe — try again in a moment."
      >
        <button type="button" class="btn btn--sm" @click="refetch()">
          <RefreshCw :size="14" />
          Try again
        </button>
      </EmptyState>
    </section>

    <p v-else-if="!overview" class="admin__loading" role="status">Loading overview…</p>

    <template v-else>
      <div class="stats-shell">
        <div class="stats">
          <article v-for="s in statItems" :key="s.label" class="stat">
            <span class="stat__icon"><component :is="s.icon" :size="18" /></span>
            <span class="stat__value">{{ String(s.value).padStart(2, '0') }}</span>
            <span class="stat__label">{{ s.label }}</span>
            <span class="stat__note">{{ s.note }}</span>
          </article>
        </div>
      </div>

      <div class="admin__grid">
        <section class="panel card">
          <header class="card__head">
            <h2 class="card__title">Storage</h2>
            <span class="label">{{ overview.storage.provider }}</span>
          </header>

          <div class="storage__head">
            <span class="storage__used">{{ formatBytes(overview.storage.usedBytes) }}</span>
            <span class="storage__total">
              <template v-if="storageHasQuota">
                of {{ formatBytes(overview.storage.totalBytes) }} · {{ usedPct }}% used
              </template>
              <template v-else>capacity unknown</template>
            </span>
          </div>
          <div v-if="storageHasQuota" class="storage__bar">
            <span class="storage__fill" :style="{ transform: `scaleX(${usedRatio})` }" />
          </div>

          <div class="rows">
            <div class="row">
              <span class="row__key">Status</span>
              <span class="row__val row__val--inline">
                <span class="dot" :class="{ 'dot--off': !overview.storage.connected }" />
                {{ overview.storage.connected ? 'Connected' : 'Disconnected' }}
              </span>
            </div>
          </div>

          <div v-if="overview.storage.volumes.length" class="volumes">
            <div v-for="volume in overview.storage.volumes" :key="volume.name" class="volume">
              <div class="volume__head">
                <span>{{ volume.name }}</span>
                <span v-if="volume.totalBytes > 0">
                  {{ formatBytes(volume.usedBytes) }} / {{ formatBytes(volume.totalBytes) }}
                </span>
                <span v-else>{{ formatBytes(volume.usedBytes) }} · capacity unknown</span>
              </div>
              <div class="volume__bar">
                <span
                  class="volume__fill"
                  :style="{ transform: `scaleX(${volume.totalBytes > 0 ? Math.min(1, volume.usedBytes / volume.totalBytes) : 0})` }"
                />
              </div>
            </div>
          </div>
        </section>

        <section class="panel card">
          <header class="card__head">
            <h2 class="card__title">Members</h2>
            <span class="label">{{ overview.members.length }} {{ overview.members.length === 1 ? 'account' : 'accounts' }}</span>
          </header>

          <ul v-if="overview.members.length" class="members">
            <li v-for="member in overview.members" :key="member.id" class="member">
              <div class="member__who">
                <span class="member__name">
                  {{ member.name }}
                  <span class="member__handle">@{{ member.username }}</span>
                </span>
                <span class="member__meta">
                  {{ member.role }}{{ member.isStaff ? ' · admin' : '' }}
                </span>
              </div>
              <div class="member__drive">
                <span class="dot" :class="driveDotClass(member.drive)" />
                <span class="member__drive-text">
                  {{ driveLabel(member.drive) }}
                  <span v-if="member.drive.lastSyncedAt" class="member__drive-meta">
                    Synced {{ shortDate(member.drive.lastSyncedAt) }}
                  </span>
                </span>
              </div>
              <button
                v-if="isStaff"
                type="button"
                class="btn btn--sm btn--ghost member__edit"
                :aria-label="`Edit member ${member.username}`"
                @click="openMemberEdit(member)"
              >
                <Pencil :size="14" />
                Edit
              </button>
            </li>
          </ul>
          <p v-else class="card__note">No member profiles exist yet.</p>

          <p class="card__note">
            Drive state is read from each member's own connection; tokens and OAuth states stay
            out of this page and live only in Django admin.
          </p>
        </section>

        <section v-if="overview.recentUploads.length" class="panel card card--wide">
          <header class="card__head">
            <h2 class="card__title">Recent uploads</h2>
            <NuxtLink to="/recent" class="section-link">View all <ArrowUpRight :size="13" /></NuxtLink>
          </header>
          <ul class="uploads">
            <li v-for="cut in overview.recentUploads" :key="cut.id" class="upload">
              <span class="upload__thumb">
                <img v-if="cut.thumbUrl" :src="cut.thumbUrl" alt="" loading="lazy" />
              </span>
              <div class="upload__text">
                <NuxtLink :to="`/anime/${cut.animeId}`" class="upload__title">
                  {{ cut.title || 'Untitled cut' }}
                </NuxtLink>
                <span class="upload__meta">
                  {{ mediaNo(cut) }} · {{ cut.uploadedByName || 'unknown' }} · {{ shortDate(cut.uploadedAt) }}
                </span>
              </div>
            </li>
          </ul>
        </section>

        <section class="panel card card--wide">
          <header class="card__head">
            <h2 class="card__title">Drive sync</h2>
            <span class="label">
              {{ overview.driveSyncs.length ? `${overview.driveSyncs.length} recent` : 'No syncs yet' }}
            </span>
          </header>
          <div class="console-actions">
            <button
              type="button"
              class="btn btn--sm btn--primary"
              :disabled="!canSync || syncing"
              @click="runDriveSync"
            >
              <RefreshCw :size="14" />
              {{ syncing ? 'Syncing…' : 'Sync now' }}
            </button>
            <button
              type="button"
              class="btn btn--sm btn--ghost"
              :disabled="backfilling"
              @click="runBackfillThumbnails"
            >
              {{ backfilling ? 'Backfilling…' : 'Backfill thumbnails' }}
            </button>
            <div v-if="backfilling" class="backfill-progress">
              <div class="backfill-progress__bar">
                <div
                  class="backfill-progress__fill"
                  :style="{ width: backfillTotal ? `${Math.round((backfillProgress / backfillTotal) * 100)}%` : '0%' }"
                />
              </div>
              <span class="backfill-progress__label">
                {{ backfillProgress }} / {{ backfillTotal }} — {{ backfillMessage }}
              </span>
              <span class="sr-only" role="status" aria-live="polite">{{ backfillTotal === 0 ? backfillMessage : '' }}</span>
            </div>
            <span v-if="!ownDriveConnected" class="card__note">
              Connect your Google Drive in Settings to run a sync.
            </span>
          </div>
          <p v-if="syncNotice" class="form-note" role="status">{{ syncNotice }}</p>
          <p v-if="syncError" class="form-error" role="alert">{{ syncError }}</p>
          <p v-if="backfillNotice" class="form-note" role="status">{{ backfillNotice }}</p>
          <p v-if="backfillError" class="form-error" role="alert">{{ backfillError }}</p>
          <ul v-if="overview.driveSyncs.length" class="jobs">
            <li v-for="(sync, i) in overview.driveSyncs" :key="`${sync.startedAt}-${i}`" class="job">
              <div class="job__main">
                <span class="job__title">{{ sync.connection }} · {{ sync.syncType }}</span>
                <span class="job__meta">
                  {{ shortDate(sync.startedAt) }} · {{ sync.filesProcessed }} files ·
                  {{ sync.errorCount }} errors
                </span>
                <span v-if="sync.errorDetails" class="job__error">{{ sync.errorDetails }}</span>
              </div>
              <span class="job__status" :class="`job__status--${sync.status}`">{{ sync.status }}</span>
            </li>
          </ul>
          <p v-else class="card__note">
            No Drive syncs recorded yet. Sync now reconciles your ScreenshotLibrary folder with the
            gallery.
          </p>
        </section>

        <section class="panel card card--wide">
          <header class="card__head">
            <h2 class="card__title">Backup jobs</h2>
            <span class="label">{{ overview.backups ? `${overview.backups.total} total` : 'No jobs' }}</span>
          </header>
          <template v-if="overview.backups">
            <div class="rows">
              <div class="row">
                <span class="row__key">Verified</span>
                <span class="row__val">{{ overview.backups.verified }}</span>
              </div>
              <div class="row">
                <span class="row__key">Queued</span>
                <span class="row__val">{{ overview.backups.queued }}</span>
              </div>
              <div class="row">
                <span class="row__key">Running</span>
                <span class="row__val">{{ overview.backups.running }}</span>
              </div>
              <div class="row">
                <span class="row__key">Failed</span>
                <span class="row__val">{{ overview.backups.failed }}</span>
              </div>
            </div>
            <ul class="jobs">
              <li v-for="job in overview.backups.jobs" :key="job.id" class="job">
                <div class="job__main">
                  <span class="job__title">{{ job.imageTitle || 'Untitled cut' }}</span>
                  <span class="job__meta">
                    {{ job.destination }} · {{ job.attempts }} attempts ·
                    {{ shortDate(job.createdAt) }}
                  </span>
                  <span v-if="job.lastError" class="job__error">{{ job.lastError }}</span>
                </div>
                <span class="job__status" :class="`job__status--${job.status}`">{{ job.status }}</span>
                <button
                  v-if="job.status === 'failed'"
                  type="button"
                  class="btn btn--sm btn--ghost"
                  :disabled="!isStaff || backupBusy"
                  :aria-label="`Re-queue backup job ${job.id}`"
                  @click="requeueJobs([job.id])"
                >
                  <RotateCcw :size="14" />
                  Re-queue
                </button>
              </li>
            </ul>
            <div v-if="overview.backups.failed" class="console-actions">
              <button
                type="button"
                class="btn btn--sm btn--primary"
                :disabled="!isStaff || backupBusy"
                @click="requeueJobs()"
              >
                <RotateCcw :size="14" />
                Re-queue failed jobs
              </button>
            </div>
          </template>
          <p v-else class="card__note">
            No backup jobs yet — the backup worker is not wired, so nothing queues jobs.
          </p>
          <p v-if="backupNotice" class="form-note" role="status">{{ backupNotice }}</p>
          <p v-if="backupError" class="form-error" role="alert">{{ backupError }}</p>
        </section>

        <section class="panel card card--wide">
          <header class="card__head">
            <h2 class="card__title">Back-office</h2>
            <a :href="adminUrl" class="section-link" target="_blank" rel="noopener">
              Django admin <ArrowUpRight :size="13" />
            </a>
          </header>
          <p class="card__note">
            Member roles, backup re-queue and Drive sync run from this page with a signed-in staff
            account; bulk model edits (series, episodes, covers, tags) are also available in Django
            admin and in the archive library itself.
          </p>
          <div class="links">
            <a
              v-for="link in backOfficeLinks"
              :key="link.href"
              :href="link.href"
              class="link-row"
              target="_blank"
              rel="noopener"
            >
              <component :is="link.icon" :size="16" />
              <span class="link-row__label">{{ link.label }}</span>
              <ExternalLink :size="13" class="link-row__go" />
            </a>
          </div>
        </section>
      </div>
    </template>

    <AppModal
      :open="!!memberEditing"
      kicker="Member"
      :title="memberEditing ? `Edit ${memberEditing.username}` : 'Edit member'"
      @close="closeMemberEdit"
    >
      <template v-if="memberEditing">
        <label class="form-row">
          <span class="form-label">Display name</span>
          <input v-model="memberName" class="field" :disabled="memberSaving" />
        </label>
        <label class="form-row">
          <span class="form-label">Role</span>
          <select v-model="memberRole" class="field" :disabled="memberSaving">
            <option value="owner">Owner</option>
            <option value="collaborator">Collaborator</option>
          </select>
        </label>
        <label class="check-row">
          <input v-model="memberStaff" type="checkbox" :disabled="memberSaving" />
          <span>Admin access (Django admin)</span>
        </label>
        <p v-if="memberError" class="form-error" role="alert">{{ memberError }}</p>
      </template>
      <template #actions>
        <button type="button" class="btn btn--ghost" :disabled="memberSaving" @click="closeMemberEdit">
          Cancel
        </button>
        <button
          type="button"
          class="btn btn--primary"
          :disabled="!memberName.trim() || memberSaving"
          @click="saveMember"
        >
          {{ memberSaving ? 'Saving…' : 'Save' }}
        </button>
      </template>
    </AppModal>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import {
  ArrowUpRight,
  Cloud,
  Database,
  ExternalLink,
  FolderKanban,
  HardDrive,
  Heart,
  Images,
  KeyRound,
  Library,
  ListVideo,
  Pencil,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Tag as TagIcon,
  Users,
} from '@lucide/vue'
import { api } from '~/services/api/client'
import { apiBase, errorMessage } from '~/services/api/http'
import { queryKeys, useAdminOverviewQuery } from '~/services/api/queries'
import { useAuth } from '~/composables/useAuth'
import type { AdminMember } from '~/services/api/types'
import { formatBytes, mediaNo, shortDate } from '~/utils/catalog'
import AppModal from '~/components/ui/AppModal.vue'

const queryClient = useQueryClient()
const { user: sessionUser, isSignedIn, isStaff, isPending: sessionPending } = useAuth()
// The overview is staff-only; non-staff visitors get the gate, not a 403.
const { data, isError: failed, refetch } = useAdminOverviewQuery(isStaff)
const overview = computed(() => data.value ?? null)
const ownDriveConnected = computed(() => {
  const username = sessionUser.value?.username
  if (!username || !overview.value) return false
  const member = overview.value.members.find((m) => m.username === username)
  return Boolean(member?.drive.connected)
})

const adminUrl = computed(() => `${apiBase().replace(/\/api\/?$/, '')}/admin/`)

const storageHasQuota = computed(() => (overview.value?.storage.totalBytes ?? 0) > 0)
const usedRatio = computed(() => {
  const storage = overview.value?.storage
  if (!storage || storage.totalBytes <= 0) return 0
  return Math.min(1, storage.usedBytes / storage.totalBytes)
})
const usedPct = computed(() => Math.round(usedRatio.value * 100))

const statItems = computed(() => {
  const counts = overview.value?.counts
  if (!counts) return []
  return [
    { label: 'Cuts in the vault', value: counts.cuts, note: 'Indexed screenshots', icon: Images },
    { label: 'Series', value: counts.series, note: 'Shows with cuts', icon: Library },
    { label: 'Episodes', value: counts.episodes, note: 'Reels with frames', icon: ListVideo },
    { label: 'Collections', value: counts.collections, note: 'Curated shelves', icon: FolderKanban },
    { label: 'Members', value: counts.members, note: 'Archive accounts', icon: Users },
    { label: 'Favourites', value: counts.favourites, note: 'Starred cuts', icon: Heart },
  ]
})

const driveLabel = (drive: AdminMember['drive']) => {
  if (drive.status === 'connected') return 'Connected'
  if (drive.status === 'reauth_required') return 'Reconnect required'
  if (drive.status === 'disconnected') return 'Disconnected'
  return 'Not connected'
}

const driveDotClass = (drive: AdminMember['drive']) => ({
  'dot--off': !drive.connected && !drive.reauthRequired,
  'dot--warn': drive.reauthRequired,
})

const backOfficeLinks = computed(() => {
  const base = adminUrl.value
  return [
    { label: 'Cuts', href: `${base}archive/image/`, icon: Images },
    { label: 'Series', href: `${base}archive/anime/`, icon: Library },
    { label: 'Episodes', href: `${base}archive/episode/`, icon: ListVideo },
    { label: 'Collections', href: `${base}archive/collection/`, icon: FolderKanban },
    { label: 'Tags', href: `${base}archive/tag/`, icon: TagIcon },
    { label: 'Member profiles', href: `${base}archive/profile/`, icon: Users },
    { label: 'Storage accounts', href: `${base}storage/storageaccount/`, icon: HardDrive },
    { label: 'Backup jobs', href: `${base}storage/backupjob/`, icon: Database },
    { label: 'Drive connections', href: `${base}gdrive/googledriveconnection/`, icon: Cloud },
    { label: 'API tokens', href: `${base}api_access/apitoken/`, icon: KeyRound },
  ]
})

// --- Member editing ---
const memberEditing = ref<AdminMember | null>(null)
const memberName = ref('')
const memberRole = ref<'owner' | 'collaborator'>('collaborator')
const memberStaff = ref(false)
const memberSaving = ref(false)
const memberError = ref('')

const openMemberEdit = (member: AdminMember) => {
  if (!isStaff.value) return
  memberEditing.value = member
  memberName.value = member.name
  memberRole.value = member.role
  memberStaff.value = member.isStaff
  memberError.value = ''
}
const closeMemberEdit = () => {
  if (memberSaving.value) return
  memberEditing.value = null
  memberError.value = ''
}
const saveMember = async () => {
  const target = memberEditing.value
  if (!isStaff.value || !target || !memberName.value.trim() || memberSaving.value) return
  memberSaving.value = true
  memberError.value = ''
  try {
    await api.updateAdminMember(target.id, {
      name: memberName.value.trim(),
      role: memberRole.value,
      isStaff: memberStaff.value,
    })
    memberEditing.value = null
    await queryClient.invalidateQueries({ queryKey: queryKeys.adminOverview })
  } catch (error) {
    memberError.value = errorMessage(error, 'Could not save the member.')
  } finally {
    memberSaving.value = false
  }
}

// --- Backup console ---
const backupBusy = ref(false)
const backupNotice = ref('')
const backupError = ref('')

const requeueJobs = async (ids?: number[]) => {
  if (!isStaff.value || backupBusy.value) return
  backupBusy.value = true
  backupNotice.value = ''
  backupError.value = ''
  try {
    const result = await api.requeueBackups(ids)
    backupNotice.value = `Re-queued ${result.requeued} backup ${result.requeued === 1 ? 'job' : 'jobs'}.`
    await queryClient.invalidateQueries({ queryKey: queryKeys.adminOverview })
  } catch (error) {
    backupError.value = errorMessage(error, 'Could not re-queue the backup jobs.')
  } finally {
    backupBusy.value = false
  }
}

// --- Drive sync console ---
const syncing = ref(false)
const syncNotice = ref('')
const syncError = ref('')
const canSync = computed(() => isStaff.value && ownDriveConnected.value)

const runDriveSync = async () => {
  if (!canSync.value || syncing.value) return
  syncing.value = true
  syncNotice.value = ''
  syncError.value = ''
  try {
    const record = await api.triggerDriveSync('full')
    syncNotice.value = `Sync ${record.status}: ${record.filesProcessed} files processed.`
    await queryClient.invalidateQueries({ queryKey: queryKeys.adminOverview })
  } catch (error) {
    syncError.value = errorMessage(error, 'Could not run the Drive sync.')
  } finally {
    syncing.value = false
  }
}

const backfilling = ref(false)
const backfillProgress = ref(0)
const backfillTotal = ref(0)
const backfillMessage = ref('')
const backfillNotice = ref('')
const backfillError = ref('')

const runBackfillThumbnails = async () => {
  if (backfilling.value) return
  backfilling.value = true
  backfillProgress.value = 0
  backfillTotal.value = 0
  backfillMessage.value = 'Scanning archive…'
  backfillNotice.value = ''
  backfillError.value = ''
  try {
    const result = await api.backfillThumbnails((p) => {
      backfillProgress.value = p.done
      backfillTotal.value = p.total
      backfillMessage.value = p.message
    })
    backfillNotice.value = result.message || 'Backfill complete.'
    await queryClient.invalidateQueries({ queryKey: queryKeys.adminOverview })
  } catch (error) {
    backfillError.value = errorMessage(error, 'Could not backfill thumbnails.')
  } finally {
    backfilling.value = false
  }
}
</script>

<style scoped>
.backfill-progress {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
  min-width: 260px;
}
.backfill-progress__bar {
  height: 6px;
  border-radius: 999px;
  background: var(--elevated, rgba(255, 255, 255, 0.08));
  overflow: hidden;
}
.backfill-progress__fill {
  height: 100%;
  background: var(--accent, #6ea8fe);
  transition: width 0.2s ease;
}
.backfill-progress__label {
  font-size: 12px;
  color: var(--text-2, #9aa4b2);
  font-variant-numeric: tabular-nums;
}
.admin {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.admin__loading {
  padding: 24px 0;
  font-size: 13px;
  color: var(--text-muted);
}

.stats-shell {
  container-type: inline-size;
}
.stats {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
@container (min-width: 900px) {
  .stats {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
.stat {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr);
  grid-template-rows: auto auto;
  column-gap: 12px;
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--elevated);
}
.stat__icon {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  grid-row: span 2;
  border-radius: 11px;
  background: var(--accent-soft);
  color: var(--accent);
}
.stat__value {
  font-family: var(--font-display);
  font-size: 26px;
  line-height: 28px;
  font-weight: 700;
  letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums;
}
.stat__label {
  font-size: 12px;
  font-weight: 600;
  line-height: 16px;
  color: var(--text-2);
  overflow-wrap: anywhere;
}
.stat__note {
  grid-column: 2;
  font-size: 11px;
  line-height: 15px;
  color: var(--text-muted);
  overflow-wrap: anywhere;
}

.admin__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  align-items: start;
}
.card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px;
  min-width: 0;
}
.card--wide {
  grid-column: 1 / -1;
}
.card__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--line);
}
.card__title {
  font-family: var(--font-display);
  font-size: 20px;
  line-height: 26px;
  font-weight: 600;
}
.card__note {
  font-size: 12px;
  line-height: 18px;
  color: var(--text-muted);
}

.rows {
  display: flex;
  flex-direction: column;
}
.row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 7px 0;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
}
.row:last-child {
  border-bottom: none;
}
.row__key {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
}
.row__val {
  min-width: 0;
  color: var(--text);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
  text-align: right;
}
.row__val--inline {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 10px;
}

.storage__head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
  margin-bottom: 8px;
}
.storage__used {
  font-family: var(--font-mono);
  font-size: 24px;
  line-height: 28px;
  font-variant-numeric: tabular-nums;
}
.storage__total {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.storage__bar {
  height: 6px;
  border-radius: var(--r-pill);
  background: var(--raised);
  overflow: hidden;
  margin-bottom: 8px;
}
.storage__fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--accent);
  transform-origin: left;
  transition: transform var(--dur-4) var(--ease);
}
.volumes {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 16px;
  padding-top: 4px;
}
.volume__head {
  display: flex;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 2px 8px;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  margin-bottom: 5px;
  font-variant-numeric: tabular-nums;
}
.volume__bar {
  height: 4px;
  border-radius: var(--r-pill);
  background: var(--raised);
  overflow: hidden;
}
.volume__fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--text-2);
  transform-origin: left;
  transition: transform var(--dur-4) var(--ease);
}

.dot {
  width: 6px;
  height: 6px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--positive);
}
.dot--off {
  background: var(--danger);
}
.dot--warn {
  background: var(--accent);
}

.members {
  display: flex;
  flex-direction: column;
}
.member {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--line);
}
.member:last-child {
  border-bottom: none;
}
.member__who {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.member__name {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
  overflow-wrap: anywhere;
}
.member__handle {
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 400;
  color: var(--text-muted);
}
.member__meta {
  font-size: 11px;
  color: var(--text-muted);
  text-transform: capitalize;
}
.member__drive {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  min-width: 0;
  font-size: 12px;
  color: var(--text-2);
}
.member__drive .dot {
  margin-top: 5px;
}
.member__drive-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  overflow-wrap: anywhere;
  text-align: right;
}
.member__drive-meta {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.uploads {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}
.upload {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  padding: 8px;
  border: 1px solid var(--line);
  border-radius: var(--r-4);
  background: var(--elevated);
}
.upload__thumb {
  width: 48px;
  height: 48px;
  flex-shrink: 0;
  border-radius: var(--r-2);
  overflow: hidden;
  background: var(--raised);
}
.upload__thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.upload__text {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.upload__title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.upload__title:hover {
  color: var(--accent);
}
.upload__meta {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-variant-numeric: tabular-nums;
}

.backup-error {
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-left: 3px solid var(--danger);
  border-radius: var(--r-2);
  background: var(--elevated);
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 16px;
  color: var(--text-2);
  overflow-wrap: anywhere;
}

.links {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 8px;
}
.link-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 40px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: var(--r-3);
  background: var(--elevated);
  color: var(--text-2);
  font-size: 13px;
  font-weight: 500;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.link-row:hover {
  background: var(--raised);
  border-color: var(--line-strong);
  color: var(--text);
}
.link-row__label {
  flex: 1;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.link-row__go {
  flex-shrink: 0;
  color: var(--text-muted);
}

@media (max-width: 899px) {
  .admin__grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 767px) {
  .stats {
    gap: 10px;
  }
  .stat {
    padding: 12px;
    column-gap: 8px;
  }
  .stat__value {
    font-size: 22px;
  }
}
@media (hover: none) {
  .link-row {
    min-height: 44px;
  }
}

.member__edit {
  flex-shrink: 0;
}
.console-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.jobs {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  overflow: hidden;
}
.job {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
  min-width: 0;
}
.job:last-child {
  border-bottom: none;
}
.job__main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
  min-width: 0;
}
.job__title {
  color: var(--text);
  font-weight: 600;
  overflow-wrap: anywhere;
}
.job__meta {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.job__error {
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 16px;
  color: var(--danger);
  overflow-wrap: anywhere;
}
.job__status {
  flex-shrink: 0;
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  font-family: var(--font-mono);
  font-size: 10px;
  text-transform: capitalize;
  color: var(--text-2);
}
.job__status--failed {
  border-color: var(--danger);
  color: var(--danger);
}
.job__status--verified,
.job__status--completed {
  border-color: var(--positive);
  color: var(--positive);
}
.job__status--queued,
.job__status--running,
.job__status--available {
  border-color: var(--accent);
  color: var(--accent);
}
.form-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.form-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-2);
}
.form-row .field {
  width: 100%;
}
.check-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--text-2);
}
.check-row input {
  width: 16px;
  height: 16px;
  accent-color: var(--accent-fill);
}
.form-error {
  font-size: 12px;
  line-height: 17px;
  color: var(--danger);
}
.form-note {
  font-size: 12px;
  line-height: 17px;
  color: var(--positive);
}
@media (hover: none) {
  .job .btn {
    min-height: 44px;
  }
}
</style>
