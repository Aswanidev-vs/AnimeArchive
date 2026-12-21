import { ref } from 'vue'

export const AVATAR_STORAGE_PREFIX = 'animearchive:avatar:'

const avatars = ref<Record<string, string>>({})
let initialized = false

export const avatarStorageKey = (username: string) =>
  `${AVATAR_STORAGE_PREFIX}${username.trim().toLowerCase()}`

const isStoredAvatar = (value: string | null): value is string =>
  Boolean(value && /^data:image\/(png|jpeg|webp);base64,/.test(value))

function hydrate() {
  if (!import.meta.client) return
  const next: Record<string, string> = {}
  try {
    for (let index = 0; index < localStorage.length; index += 1) {
      const key = localStorage.key(index)
      if (!key || !key.startsWith(AVATAR_STORAGE_PREFIX)) continue
      const value = localStorage.getItem(key)
      if (isStoredAvatar(value)) {
        next[key.slice(AVATAR_STORAGE_PREFIX.length)] = value
      }
    }
    avatars.value = next
  } catch {
    /* Browser storage disabled: fall back to initials. */
  }
}

export function useLocalAvatars() {
  if (import.meta.client && !initialized) {
    initialized = true
    hydrate()
    window.addEventListener('storage', (event) => {
      if (event.key === null || event.key.startsWith(AVATAR_STORAGE_PREFIX)) hydrate()
    })
  }

  const avatarFor = (username: string) =>
    avatars.value[username.trim().toLowerCase()] ?? ''

  const setAvatar = (username: string, dataUrl: string) => {
    const key = avatarStorageKey(username)
    try {
      localStorage.setItem(key, dataUrl)
    } catch {
      throw new Error('Could not save the photo in this browser — storage is unavailable or full.')
    }
    avatars.value = {
      ...avatars.value,
      [key.slice(AVATAR_STORAGE_PREFIX.length)]: dataUrl,
    }
  }

  const removeAvatar = (username: string) => {
    const key = avatarStorageKey(username)
    try {
      localStorage.removeItem(key)
    } catch {
      throw new Error('Could not update this browser storage.')
    }
    const next = { ...avatars.value }
    delete next[key.slice(AVATAR_STORAGE_PREFIX.length)]
    avatars.value = next
  }

  return { avatars, avatarFor, setAvatar, removeAvatar }
}
