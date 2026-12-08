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
          <h2 class="card__title">Profile</h2>
          <span class="code">2 members</span>
        </header>
        <div class="rows">
          <div class="row">
            <span class="row__key">Name</span>
            <span class="row__val">Haruki</span>
          </div>
          <div class="row">
            <span class="row__key">Role</span>
            <span class="row__val">Owner</span>
          </div>
          <div class="row">
            <span class="row__key">Collaborator</span>
            <span class="row__val">Miyu</span>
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
        <p class="card__note">Dark is the screening room. Light is the light table.</p>
      </section>

      <section class="panel card card--wide">
        <header class="card__head">
          <h2 class="card__title">Storage</h2>
          <span class="code">{{ storage?.provider }}</span>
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
              <span class="row__key">Provider</span>
              <span class="row__val">{{ storage.provider }}</span>
            </div>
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
                <span class="volume__fill" :style="{ transform: `scaleX(${v.usedBytes / v.totalBytes})` }" />
              </div>
            </div>
          </div>
        </div>
      </section>

      <section class="panel card">
        <header class="card__head">
          <h2 class="card__title">Data management</h2>
        </header>
        <p class="card__note">Export and deletion tools arrive with the backend integration.</p>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import { api } from '~/services/api/client'
import type { StorageInfo } from '~/services/api/types'
import { formatBytes } from '~/utils/catalog'

const { theme } = useTheme()
const storage = ref<StorageInfo | null>(null)
const usedRatio = computed(() => (storage.value ? storage.value.usedBytes / storage.value.totalBytes : 0))
const usedPct = computed(() => Math.round(usedRatio.value * 100))

onMounted(async () => {
  storage.value = await api.getStorageInfo()
})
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
  font-weight: 500;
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
  font-family: var(--font-mono);
  font-size: 11px;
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
  height: 4px;
  background: var(--line);
  overflow: hidden;
  margin-bottom: 14px;
}
.storage__fill {
  display: block;
  height: 100%;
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
  height: 2px;
  background: var(--line);
  overflow: hidden;
}
.volume__fill {
  display: block;
  height: 100%;
  background: var(--text-2);
  transform-origin: left;
  transition: transform var(--dur-4) var(--ease);
}
@media (max-width: 767px) {
  .settings__grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
