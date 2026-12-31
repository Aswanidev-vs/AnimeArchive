<template>
  <header class="appheader">
    <div class="appheader__left">
    <NuxtLink to="/" class="brand" aria-label="AnimeArchive home">
      <span class="brand__mark">
        <img src="/logo.png" alt="" />
      </span>
      <span class="brand__name">Anime<span>Archive</span></span>
    </NuxtLink>

    <button class="search-trigger" type="button" @click="openSearch">
      <Search :size="16" />
      <span class="search-trigger__label">Search cuts, series, episodes…</span>
      <kbd class="kbd">Ctrl K</kbd>
    </button>
    </div>

    <nav class="topnav" aria-label="Primary">
      <NuxtLink to="/gallery" class="topnav__link" active-class="topnav__link--active">
        <Images :size="15" />
        Gallery
      </NuxtLink>
      <NuxtLink to="/multimedia" class="topnav__link" active-class="topnav__link--active">
        <Film :size="15" />
        Multimedia
      </NuxtLink>
    </nav>

    <div class="appheader__right">
      <ThemeSwitcher />
      <NuxtLink v-if="isSignedIn" to="/upload" class="btn btn--primary btn--sm">
        <Plus :size="15" />
        Upload
      </NuxtLink>
      <NuxtLink v-else to="/settings" class="btn btn--sm">
        <LogIn :size="15" />
        Sign in
      </NuxtLink>
      <div v-if="members.length" class="avatars" role="group" aria-label="Collaborators">
        <span
          v-for="member in members"
          :key="member.id"
          class="avatar"
          role="img"
          :aria-label="member.name"
          :title="member.name"
        >
          <img
            v-if="avatarForMember(member)"
            :src="avatarForMember(member)"
            alt=""
            @error="markAvatarFailed(member)"
          />
          <template v-else>{{ initial(member) }}</template>
        </span>
      </div>
    </div>
  </header>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Search, Plus, LogIn, Images, Film } from '@lucide/vue'
import { useAuth } from '~/composables/useAuth'
import { useMembersQuery } from '~/services/api/queries'
import type { MemberProfile } from '~/services/api/types'

const { isSignedIn } = useAuth()
const { data: membersData } = useMembersQuery()
const members = computed<MemberProfile[]>(() => membersData.value ?? [])
const failedAvatars = ref<Record<string, string>>({})

const avatarForMember = (member: MemberProfile) =>
  member.avatarUrl && failedAvatars.value[member.id] !== member.avatarUrl
    ? member.avatarUrl
    : ''

const markAvatarFailed = (member: MemberProfile) => {
  if (member.avatarUrl) {
    failedAvatars.value = { ...failedAvatars.value, [member.id]: member.avatarUrl }
  }
}

const initial = (member: MemberProfile) => {
  const name = (member.name || member.username || '?').trim()
  return (name.charAt(0) || '?').toUpperCase()
}

const openSearch = () => {
  window.dispatchEvent(new CustomEvent('aa:open-search'))
}
</script>

<style scoped>
.appheader {
  display: none;
  align-items: center;
  gap: 20px;
  height: 64px;
  padding: 0 20px;
  border-bottom: 1px solid var(--line);
  background: var(--surface);
  position: sticky;
  top: 0;
  z-index: var(--z-header);
}
@media (min-width: 900px) {
  .appheader {
    display: flex;
  }
}

.appheader__left {
  display: flex;
  align-items: center;
  gap: 20px;
  flex: 1;
  min-width: 0;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 188px;
  flex-shrink: 0;
  min-width: 0;
}
.brand__mark {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: 10px;
  background: var(--elevated);
  border: 1px solid var(--line);
}
.brand__mark img {
  width: 22px;
  height: 22px;
  object-fit: contain;
}
.brand__name {
  font-family: var(--font-display);
  font-size: 16px;
  line-height: 20px;
  font-weight: 700;
  letter-spacing: -0.03em;
  white-space: nowrap;
}
.brand__name span {
  color: var(--accent);
}

.search-trigger {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  /* Let the field shrink first so the right-hand controls never get pushed out. */
  min-width: 0;
  max-width: 390px;
  height: 38px;
  padding: 0 10px 0 14px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--elevated);
  color: var(--text-muted);
  font-size: 13px;
  cursor: pointer;
  transition:
    border-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.search-trigger:hover {
  border-color: var(--line-strong);
  color: var(--text-2);
}
.search-trigger:active {
  background: var(--raised);
}
.search-trigger__label {
  flex: 1;
  text-align: left;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

/* Centered section switcher filling the header's free space. */
.topnav {
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--elevated);
}
.topnav__link {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 14px;
  border-radius: var(--r-pill);
  font-size: 13px;
  font-weight: 500;
  color: var(--text-muted);
  white-space: nowrap;
  transition:
    color var(--dur-1) var(--ease),
    background var(--dur-1) var(--ease);
}
.topnav__link:hover {
  color: var(--text-2);
}
.topnav__link--active {
  background: var(--raised);
  color: var(--text);
  font-weight: 600;
}

.appheader__right {
  display: flex;
  align-items: center;
  gap: 8px;
  /* No margin-left:auto here: the topnav's margin-inline:auto already splits
     the free space, and a third auto margin would push it right of center. */
  /* Equal flex sides around the topnav keep it centered in the header. */
  flex: 1;
  justify-content: flex-end;
}
.avatars {
  display: flex;
  gap: 0;
  margin-left: 4px;
}
.avatar {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  overflow: hidden;
  border-radius: var(--r-pill);
  background: var(--raised);
  border: 2px solid var(--surface);
  font-size: 11px;
  font-weight: 700;
  color: var(--text-2);
}
.avatar img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.avatar + .avatar {
  margin-left: -8px;
}

/* Tablet: the shortcut badge costs more than the label can spare. */
@media (max-width: 1023px) {
  .appheader {
    gap: 14px;
  }
  .brand {
    width: auto;
  }
  .search-trigger .kbd {
    display: none;
  }
}
/* Touch: the brand link and search field are tap targets too. */
@media (hover: none) {
  .brand {
    min-height: 44px;
  }
  .search-trigger {
    min-height: 44px;
  }
  .topnav__link {
    min-height: 44px;
  }
}
</style>
