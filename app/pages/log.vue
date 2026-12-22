<template>
  <div class="log">
    <PageHeader
      kicker="Archive / Admin"
      title="Activity log"
      description="Uploads, Drive syncs and admin actions — newest first"
    >
      <template #actions>
        <button v-if="isStaff" type="button" class="btn btn--sm" :disabled="isFetching" @click="refetch()">
          <RefreshCw :size="14" />
          Refresh
        </button>
      </template>
    </PageHeader>

    <p v-if="sessionPending" class="log__loading" role="status">Checking session…</p>

    <section v-else-if="!isStaff" class="state-panel">
      <EmptyState
        title="Staff only"
        :description="
          isSignedIn
            ? 'This account is not an admin. Ask an owner to grant admin access.'
            : 'Sign in with a staff account to open the activity log.'
        "
      >
        <NuxtLink v-if="!isSignedIn" to="/settings" class="btn btn--primary btn--sm">Sign in</NuxtLink>
        <NuxtLink v-else to="/gallery" class="btn btn--sm">Back to the gallery</NuxtLink>
      </EmptyState>
    </section>

    <template v-else>
    <div class="log__filters" role="group" aria-label="Filter activity by kind">
      <button
        v-for="option in kindOptions"
        :key="option.value"
        type="button"
        class="btn btn--sm"
        :class="kind === option.value ? 'btn--primary' : 'btn--ghost'"
        :aria-pressed="kind === option.value"
        @click="selectKind(option.value)"
      >
        {{ option.label }}
      </button>
    </div>

    <section v-if="failed" class="state-panel" aria-live="polite">
      <EmptyState
        tone="error"
        title="The log did not answer"
        description="The archive API could not be reached, so recent activity cannot be shown. Nothing is lost — try again in a moment."
      >
        <button type="button" class="btn btn--sm" @click="refetch()">
          <RefreshCw :size="14" />
          Try again
        </button>
      </EmptyState>
    </section>

    <p v-else-if="pending" class="log__loading" role="status">Loading activity…</p>

    <template v-else>
      <p class="log__count" aria-live="polite">
        {{ entries.length }} of {{ total }} {{ total === 1 ? 'entry' : 'entries' }}
      </p>

      <div v-if="entries.length" class="panel log__panel">
        <ul class="entries">
          <li v-for="entry in rows" :key="entry.id" class="entry">
            <span class="entry__icon">
              <component :is="kindIcon(entry.kind)" :size="16" />
              <span class="sr-only">{{ kindLabel(entry.kind) }}</span>
            </span>
            <div class="entry__text">
              <span class="entry__title">{{ entry.title }}</span>
              <span class="entry__detail">{{ entry.detail }}</span>
            </div>
            <div class="entry__meta">
              <span class="entry__status">
                <span class="dot" :class="statusDotClass(entry.status)" />
                {{ entry.status }}
              </span>
              <span class="entry__actor">
                {{ entry.actor || 'system' }} ·
                <time :datetime="entry.createdAt">{{ entry.absoluteTime }}</time>
                <span v-if="entry.relativeTime"> ({{ entry.relativeTime }})</span>
              </span>
            </div>
          </li>
        </ul>
      </div>

      <div v-else class="state-panel">
        <EmptyState
          title="No activity yet"
          description="Uploads, Drive syncs and admin actions will appear here as they happen."
        />
      </div>

      <div v-if="hasNextPage" class="log__more">
        <button
          type="button"
          class="btn btn--sm"
          :disabled="isFetchingNextPage || isFetching"
          @click="loadMore"
        >
          {{ isFetchingNextPage ? 'Loading…' : 'Load more' }}
        </button>
      </div>
    </template>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { RefreshCw, ScrollText, ShieldCheck, Upload } from '@lucide/vue'
import { useAdminActivityQuery } from '~/services/api/queries'
import { useAuth } from '~/composables/useAuth'
import type { ActivityKind } from '~/services/api/types'
import { shortDateTime, timeAgo } from '~/utils/catalog'
import EmptyState from '~/components/gallery/EmptyState.vue'

type KindFilter = 'all' | ActivityKind

const PAGE_SIZE = 50

const { isSignedIn, isStaff, isPending: sessionPending } = useAuth()

const kindOptions: { value: KindFilter; label: string }[] = [
  { value: 'all', label: 'All activity' },
  { value: 'upload', label: 'Uploads' },
  { value: 'sync', label: 'Drive syncs' },
  { value: 'admin', label: 'Admin actions' },
]

const kind = ref<KindFilter>('all')

const {
  data,
  isPending: pending,
  isError: failed,
  isFetching,
  isFetchingNextPage,
  hasNextPage,
  fetchNextPage,
  refetch,
} = useAdminActivityQuery(kind, PAGE_SIZE, isStaff)

const entries = computed(() => data.value?.pages.flatMap((page) => page.entries) ?? [])
const rows = computed(() =>
  entries.value.map((entry) => {
    const ageMs = Date.now() - new Date(entry.createdAt).getTime()
    return {
      ...entry,
      absoluteTime: shortDateTime(entry.createdAt),
      relativeTime: ageMs < 30 * 86_400_000 ? timeAgo(entry.createdAt) : '',
    }
  }),
)
const total = computed(() => data.value?.pages[0]?.total ?? 0)

const selectKind = (value: KindFilter) => {
  kind.value = value
}
const loadMore = () => {
  if (hasNextPage.value && !isFetchingNextPage.value) void fetchNextPage()
}

const kindIcon = (entryKind: ActivityKind) => {
  if (entryKind === 'upload') return Upload
  if (entryKind === 'sync') return RefreshCw
  return ShieldCheck
}
const kindLabel = (entryKind: ActivityKind) => {
  if (entryKind === 'upload') return 'Upload'
  if (entryKind === 'sync') return 'Drive sync'
  return 'Admin action'
}
const statusDotClass = (status: string) => ({
  'dot--off': status === 'failed' || status === 'deleted',
  'dot--warn': status === 'running' || status === 'uploading' || status === 'pending',
})
</script>

<style scoped>
.log {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.log__loading {
  padding: 24px 0;
  font-size: 13px;
  color: var(--text-muted);
}
.state-panel {
  border: 1px dashed var(--line);
  border-radius: var(--radius-panel);
}
.log__filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.log__count {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.log__panel {
  padding: 6px 16px;
}
.entries {
  display: flex;
  flex-direction: column;
}
.entry {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--line);
  min-width: 0;
}
.entry:last-child {
  border-bottom: none;
}
.entry__icon {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  border-radius: var(--r-2);
  background: var(--accent-soft);
  color: var(--accent);
}
.entry__text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
  min-width: 0;
}
.entry__title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
  overflow-wrap: anywhere;
}
.entry__detail {
  font-size: 12px;
  line-height: 17px;
  color: var(--text-muted);
  overflow-wrap: anywhere;
}
.entry__meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 3px;
  flex-shrink: 0;
  text-align: right;
}
.entry__status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-2);
  text-transform: capitalize;
}
.entry__actor {
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 15px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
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
.log__more {
  display: flex;
  justify-content: center;
}
@media (max-width: 599px) {
  .entry__meta {
    align-items: flex-start;
    text-align: left;
  }
  .entry {
    flex-wrap: wrap;
  }
  .entry__meta {
    flex-basis: 100%;
    padding-left: 48px;
  }
}
@media (hover: none) {
  .btn {
    min-height: 44px;
  }
}
</style>
