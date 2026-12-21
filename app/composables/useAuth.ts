import { computed } from 'vue'
import { useSessionQuery } from '~/services/api/queries'

/**
 * Session-derived capability flags shared by every page and nav surface.
 *
 * The public site is read-only: `isSignedIn` unlocks curation (upload, edit,
 * delete, favourites, collections) and `isStaff` unlocks the admin console and
 * archive-wide data management. The API enforces the same rules server-side.
 */
export function useAuth() {
  const { data, isPending } = useSessionQuery()
  const user = computed(() => data.value ?? null)
  const isSignedIn = computed(() => Boolean(user.value))
  const isStaff = computed(() => Boolean(user.value?.isStaff))
  return { user, isSignedIn, isStaff, isPending }
}
