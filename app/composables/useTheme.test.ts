/// <reference types="bun" />
import { describe, expect, it } from 'bun:test'

import {
  adjustForContrast,
  contrastRatio,
  deriveCustomVars,
  hexToRgb,
  normalizeCustomTheme,
  relativeLuminance,
} from './useTheme'

describe('hexToRgb', () => {
  it('parses six-digit hex with or without #', () => {
    expect(hexToRgb('#5866e0')).toEqual([88, 102, 224])
    expect(hexToRgb('5866E0')).toEqual([88, 102, 224])
  })

  it('rejects anything else', () => {
    expect(hexToRgb('#abc')).toBeNull()
    expect(hexToRgb('not-a-color')).toBeNull()
    expect(hexToRgb('')).toBeNull()
  })
})

describe('contrastRatio', () => {
  it('is 21 for black on white and 1 for identical colors', () => {
    expect(contrastRatio('#000000', '#ffffff')).toBeCloseTo(21, 1)
    expect(contrastRatio('#5866e0', '#5866e0')).toBeCloseTo(1, 5)
  })

  it('is symmetric', () => {
    expect(contrastRatio('#10131b', '#a3adff')).toBeCloseTo(
      contrastRatio('#a3adff', '#10131b'),
      5,
    )
  })
})

describe('adjustForContrast', () => {
  it('darkens a washed-out color until it reads on white', () => {
    const adjusted = adjustForContrast('#ffff00', '#ffffff')
    expect(contrastRatio(adjusted, '#ffffff')).toBeGreaterThanOrEqual(4.5)
    expect(relativeLuminance(hexToRgb(adjusted)!)).toBeLessThan(
      relativeLuminance(hexToRgb('#ffff00')!),
    )
  })

  it('lightens a dim fill until it reads on the dark surface', () => {
    const adjusted = adjustForContrast('#5866e0', '#10131b')
    expect(contrastRatio(adjusted, '#10131b')).toBeGreaterThanOrEqual(4.5)
  })

  it('leaves already-readable colors unchanged', () => {
    expect(adjustForContrast('#10131b', '#ffffff')).toBe('#10131b')
  })

  it('reaches the target on a mid-luminance background by blending to black', () => {
    const adjusted = adjustForContrast('#a0a0a0', '#808080')
    expect(contrastRatio(adjusted, '#808080')).toBeGreaterThanOrEqual(4.5)
  })

  it('satisfies every background when given several', () => {
    const adjusted = adjustForContrast('#5866e0', ['#10131b', '#202636'])
    expect(contrastRatio(adjusted, '#10131b')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio(adjusted, '#202636')).toBeGreaterThanOrEqual(4.5)
  })
})

describe('deriveCustomVars', () => {
  it('derives a dark-base set with readable text accent and soft tint', () => {
    const vars = deriveCustomVars({ accent: '#e08a3c', base: 'dark' })
    expect(vars.accentFill).toBe('#e08a3c')
    expect(vars.accentSoft).toBe('rgba(224, 138, 60, 0.2)')
    expect(vars.accentFillHover).not.toBe(vars.accentFill)
    expect(contrastRatio(vars.accent, '#10131b')).toBeGreaterThanOrEqual(4.5)
    for (const bg of ['#07080c', '#171b26', '#202636']) {
      expect(contrastRatio(vars.accent, bg)).toBeGreaterThanOrEqual(4.5)
    }
    expect(vars.accentInk).toBe('#10131b')
  })

  it('derives a light-base set with a darker soft tint', () => {
    const vars = deriveCustomVars({ accent: '#e08a3c', base: 'light' })
    expect(vars.accentSoft).toBe('rgba(224, 138, 60, 0.12)')
    for (const bg of ['#e9ecf5', '#ffffff', '#f3f5fb', '#e6eaf4']) {
      expect(contrastRatio(vars.accent, bg)).toBeGreaterThanOrEqual(4.5)
    }
  })

  it('picks white ink on the default indigo fill', () => {
    const vars = deriveCustomVars({ accent: '#5866e0', base: 'dark' })
    expect(vars.accentInk).toBe('#ffffff')
  })

  it('picks dark ink on a bright green fill', () => {
    const vars = deriveCustomVars({ accent: '#00ff00', base: 'dark' })
    expect(vars.accentInk).toBe('#10131b')
  })
})

describe('normalizeCustomTheme', () => {
  it('falls back to defaults for garbage', () => {
    expect(normalizeCustomTheme(null)).toEqual({ accent: '#5866e0', base: 'dark' })
    expect(normalizeCustomTheme({ accent: '#12zz12', base: 'sepia' })).toEqual({
      accent: '#5866e0',
      base: 'dark',
    })
  })

  it('keeps valid values and normalizes the hex case', () => {
    expect(normalizeCustomTheme({ accent: '#FF8800', base: 'light' })).toEqual({
      accent: '#ff8800',
      base: 'light',
    })
  })
})
