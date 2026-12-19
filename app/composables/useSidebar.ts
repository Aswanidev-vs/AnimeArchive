// Shared with the layout grid: the sidebar toggle and the shell column must
// collapse together, or the rail squeezes while the column stays wide.
const STORAGE_KEY = 'aa-sidebar-collapsed'
// Below this width the 208px rail leaves too little room for page content.
const RAIL_COLLAPSE_BELOW = 1024
// Expanding again waits for a little extra width: the dead band stops a window
// dragged a pixel across the breakpoint from flickering rail ↔ full sidebar.
const RAIL_EXPAND_FROM = 1080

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
    const stored = localStorage.getItem(STORAGE_KEY)
    pref.value = stored === '1'
    narrow.value = window.innerWidth < RAIL_COLLAPSE_BELOW
    if (followAttached) return
    followAttached = true
    // Hysteresis: collapse below the lower bound, expand only past the upper
    // one, and hold the current state across the dead band between them.
    window.addEventListener('resize', () => {
      const width = window.innerWidth
      const next =
        width < RAIL_COLLAPSE_BELOW ? true : width >= RAIL_EXPAND_FROM ? false : narrow.value
      if (next === narrow.value) return
      narrow.value = next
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
