// Shared with the layout grid: the sidebar toggle and the shell column must
// collapse together, or the rail squeezes while the column stays wide.
const STORAGE_KEY = 'aa-sidebar-collapsed'
// Below this width the 208px rail leaves too little room for page content.
const RAIL_BREAKPOINT = 1024

export function useSidebar() {
  const collapsed = useState<boolean>('aa-sidebar-state', () => false)

  const init = () => {
    if (!import.meta.client) return
    const stored = localStorage.getItem(STORAGE_KEY)
    if (stored === '1' || stored === '0') {
      collapsed.value = stored === '1'
      return
    }
    collapsed.value = window.matchMedia(`(max-width: ${RAIL_BREAKPOINT - 1}px)`).matches
  }

  const toggle = () => {
    collapsed.value = !collapsed.value
    if (import.meta.client) localStorage.setItem(STORAGE_KEY, collapsed.value ? '1' : '0')
  }

  return { collapsed, init, toggle }
}
