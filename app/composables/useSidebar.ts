// Shared with the layout grid: the sidebar toggle and the shell column must
// collapse together, or the rail squeezes while the column stays wide.
const STORAGE_KEY = 'aa-sidebar-collapsed'
// Below this width the 208px rail leaves too little room for page content.
const RAIL_BREAKPOINT = 1024

// The resize listener is global, so it is attached once even though several
// components call init().
let followAttached = false

export function useSidebar() {
  // The persisted desktop preference. '1' means the user wants the rail.
  const pref = useState<boolean>('aa-sidebar-pref', () => false)
  // Viewport is too narrow for an expanded rail: the shell is a half-screen
  // window snapped to the side, a tablet, or a portrait phone.
  const narrow = useState<boolean>('aa-sidebar-narrow', () => false)
  // A toggle made while narrow is a session-only override of the forced rail;
  // crossing the breakpoint drops it in favour of the stored preference.
  const override = useState<boolean | null>('aa-sidebar-override', () => null)

  const collapsed = computed(() => (narrow.value ? (override.value ?? true) : pref.value))

  const init = () => {
    if (!import.meta.client) return
    const rail = window.matchMedia(`(max-width: ${RAIL_BREAKPOINT - 1}px)`)
    const stored = localStorage.getItem(STORAGE_KEY)
    pref.value = stored === '1'
    narrow.value = rail.matches
    if (followAttached) return
    followAttached = true
    // Always following the viewport: snapping a window to half screen has to
    // collapse the rail, and snapping it back has to restore the saved choice.
    rail.addEventListener('change', (event) => {
      narrow.value = event.matches
      override.value = null
    })
  }

  const toggle = () => {
    if (narrow.value) {
      override.value = !collapsed.value
      return
    }
    pref.value = !pref.value
    if (import.meta.client) localStorage.setItem(STORAGE_KEY, pref.value ? '1' : '0')
  }

  return { collapsed, init, toggle }
}
