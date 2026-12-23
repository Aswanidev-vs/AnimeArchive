/// <reference types="bun" />
import { afterEach, describe, expect, it } from 'bun:test'
import {
  ambientCssVars,
  cacheAmbient,
  clearAmbientCache,
  getCachedAmbient,
  isAmbientCorsBlocked,
  markAmbientCorsBlocked,
  paletteFromPixels,
} from './ambient'

type Rgba = [number, number, number, number]

function pixels(entries: [Rgba, number][]): { data: number[]; width: number; height: number } {
  const data: number[] = []
  for (const [color, count] of entries) {
    for (let i = 0; i < count; i += 1) data.push(...color)
  }
  const total = entries.reduce((sum, [, count]) => sum + count, 0)
  const width = 16
  const height = Math.ceil(total / width)
  return { data, width, height }
}

const palette = (entries: [Rgba, number][]) => {
  const { data, width, height } = pixels(entries)
  return paletteFromPixels(data, width, height)
}

afterEach(() => {
  clearAmbientCache()
})

describe('paletteFromPixels', () => {
  it('returns null when there are no opaque pixels', () => {
    const data = new Array(16 * 16 * 4).fill(0)
    expect(paletteFromPixels(data, 16, 16)).toBeNull()
    expect(paletteFromPixels([], 0, 0)).toBeNull()
  })

  it('ignores near-black and washed-out pixels when picking the dominant colour', () => {
    const result = palette([
      [[5, 5, 8, 255], 120],
      [[40, 90, 230, 255], 80],
      [[250, 250, 250, 255], 56],
    ])
    expect(result).not.toBeNull()
    const [r, g, b] = result!.primary
    expect(b).toBeGreaterThan(180)
    expect(b).toBeGreaterThan(r)
    expect(b).toBeGreaterThan(g)
    // The washed-out white never becomes the accent glow.
    expect(result!.secondary[0]).toBeLessThan(220)
  })

  it('picks a distinct vivid accent as the secondary colour', () => {
    const result = palette([
      [[20, 120, 120, 255], 180],
      [[230, 90, 30, 255], 76],
    ])
    expect(result).not.toBeNull()
    expect(result!.primary[1]).toBeGreaterThan(result!.primary[0])
    expect(result!.secondary[0]).toBeGreaterThan(180)
    expect(result!.secondary[0]).toBeGreaterThan(result!.secondary[2])
  })

  it('derives the edge colour from the border ring', () => {
    // 16×16 grid: green border (60 cells) around a purple centre (196 cells).
    const data: number[] = []
    for (let y = 0; y < 16; y += 1) {
      for (let x = 0; x < 16; x += 1) {
        const border = x === 0 || y === 0 || x === 15 || y === 15
        data.push(...(border ? [30, 160, 60, 255] : [120, 40, 170, 255]))
      }
    }
    const result = paletteFromPixels(data, 16, 16)
    expect(result).not.toBeNull()
    expect(result!.primary[2]).toBeGreaterThan(result!.primary[1])
    expect(result!.edge[1]).toBeGreaterThan(result!.edge[0])
    expect(result!.edge[1]).toBeGreaterThan(result!.edge[2])
  })

  it('falls back to the filtered primary when the border is near-black', () => {
    const data: number[] = []
    for (let y = 0; y < 16; y += 1) {
      for (let x = 0; x < 16; x += 1) {
        const border = x === 0 || y === 0 || x === 15 || y === 15
        data.push(...(border ? [5, 5, 8, 255] : [200, 60, 40, 255]))
      }
    }
    const result = paletteFromPixels(data, 16, 16)
    expect(result).not.toBeNull()
    expect(result!.primary[0]).toBeGreaterThan(180)
    expect(result!.edge[0]).toBeGreaterThan(180)
    expect(result!.edge[0]).toBeGreaterThan(result!.edge[2])
  })

  it('falls back to all opaque pixels when every pixel is near-black', () => {
    const result = palette([[[3, 3, 5, 255], 64]])
    expect(result).not.toBeNull()
    expect(result!.primary).toEqual([3, 3, 5])
  })

  it('formats palette triples as CSS custom properties', () => {
    expect(
      ambientCssVars({ primary: [1, 2, 3], secondary: [4, 5, 6], edge: [7, 8, 9] }),
    ).toEqual({
      '--ambient-primary': '1 2 3',
      '--ambient-secondary': '4 5 6',
      '--ambient-edge': '7 8 9',
    })
  })
})

describe('ambient palette cache', () => {
  it('stores and retrieves palettes, including misses', () => {
    const sample = { primary: [1, 2, 3] as [number, number, number], secondary: [4, 5, 6] as [number, number, number], edge: [7, 8, 9] as [number, number, number] }
    expect(getCachedAmbient('missing')).toBeUndefined()
    cacheAmbient('cut-1', sample)
    expect(getCachedAmbient('cut-1')).toEqual(sample)
    cacheAmbient('cut-2', null)
    expect(getCachedAmbient('cut-2')).toBeNull()
  })

  it('evicts the least-recently-used entry past its limit', () => {
    for (let i = 0; i < 85; i += 1) cacheAmbient(`cut-${i}`, null)
    expect(getCachedAmbient('cut-0')).toBeUndefined()
    expect(getCachedAmbient('cut-84')).toBeNull()
  })

  it('remembers CORS-blocked cuts until the cache is cleared', () => {
    expect(isAmbientCorsBlocked('cut-x')).toBe(false)
    markAmbientCorsBlocked('cut-x')
    expect(isAmbientCorsBlocked('cut-x')).toBe(true)
    clearAmbientCache()
    expect(isAmbientCorsBlocked('cut-x')).toBe(false)
  })
})
