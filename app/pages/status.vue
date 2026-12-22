<template>
  <div class="status">
    <PageHeader
      kicker="Archive / Status"
      title="System status"
      description="API, database, Drive and storage — checked live"
    >
      <template #actions>
        <button v-if="isStaff" type="button" class="btn btn--sm" :disabled="refreshing" @click="refresh">
          <RefreshCw :size="14" />
          {{ refreshing ? 'Checking…' : 'Check again' }}
        </button>
      </template>
    </PageHeader>

    <p v-if="sessionPending" class="status__loading" role="status">Checking session…</p>

    <section v-else-if="!isStaff" class="state-panel">
      <EmptyState
        title="Staff only"
        :description="
          isSignedIn
            ? 'This account is not an admin. Ask an owner to grant admin access.'
            : 'Sign in with a staff account to open the status board.'
        "
      >
        <NuxtLink v-if="!isSignedIn" to="/settings" class="btn btn--primary btn--sm">Sign in</NuxtLink>
        <NuxtLink v-else to="/gallery" class="btn btn--sm">Back to the gallery</NuxtLink>
      </EmptyState>
    </section>

    <section v-else-if="failed" class="state-panel" aria-live="polite">
      <EmptyState
        tone="error"
        title="Status did not answer"
        description="The archive API could not be reached, so this health check would be guessing. Your cuts are safe — try again in a moment."
      >
        <button type="button" class="btn btn--sm" @click="refresh">
          <RefreshCw :size="14" />
          Try again
        </button>
      </EmptyState>
    </section>

    <p v-else-if="!systemStatus || !overview" class="status__loading" role="status">
      Checking systems…
    </p>

    <template v-else>
      <section class="panel verdict" aria-live="polite">
        <span class="verdict__icon" :class="issues.length ? 'is-warn' : 'is-ok'">
          <component :is="issues.length ? TriangleAlert : CircleCheckBig" :size="22" />
        </span>
        <div class="verdict__text">
          <h2 class="verdict__title">
            {{ issues.length ? 'Needs attention' : 'All systems reachable' }}
          </h2>
          <p class="verdict__meta">
            Checked {{ shortDate(systemStatus.checkedAt) }}
            <template v-if="lastMs !== null"> · API responded in {{ lastMs }} ms</template>
          </p>
          <ul v-if="issues.length" class="verdict__issues">
            <li v-for="issue in issues" :key="issue">{{ issue }}</li>
          </ul>
        </div>
      </section>

      <div class="status__grid">
        <section class="panel card">
          <header class="card__head">
            <h2 class="card__title">API and database</h2>
            <span class="label">live probe</span>
          </header>
          <div class="rows">
            <div class="row">
              <span class="row__key">API</span>
              <span class="row__val row__val--inline">
                <span class="dot" :class="{ 'dot--off': systemStatus.status !== 'ok' }" />
                {{ systemStatus.status === 'ok' ? 'Reachable' : 'Degraded' }}
              </span>
            </div>
            <div class="row">
              <span class="row__key">Database</span>
              <span class="row__val row__val--inline">
                <span class="dot" :class="{ 'dot--off': systemStatus.database !== 'ok' }" />
                {{ systemStatus.database === 'ok' ? 'Reachable' : 'Unreachable' }}
              </span>
            </div>
            <div class="row">
              <span class="row__key">Checked at</span>
              <span class="row__val">{{ shortDate(systemStatus.checkedAt) }}</span>
            </div>
            <div class="row">
              <span class="row__key">Response time</span>
              <span class="row__val">
                {{ lastMs !== null ? `${lastMs} ms` : '— (refresh to measure)' }}
              </span>
            </div>
          </div>
        </section>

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
            <div v-for="volume in overview.storage.volumes" :key="volume.name" class="row">
              <span class="row__key">{{ volume.name }}</span>
              <span class="row__val">
                <template v-if="volume.totalBytes > 0">
                  {{ formatBytes(volume.usedBytes) }} / {{ formatBytes(volume.totalBytes) }}
                </template>
                <template v-else>{{ formatBytes(volume.usedBytes) }} used</template>
              </span>
            </div>
          </div>
        </section>

        <section class="panel card">
          <header class="card__head">
            <h2 class="card__title">Drive connections</h2>
            <span class="label">{{ overview.members.length }} members</span>
          </header>
          <ul v-if="overview.members.length" class="members">
            <li v-for="member in overview.members" :key="member.id" class="member">
              <div class="member__who">
                <span class="member__name">
                  {{ member.name }}
                  <span class="member__handle">@{{ member.username }}</span>
                </span>
                <span class="member__meta">
                  Synced {{ member.drive.lastSyncedAt ? shortDate(member.drive.lastSyncedAt) : 'never' }}
                </span>
              </div>
              <span class="row__val row__val--inline">
                <span class="dot" :class="driveDotClass(member.drive)" />
                {{ driveLabel(member.drive) }}
              </span>
            </li>
          </ul>
          <p v-else class="card__note">No member profiles exist yet.</p>
        </section>

        <section class="panel card">
          <header class="card__head">
            <h2 class="card__title">Background work</h2>
            <span class="label">latest runs</span>
          </header>
          <div class="rows">
            <template v-if="overview.driveSync">
              <div class="row">
                <span class="row__key">Last Drive sync</span>
                <span class="row__val row__val--inline">
                  <span class="dot" :class="{ 'dot--off': overview.driveSync.status === 'failed' }" />
                  {{ overview.driveSync.status }} · {{ shortDate(overview.driveSync.startedAt) }}
                </span>
              </div>
              <div class="row">
                <span class="row__key">Files processed</span>
                <span class="row__val">{{ overview.driveSync.filesProcessed }} ({{ overview.driveSync.errorCount }} errors)</span>
              </div>
            </template>
            <div v-else class="row">
              <span class="row__key">Last Drive sync</span>
              <span class="row__val">No sync recorded</span>
            </div>
            <template v-if="overview.backups">
              <div class="row">
                <span class="row__key">Backup jobs</span>
                <span class="row__val row__val--inline">
                  <span class="dot" :class="{ 'dot--off': overview.backups.failed > 0 }" />
                  {{ overview.backups.verified }} verified · {{ overview.backups.failed }} failed
                </span>
              </div>
            </template>
            <div v-else class="row">
              <span class="row__key">Backup jobs</span>
              <span class="row__val">None queued yet</span>
            </div>
          </div>
          <p class="card__note">
            Full history lives in the <NuxtLink to="/log" class="section-link">activity log</NuxtLink>.
          </p>
        </section>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { CircleCheckBig, RefreshCw, TriangleAlert } from '@lucide/vue'
import { useAdminOverviewQuery, useSystemStatusQuery } from '~/services/api/queries'
import { useAuth } from '~/composables/useAuth'
import type { AdminMember } from '~/services/api/types'
import { formatBytes, shortDate } from '~/utils/catalog'
import EmptyState from '~/components/gallery/EmptyState.vue'

const { isSignedIn, isStaff, isPending: sessionPending } = useAuth()

const {
  data: statusData,
  isError: statusFailed,
  isFetching: statusFetching,
  refetch: refetchStatus,
} = useSystemStatusQuery()
const {
  data: overviewData,
  isError: overviewFailed,
  isFetching: overviewFetching,
  refetch: refetchOverview,
} = useAdminOverviewQuery(isStaff)

const systemStatus = computed(() => statusData.value ?? null)
const overview = computed(() => overviewData.value ?? null)
const failed = computed(() => statusFailed.value || overviewFailed.value)
const refreshing = computed(() => statusFetching.value || overviewFetching.value)
const lastMs = ref<number | null>(null)

const refresh = async () => {
  const started = performance.now()
  await Promise.all([refetchStatus(), refetchOverview()])
  lastMs.value = Math.round(performance.now() - started)
}

const storageHasQuota = computed(() => (overview.value?.storage.totalBytes ?? 0) > 0)
const usedRatio = computed(() => {
  const storage = overview.value?.storage
  if (!storage || storage.totalBytes <= 0) return 0
  return Math.min(1, storage.usedBytes / storage.totalBytes)
})
const usedPct = computed(() => Math.round(usedRatio.value * 100))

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

const issues = computed(() => {
  const found: string[] = []
  if (systemStatus.value && systemStatus.value.database !== 'ok') {
    found.push('Database is unreachable — queries will fail until it recovers.')
  }
  for (const member of overview.value?.members ?? []) {
    if (member.drive.reauthRequired) {
      found.push(`${member.name}’s Google Drive needs reconnecting.`)
    }
  }
  if (overview.value?.driveSync?.status === 'failed') {
    found.push('The latest Drive sync failed.')
  }
  if (overview.value && !overview.value.storage.connected) {
    found.push('Storage is disconnected — uploads are using the local fallback.')
  }
  const backups = overview.value?.backups
  if (backups && backups.failed > 0) {
    found.push(`${backups.failed} backup ${backups.failed === 1 ? 'job has' : 'jobs have'} failed.`)
  }
  return found
})
</script>

<style scoped>
.status {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.status__loading {
  padding: 24px 0;
  font-size: 13px;
  color: var(--text-muted);
}
.state-panel {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
.verdict {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding: 18px 20px;
}
.verdict__icon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  flex-shrink: 0;
  border-radius: var(--r-3);
  background: var(--accent-soft);
  color: var(--accent);
}
.verdict__icon.is-warn {
  background: var(--elevated);
  color: var(--danger);
}
.verdict__title {
  font-family: var(--font-display);
  font-size: 20px;
  line-height: 26px;
  font-weight: 600;
}
.verdict__meta {
  margin-top: 2px;
  font-size: 12px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.verdict__issues {
  margin: 8px 0 0;
  padding-left: 18px;
  font-size: 13px;
  line-height: 19px;
  color: var(--text-2);
}
.status__grid {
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
  gap: 8px;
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
.storage__head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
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
}
.storage__fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--accent);
  transform-origin: left;
  transition: transform var(--dur-4) var(--ease);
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
}
@media (max-width: 899px) {
  .status__grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (hover: none) {
  .btn {
    min-height: 44px;
  }
}
</style>
