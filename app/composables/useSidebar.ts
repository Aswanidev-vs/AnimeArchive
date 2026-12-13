// Shared with the layout grid: the sidebar toggle and the shell column must
// collapse together, or the rail squeezes while the column stays wide.
export function useSidebar() {
  const collapsed = useState<boolean>('aa-sidebar-state', () => false)

  const init = () => {
    if (import.meta.client) {
      collapsed.value = localStorage.getItem('aa-sidebar-collapsed') === '1'
    }
  }

  const toggle = () => {
    collapsed.value = !collapsed.value
    if (import.meta.client) localStorage.setItem('aa-sidebar-collapsed', collapsed.value ? '1' : '0')
  }

  return { collapsed, init, toggle }
}
