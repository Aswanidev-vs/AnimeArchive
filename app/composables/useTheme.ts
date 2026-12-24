import { computed, watch } from 'vue'

export type ThemeMode = 'dark' | 'light' | 'system' | 'custom'
export type ResolvedTheme = 'dark' | 'light'

export interface CustomTheme {
  /** Accent fill color as `#rrggbb` (button fills); text accent is derived. */
  accent: string
  base: ResolvedTheme
}

const MODE_KEY = 'aa-theme'
const CUSTOM_KEY = 'aa-theme-custom'
const VALID_MODES: ThemeMode[] = ['dark', 'light', 'system', 'custom']
const DEFAULT_CUSTOM: CustomTheme = { accent: '#5866e0', base: 'dark' }
/* Every surface the text-role accent renders on, per base (mirrors the
   bg/surface/elevated/raised order in tokens.css). The accent must reach
   the contrast target on all of them — raised is the binding one. */
const SURFACES: Record<ResolvedTheme, string[]> = {
  dark: ['#07080c', '#10131b', '#171b26', '#202636'],
  light: ['#e9ecf5', '#ffffff', '#f3f5fb', '#e6eaf4'],
}
const INK_DARK = '#10131b'
const INK_LIGHT = '#ffffff'

type Rgb = [number, number, number]

export function hexToRgb(hex: string): Rgb | null {
  const match = /^#?([0-9a-f]{6})$/i.exec(hex.trim())
  if (!match?.[1]) return null
  const value = parseInt(match[1], 16)
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255]
}

export function rgbToHex([r, g, b]: Rgb): string {
  const part = (v: number) => Math.round(v).toString(16).padStart(2, '0')
  return `#${part(r)}${part(g)}${part(b)}`
}

export function relativeLuminance([r, g, b]: Rgb): number {
  const channel = (v: number) => {
    const s = v / 255
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
}

export function contrastRatio(a: string, b: string): number {
  const rgbA = hexToRgb(a)
  const rgbB = hexToRgb(b)
  if (!rgbA || !rgbB) return 1
  const lumA = relativeLuminance(rgbA)
  const lumB = relativeLuminance(rgbB)
  const [light, dark] = lumA >= lumB ? [lumA, lumB] : [lumB, lumA]
  return (light + 0.05) / (dark + 0.05)
}

/**
 * Blend ``hex`` toward white/black until it reaches ``target`` contrast on
 * every background — the text-role accent stays ≥4.5:1 wherever it renders,
 * no matter what fill color the member picks for a custom theme. The blend
 * pole is whichever of white/black reads better worst-case, so mid-luminance
 * backgrounds (where white alone cannot reach the target) blend to black.
 */
export function adjustForContrast(
  hex: string,
  backgroundHex: string | string[],
  target = 4.5,
): string {
  const rgb = hexToRgb(hex)
  const backgrounds = (Array.isArray(backgroundHex) ? backgroundHex : [backgroundHex])
    .filter((value) => hexToRgb(value) !== null)
  if (!rgb || backgrounds.length === 0) return hex
  const passes = (candidate: string) =>
    backgrounds.every((bg) => contrastRatio(candidate, bg) >= target)
  if (passes(rgbToHex(rgb))) return rgbToHex(rgb)
  const worstWhite = Math.min(...backgrounds.map((bg) => contrastRatio('#ffffff', bg)))
  const worstBlack = Math.min(...backgrounds.map((bg) => contrastRatio('#000000', bg)))
  const goal: Rgb = worstWhite >= worstBlack ? [255, 255, 255] : [0, 0, 0]
  for (let step = 1; step <= 20; step += 1) {
    const t = step / 20
    const blended = rgbToHex(rgb.map((v, i) => v + (goal[i]! - v) * t) as Rgb)
    if (passes(blended)) return blended
  }
  return rgbToHex(goal)
}

export interface CustomThemeVars {
  accent: string
  accentFill: string
  accentFillHover: string
  accentSoft: string
  accentInk: string
}

export function deriveCustomVars(custom: CustomTheme): CustomThemeVars {
  const rgb = hexToRgb(custom.accent) ?? hexToRgb(DEFAULT_CUSTOM.accent)!
  const fill = rgbToHex(rgb)
  const accentSoftAlpha = custom.base === 'dark' ? 0.2 : 0.12
  return {
    accent: adjustForContrast(fill, SURFACES[custom.base]),
    accentFill: fill,
    accentFillHover: rgbToHex(rgb.map((v) => Math.round(v * 0.88)) as Rgb),
    accentSoft: `rgba(${rgb.join(', ')}, ${accentSoftAlpha})`,
    accentInk:
      contrastRatio(fill, INK_DARK) >= contrastRatio(fill, INK_LIGHT)
        ? INK_DARK
        : INK_LIGHT,
  }
}

export function normalizeCustomTheme(value: unknown): CustomTheme {
  if (!value || typeof value !== 'object') return { ...DEFAULT_CUSTOM }
  const raw = value as { accent?: unknown, base?: unknown }
  const accent = typeof raw.accent === 'string' && hexToRgb(raw.accent)
    ? rgbToHex(hexToRgb(raw.accent)!)
    : DEFAULT_CUSTOM.accent
  return { accent, base: raw.base === 'light' ? 'light' : 'dark' }
}

const CUSTOM_CSS_VARS: Record<keyof CustomThemeVars, string> = {
  accent: '--accent',
  accentFill: '--accent-fill',
  accentFillHover: '--accent-fill-hover',
  accentSoft: '--accent-soft',
  accentInk: '--accent-ink',
}

let systemListenerBound = false

// One shared instance per app: every caller (switcher, settings, init) must
// read and write the same theme, or the controls can disagree. ``mode`` is
// what the member picked; ``theme`` is the resolved dark/light actually
// painted (data-theme), so existing token CSS keeps working unchanged.
export function useTheme() {
  const mode = useState<ThemeMode>('aa-theme-mode', () => 'dark')
  const custom = useState<CustomTheme>('aa-theme-custom-state', () => ({
    ...DEFAULT_CUSTOM,
  }))
  const systemDark = useState<boolean>('aa-theme-system-dark', () => true)

  const resolved = computed<ResolvedTheme>(() =>
    mode.value === 'system'
      ? systemDark.value ? 'dark' : 'light'
      : mode.value === 'custom'
        ? custom.value.base
        : mode.value,
  )

  const apply = () => {
    if (!import.meta.client) return
    document.documentElement.setAttribute('data-theme', resolved.value)
    try {
      localStorage.setItem(MODE_KEY, mode.value)
      if (mode.value === 'custom') {
        localStorage.setItem(CUSTOM_KEY, JSON.stringify(custom.value))
      }
    } catch {
      /* storage unavailable: theme still applies for this session */
    }
    const style = document.documentElement.style
    if (mode.value === 'custom') {
      const vars = deriveCustomVars(custom.value)
      for (const key of Object.keys(CUSTOM_CSS_VARS) as (keyof CustomThemeVars)[]) {
        style.setProperty(CUSTOM_CSS_VARS[key], vars[key])
      }
    } else {
      for (const cssVar of Object.values(CUSTOM_CSS_VARS)) {
        style.removeProperty(cssVar)
      }
    }
  }

  const init = () => {
    if (!import.meta.client) return
    try {
      const saved = localStorage.getItem(MODE_KEY)
      if (saved && VALID_MODES.includes(saved as ThemeMode)) {
        mode.value = saved as ThemeMode
      }
      const savedCustom = localStorage.getItem(CUSTOM_KEY)
      if (savedCustom) {
        custom.value = normalizeCustomTheme(JSON.parse(savedCustom))
      }
    } catch {
      /* keep defaults */
    }
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    systemDark.value = media.matches
    if (!systemListenerBound) {
      systemListenerBound = true
      media.addEventListener?.('change', (event) => {
        systemDark.value = event.matches
      })
    }
    apply()
  }

  const setMode = (next: ThemeMode) => {
    mode.value = next
    apply()
  }

  const setCustomAccent = (hex: string) => {
    const rgb = hexToRgb(hex)
    if (!rgb) return
    custom.value = { ...custom.value, accent: rgbToHex(rgb) }
    apply()
  }

  const setCustomBase = (base: ResolvedTheme) => {
    custom.value = { ...custom.value, base }
    apply()
  }

  // Quick flip for the header switcher: always lands on an explicit
  // light/dark mode opposite the one currently painted.
  const toggle = () => {
    mode.value = resolved.value === 'dark' ? 'light' : 'dark'
    apply()
  }

  watch([mode, custom, systemDark], apply)
  return {
    theme: resolved,
    mode,
    custom,
    resolved,
    setMode,
    setCustomAccent,
    setCustomBase,
    toggle,
    init,
    apply,
  }
}
