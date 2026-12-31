import type { Component } from 'vue'
import {
  Home,
  Images,
  Library,
  FolderKanban,
  Heart,
  HeartPulse,
  Clock,
  ScrollText,
  ShieldCheck,
  Film,
} from '@lucide/vue'

export interface NavItem {
  id: string
  to: string
  label: string
  icon: Component
  badgeKey?: 'favourites'
  requiresAuth?: boolean
  requiresStaff?: boolean
}

export interface NavSection {
  id: string
  label: string
  collapsible?: boolean
  defaultOpen?: boolean
  requiresStaff?: boolean
  items: NavItem[]
}

/**
 * Single registry for primary sidebar navigation.
 * Add future multimedia tools (e.g. Frame Extractor, GIF Maker, Batch Tagger)
 * inside the `tools` section without editing AppSidebar.vue.
 */
export const SIDEBAR_SECTIONS: NavSection[] = [
  {
    id: 'browse',
    label: 'Browse',
    items: [
      { id: 'home', to: '/', label: 'Home', icon: Home },
      { id: 'gallery', to: '/gallery', label: 'Gallery', icon: Images },
      { id: 'multimedia', to: '/multimedia', label: 'Multimedia', icon: Film },
      { id: 'recent', to: '/recent', label: 'Recently added', icon: Clock },
    ],
  },
  {
    id: 'library',
    label: 'Your archive',
    items: [
      { id: 'anime', to: '/anime', label: 'Anime library', icon: Library },
      { id: 'collections', to: '/collections', label: 'Collections', icon: FolderKanban },
      { id: 'favourites', to: '/favourites', label: 'Favourites', icon: Heart, badgeKey: 'favourites' },
    ],
  },
  {
    id: 'tools',
    label: 'Tools',
    collapsible: true,
    defaultOpen: true,
    items: [],
  },
  {
    id: 'admin',
    label: 'Admin',
    collapsible: true,
    defaultOpen: false,
    requiresStaff: true,
    items: [
      { id: 'admin-overview', to: '/admin', label: 'Admin overview', icon: ShieldCheck, requiresStaff: true },
      { id: 'system-status', to: '/status', label: 'System status', icon: HeartPulse, requiresStaff: true },
      { id: 'activity-log', to: '/log', label: 'Activity log', icon: ScrollText, requiresStaff: true },
    ],
  },
]
