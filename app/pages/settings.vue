<template>
  <div class="settings">
    <PageHeader
      kicker="Archive / Settings"
      title="Settings"
      description="Storage, appearance and the people who keep this archive"
    />

    <div class="settings__grid">
      <section class="panel card">
        <header class="card__head">
          <h2 class="card__title">Account</h2>
          <span class="label">{{ sessionUser ? sessionUser.username : 'Not signed in' }}</span>
        </header>

        <form v-if="!sessionUser" class="signin" @submit.prevent="signIn">
          <div class="signin__members">
            <span class="label">Member</span>
            <button type="button" class="btn btn--sm btn--ghost" @click="username = 'haruki'">Haruki</button>
            <button type="button" class="btn btn--sm btn--ghost" @click="username = 'miyu'">Miyu</button>
          </div>
          <label class="signin__field">
            <span class="label">Username</span>
            <input v-model="username" class="field" autocomplete="username" required />
          </label>
          <label class="signin__field">
            <span class="label">Password</span>
            <input v-model="password" type="password" class="field" autocomplete="current-password" required />
          </label>
          <p v-if="authError" class="form-error" role="alert">{{ authError }}</p>
          <button type="submit" class="btn btn--primary signin__submit" :disabled="busy">
            <LogIn :size="15" />
            Sign in
          </button>
          <p class="card__note">Each member signs in with their own account, then connects their own Google Drive below.</p>
        </form>

        <div v-else class="rows">
          <div class="row">
            <span class="row__key">Signed in as</span>
            <span class="row__val">{{ sessionUser.username }}</span>
          </div>
          <div class="row">
            <span class="row__key">Session</span>
            <span class="row__val row__val--inline">
              <span class="dot" />
              Active
              <button type="button" class="btn btn--sm btn--ghost" @click="signOut">
                <LogOut :size="14" />
                Sign out
              </button>
            </span>
          </div>
        </div>
      </section>

      <section class="panel card">
        <header class="card__head">
          <h2 class="card__title">Appearance</h2>
        </header>
        <div class="row">
          <span class="row__key">Theme</span>
          <span class="row__val row__val--inline">
            {{ theme === 'dark' ? 'Dark' : 'Light' }}
            <ThemeSwitcher />
          </span>
        </div>
        <p class="card__note">Dark is the night desk. Light is the paper sheet.</p>
      </section>

      <section class="panel card card--wide">
        <header class="card__head">
          <h2 class="card__title">Google Drive</h2>
          <span class="label">
            {{ !sessionUser ? 'Sign in first' : google?.connected ? 'Connected' : 'Not connected' }}
          </span>
        </header>

        <p v-if="!sessionUser" class="card__note">
          Sign in above, then connect your Google Drive. Uploads always go to the Drive of the person who uploaded them — the other member's storage is never used as fallback.
        </p>

        <template v-else>
          <div class="rows">
            <div class="row">
              <span class="row__key">Connection</span>
              <span class="row__val row__val--inline">
                <span class="dot" :class="{ 'dot--off': !google?.connected }" />
                <template v-if="google?.connected">{{ google.googleEmail }}</template>
                <template v-else-if="google?.reauthRequired">Reconnect required</template>
                <template v-else>Not connected</template>
              </span>
            </div>
            <div v-if="google?.connected && quota" class="row">
              <span class="row__key">Drive space</span>
              <span class="row__val">
                <template v-if="quota.isUnlimited">Unlimited</template>
                <template v-else>{{ formatBytes(quota.remainingBytes ?? 0) }} free of {{ formatBytes(quota.limit ?? 0) }}</template>
              </span>
            </div>
          </div>

          <p v-if="googleNotice" class="form-note" role="status">{{ googleNotice }}</p>
          <p v-if="googleError" class="form-error" role="alert">{{ googleError }}</p>

          <div class="drive-actions">
            <button
              v-if="!google?.connected"
              type="button"
              class="btn btn--primary"
              :disabled="busy"
              @click="connectGoogle"
            >
              <Link2 :size="15" />
              {{ google?.reauthRequired ? 'Reconnect Google Drive' : 'Connect Google Drive' }}
            </button>
            <button
              v-else
              type="button"
              class="btn btn--danger"
              :disabled="busy"
              @click="disconnectGoogle"
            >
              Disconnect
            </button>
          </div>
          <p class="card__note">Screenshots you upload are stored in your own <em>ScreenshotLibrary</em> folder. Both members see one shared gallery; disconnecting never deletes files from Drive.</p>
        </template>
      </section>

      <section class="panel card card--wide">
        <header class="card__head">
          <h2 class="card__title">Storage</h2>
          <span class="label">{{ storage?.provider }}</span>
        </header>
        <div v-if="storage">
          <div class="storage__head">
            <span class="storage__used">{{ formatBytes(storage.usedBytes) }}</span>
            <span class="storage__total">of {{ formatBytes(storage.totalBytes) }} · {{ usedPct }}% used</span>
          </div>
          <div class="storage__bar">
            <span class="storage__fill" :style="{ transform: `scaleX(${usedRatio})` }" />
          </div>
          <div class="rows">
            <div class="row">
              <span class="row__key">Status</span>
              <span class="row__val row__val--inline">
                <span class="dot" :class="{ 'dot--off': !storage.connected }" />
                {{ storage.connected ? 'Connected' : 'Disconnected' }}
              </span>
            </div>
          </div>
          <div class="volumes">
            <div v-for="v in storage.volumes" :key="v.name" class="volume">
              <div class="volume__head">
                <span>{{ v.name }}</span>
                <span>{{ formatBytes(v.usedBytes) }} / {{ formatBytes(v.totalBytes) }}</span>
              </div>
              <div class="volume__bar">
                <span class="volume__fill" :style="{ transform: `scaleX(${v.totalBytes > 0 ? Math.min(1, v.usedBytes / v.totalBytes) : 0})` }" />
              </div>
            </div>
          </div>
        </div>
      </section>

      <section class="panel card">
        <header class="card__head">
          <h2 class="card__title">Data management</h2>
        </header>

        <div class="rows">
          <div class="row">
            <span class="row__key">Export</span>
            <span class="row__val">
              Series, episodes, collections, tags and every cut's metadata as one JSON file.
            </span>
          </div>
        </div>
        <div class="drive-actions">
          <button class="btn btn--primary" type="button" :disabled="exporting" @click="exportArchive">
            <Download :size="15" />
            {{ exporting ? 'Preparing…' : 'Export archive' }}
          </button>
        </div>
        <p class="card__note">
          Single cuts are deleted from the viewer; a collection is deleted from its own page.
        </p>

        <div class="rows">
          <div class="row">
            <span class="row__key">Import</span>
            <span class="row__val">
              Restore series, episodes, collections, tags and cut metadata from an AnimeArchive JSON export. Image bytes and Drive files are not included.
            </span>
          </div>
        </div>
        <div class="drive-actions">
          <input
            ref="importInput"
            type="file"
            accept="application/json,.json"
            class="sr-only"
            @change="onImportFile"
          />
          <button class="btn btn--primary" type="button" :disabled="importing" @click="openImportPicker">
            <Upload :size="15" />
            {{ importing ? 'Importing…' : 'Import archive' }}
          </button>
        </div>
        <p class="card__note">
          Existing series, episodes, tags and collections are kept and matched by name; imported cuts start with metadata only.
        </p>

        <p v-if="dataNotice" class="form-note" role="status">{{ dataNotice }}</p>
        <p v-if="dataError" class="form-error" role="alert">{{ dataError }}</p>

        <div class="danger-zone">
          <h3 class="danger-zone__title">Danger zone</h3>
          <p class="card__note">
            Deleting every cut removes each frame from the archive — and any Drive files behind them.
            This cannot be undone. Type <code class="code">DELETE ALL CUTS</code> to confirm.
          </p>
          <div class="danger-zone__row">
            <input
              v-model="wipeConfirm"
              class="field"
              placeholder="DELETE ALL CUTS"
              aria-label="Type DELETE ALL CUTS to confirm deleting every cut"
              autocomplete="off"
            />
            <button
              class="btn btn--danger"
              type="button"
              :disabled="!wipeArmed || wiping"
              @click="wipeArchive"
            >
              <Trash2 :size="15" />
              {{ wiping ? 'Deleting…' : 'Delete all cuts' }}
            </button>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { Download, Link2, LogIn, LogOut, Trash2, Upload } from '@lucide/vue'
import { api } from '~/services/api/client'
import { errorMessage } from '~/services/api/http'
import type { ImportResult } from '~/services/api/types'
import {
  invalidateGoogleData,
  queryKeys,
  useGoogleQuotaQuery,
  useGoogleStatusQuery,
  useSessionQuery,
  useStorageQuery,
} from '~/services/api/queries'
import { formatBytes } from '~/utils/catalog'

const { theme } = useTheme()
const queryClient = useQueryClient()
const { data: storageData } = useStorageQuery()
const storage = computed(() => storageData.value ?? null)
const usedRatio = computed(() => {
  if (!storage.value || storage.value.totalBytes <= 0) return 0
  return Math.min(1, storage.value.usedBytes / storage.value.totalBytes)
})
const usedPct = computed(() => Math.round(usedRatio.value * 100))

const { data: sessionData } = useSessionQuery()
const sessionUser = computed(() => sessionData.value ?? null)
const username = ref('')
const password = ref('')
const authError = ref('')

const googleEnabled = computed(() => Boolean(sessionUser.value))
const { data: googleData } = useGoogleStatusQuery(googleEnabled)
const google = computed(() => googleData.value ?? null)
const quotaEnabled = computed(() => Boolean(sessionUser.value && google.value?.connected))
const { data: quotaData } = useGoogleQuotaQuery(quotaEnabled)
const quota = computed(() => quotaData.value ?? null)

const googleError = ref('')
const googleNotice = ref('')
const busy = ref(false)

const exporting = ref(false)
const importing = ref(false)
const importInput = ref<HTMLInputElement | null>(null)
const wiping = ref(false)
const wipeConfirm = ref('')
const dataNotice = ref('')
const dataError = ref('')
const WIPE_PHRASE = 'DELETE ALL CUTS'
const wipeArmed = computed(() => wipeConfirm.value.trim() === WIPE_PHRASE)

const exportArchive = async () => {
  dataNotice.value = ''
  dataError.value = ''
  exporting.value = true
  try {
    await api.exportArchive()
    dataNotice.value = 'Export downloaded.'
  } catch (error) {
    dataError.value = errorMessage(error, 'Could not export the archive.')
  } finally {
    exporting.value = false
  }
}

const importSummary = (result: ImportResult): string => {
  const sections = [
    { label: 'series', ...result.anime },
    { label: 'episodes', ...result.episodes },
    { label: 'collections', ...result.collections },
    { label: 'tags', ...result.tags },
    { label: 'cuts', ...result.images },
  ]
  const counts = sections.map((section) => `${section.created + section.updated} ${section.label}`)
  const updated = sections.reduce((total, section) => total + section.updated, 0)
  const summary = `Imported ${counts.join(', ')}.`
  return updated > 0
    ? `${summary} ${updated} existing ${updated === 1 ? 'record was' : 'records were'} updated.`
    : summary
}

const importArchive = async (file: File) => {
  dataNotice.value = ''
  dataError.value = ''
  importing.value = true
  try {
    const result = await api.importArchive(file)
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.screenshots }),
      queryClient.invalidateQueries({ queryKey: queryKeys.anime }),
      queryClient.invalidateQueries({ queryKey: queryKeys.collections }),
      queryClient.invalidateQueries({ queryKey: queryKeys.storage }),
    ])
    dataNotice.value = importSummary(result)
    if (result.warnings.length) {
      const first = result.warnings[0]
      dataError.value = `${result.warnings.length} ${result.warnings.length === 1 ? 'warning' : 'warnings'}: ${first}`
    }
  } catch (error) {
    dataError.value = errorMessage(error, 'Could not import the archive.')
  } finally {
    importing.value = false
  }
}

const openImportPicker = () => {
  if (importing.value) return
  importInput.value?.click()
}

const onImportFile = async (event: Event) => {
  const input = event.target as HTMLInputElement | null
  const file = input?.files?.[0] ?? null
  if (input) input.value = ''
  if (!file || importing.value) return
  await importArchive(file)
}

const wipeArchive = async () => {
  if (!wipeArmed.value || wiping.value) return
  dataNotice.value = ''
  dataError.value = ''
  wiping.value = true
  try {
    const result = await api.wipeArchive(wipeConfirm.value.trim())
    wipeConfirm.value = ''
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.screenshots }),
      queryClient.invalidateQueries({ queryKey: queryKeys.collections }),
      queryClient.invalidateQueries({ queryKey: queryKeys.storage }),
    ])
    dataNotice.value = `Deleted ${result.deleted} ${result.deleted === 1 ? 'cut' : 'cuts'}.`
    if (result.failed.length) {
      const first = result.failed[0]
      dataError.value = `${result.failed.length} ${result.failed.length === 1 ? 'cut' : 'cuts'} could not be deleted: ${first?.message ?? 'unknown error'}`
    }
  } catch (error) {
    dataError.value = errorMessage(error, 'Could not delete the archive.')
  } finally {
    wiping.value = false
  }
}

const route = useRoute()
const outcome = route.query.google
if (outcome === 'connected') {
  googleNotice.value = 'Google Drive connected.'
} else if (outcome === 'error') {
  googleError.value =
    typeof route.query.message === 'string' && route.query.message
      ? route.query.message
      : 'Could not connect Google Drive.'
}

const signIn = async () => {
  authError.value = ''
  busy.value = true
  try {
    const user = await api.appLogin(username.value.trim(), password.value)
    password.value = ''
    queryClient.setQueryData(queryKeys.session, user)
    queryClient.removeQueries({ queryKey: queryKeys.google })
    await queryClient.invalidateQueries({ queryKey: queryKeys.google })
  } catch (error) {
    authError.value = errorMessage(error, 'Sign-in failed.')
  } finally {
    busy.value = false
  }
}

const signOut = async () => {
  await api.appLogout().catch(() => {})
  queryClient.setQueryData(queryKeys.session, null)
  queryClient.removeQueries({ queryKey: queryKeys.google })
  googleError.value = ''
}

const connectGoogle = async () => {
  googleError.value = ''
  busy.value = true
  try {
    const url = await api.googleLoginUrl()
    window.location.href = url
  } catch (error) {
    googleError.value = errorMessage(error, 'Could not start Google sign-in.')
    busy.value = false
  }
}

const disconnectGoogle = async () => {
  googleError.value = ''
  busy.value = true
  try {
    await api.googleDisconnect()
    await invalidateGoogleData(queryClient)
  } catch (error) {
    googleError.value = errorMessage(error, 'Could not disconnect Google Drive.')
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.settings__grid {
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
}
.card--wide {
  grid-column: 1 / -1;
}
.card__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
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
  color: var(--text);
  font-variant-numeric: tabular-nums;
}
.row__val--inline {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.storage__head {
  display: flex;
  align-items: baseline;
  gap: 8px;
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
  margin-bottom: 16px;
}
.storage__fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--accent);
  transform-origin: left;
  transition: transform var(--dur-4) var(--ease);
}
.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--positive);
}
.dot--off {
  background: var(--danger);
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
  gap: 8px;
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
.signin {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.signin__members {
  display: flex;
  align-items: center;
  gap: 8px;
}
.signin__field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.signin__field .field {
  width: 100%;
}
.signin__submit {
  align-self: flex-start;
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
.drive-actions {
  display: flex;
  gap: 8px;
  margin-top: 4px;
}
.danger-zone {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}
.danger-zone__title {
  margin: 0;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--danger);
}
.danger-zone__row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.danger-zone__row .field {
  flex: 1 1 auto;
  min-width: 0;
}
@media (max-width: 767px) {
  .settings__grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
