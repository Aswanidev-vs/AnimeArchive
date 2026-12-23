/**
 * Dynamic ambient palette for the image viewer.
 *
 * The current image is downsampled once to 16×16 on the CPU and reduced to
 * three colours (dominant, accent, edge). The viewer paints those as static
 * layered gradients over the dark booth and cross-fades between two cached
 * layers — no blur filters, shaders, per-frame work, or GPU-only effects.
 */

export type Rgb = [number, number, number]

export interface AmbientPalette {
  primary: Rgb
  secondary: Rgb
  edge: Rgb
}

const SAMPLE_SIZE = 16
const CACHE_LIMIT = 80
const paletteCache = new Map<string, AmbientPalette | null>()

export function getCachedAmbient(key: string): AmbientPalette | null | undefined {
  if (!paletteCache.has(key)) return undefined
  const value = paletteCache.get(key) ?? null
  // Refresh recency (LRU).
  paletteCache.delete(key)
  paletteCache.set(key, value)
  return value
}

export function cacheAmbient(key: string, palette: AmbientPalette | null): void {
  paletteCache.delete(key)
  paletteCache.set(key, palette)
  while (paletteCache.size > CACHE_LIMIT) {
    const oldest = paletteCache.keys().next().value
    if (oldest === undefined) break
    paletteCache.delete(oldest)
  }
}

export function clearAmbientCache(): void {
  paletteCache.clear()
}

const luma = (r: number, g: number, b: number) =>
  (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255

function saturation(r: number, g: number, b: number): number {
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  return max === 0 ? 0 : (max - min) / max
}

function colorDistance(a: Rgb, b: Rgb): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])
}

function roundedAverage(sum: [number, number, number], count: number): Rgb {
  return [
    Math.round(sum[0] / count),
    Math.round(sum[1] / count),
    Math.round(sum[2] / count),
  ]
}

function isBalancedPixel(r: number, g: number, b: number): boolean {
  const lightness = luma(r, g, b)
  const sat = saturation(r, g, b)
  const max = Math.max(r, g, b)
  // Ignore near-black and washed-out/near-white pixels so one dark corner or
  // a blown highlight cannot dominate the glow.
  if (max < 28 || lightness < 0.055) return false
  if (lightness > 0.94) return false
  if (lightness > 0.8 && sat < 0.12) return false
  return true
}

interface SamplePixel {
  r: number
  g: number
  b: number
  edge: boolean
}

/**
 * Build a palette from RGBA pixel data (any small sample grid).
 * Exported separately from the canvas path so it is unit-testable in Node.
 */
export function paletteFromPixels(
  data: Uint8ClampedArray | number[],
  width: number,
  height: number,
): AmbientPalette | null {
  if (width <= 0 || height <= 0) return null
  const allOpaque: SamplePixel[] = []
  const balanced: SamplePixel[] = []
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const index = (y * width + x) * 4
      const r = data[index] ?? 0
      const g = data[index + 1] ?? 0
      const b = data[index + 2] ?? 0
      const a = data[index + 3] ?? 0
      if (a < 128) continue
      const pixel: SamplePixel = {
        r,
        g,
        b,
        edge: x === 0 || y === 0 || x === width - 1 || y === height - 1,
      }
      allOpaque.push(pixel)
      if (isBalancedPixel(r, g, b)) balanced.push(pixel)
    }
  }
  if (!allOpaque.length) return null
  const source = balanced.length ? balanced : allOpaque

  interface Bucket {
    count: number
    sumR: number
    sumG: number
    sumB: number
  }
  const buckets = new Map<string, Bucket>()
  let edgeCount = 0
  const edgeSum: [number, number, number] = [0, 0, 0]
  let fallbackEdgeCount = 0
  const fallbackEdgeSum: [number, number, number] = [0, 0, 0]

  for (const pixel of source) {
    const key = `${pixel.r >> 4},${pixel.g >> 4},${pixel.b >> 4}`
    const bucket = buckets.get(key)
    if (bucket) {
      bucket.count += 1
      bucket.sumR += pixel.r
      bucket.sumG += pixel.g
      bucket.sumB += pixel.b
    } else {
      buckets.set(key, {
        count: 1,
        sumR: pixel.r,
        sumG: pixel.g,
        sumB: pixel.b,
      })
    }
    if (pixel.edge) {
      edgeCount += 1
      edgeSum[0] += pixel.r
      edgeSum[1] += pixel.g
      edgeSum[2] += pixel.b
    }
  }
  if (!edgeCount) {
    for (const pixel of allOpaque) {
      if (!pixel.edge) continue
      fallbackEdgeCount += 1
      fallbackEdgeSum[0] += pixel.r
      fallbackEdgeSum[1] += pixel.g
      fallbackEdgeSum[2] += pixel.b
    }
  }

  const entries = [...buckets.values()]
    .map((bucket) => {
      const avg = roundedAverage([bucket.sumR, bucket.sumG, bucket.sumB], bucket.count)
      const avgSat = saturation(avg[0], avg[1], avg[2])
      return {
        avg,
        count: bucket.count,
        score: (0.3 + avgSat) * Math.sqrt(bucket.count),
      }
    })
    .sort((a, b) => b.count - a.count)
  const primary = entries[0]?.avg ?? [128, 128, 128]
  let secondary: Rgb | null = null
  let bestSecondaryScore = -Infinity
  for (const entry of entries.slice(1)) {
    if (colorDistance(primary, entry.avg) < 55) continue
    if (entry.score > bestSecondaryScore) {
      bestSecondaryScore = entry.score
      secondary = entry.avg
    }
  }
  if (!secondary) {
    // No distinct hue: lift the dominant colour for a softer second glow.
    secondary = [
      Math.min(255, Math.round(primary[0] * 0.7 + 90)),
      Math.min(255, Math.round(primary[1] * 0.7 + 90)),
      Math.min(255, Math.round(primary[2] * 0.7 + 90)),
    ]
  }
  const edge = edgeCount
    ? roundedAverage(edgeSum, edgeCount)
    : fallbackEdgeCount
      ? roundedAverage(fallbackEdgeSum, fallbackEdgeCount)
      : primary
  return { primary, secondary, edge }
}

/** Downsample an already-loaded image to 16×16 and extract its palette. */
export function extractAmbientPalette(image: HTMLImageElement): AmbientPalette | null {
  const width = image.naturalWidth || image.width
  const height = image.naturalHeight || image.height
  if (!width || !height) return null
  const canvas = document.createElement('canvas')
  canvas.width = SAMPLE_SIZE
  canvas.height = SAMPLE_SIZE
  const context = canvas.getContext('2d', { willReadFrequently: true })
  if (!context) return null
  context.drawImage(image, 0, 0, SAMPLE_SIZE, SAMPLE_SIZE)
  try {
    const pixels = context.getImageData(0, 0, SAMPLE_SIZE, SAMPLE_SIZE).data
    return paletteFromPixels(pixels, SAMPLE_SIZE, SAMPLE_SIZE)
  } catch {
    // Cross-origin without CORS headers taints the canvas; fail soft.
    return null
  }
}

/** CSS custom properties consumed by the viewer's layered gradient CSS. */
export function ambientCssVars(palette: AmbientPalette): Record<string, string> {
  return {
    '--ambient-primary': palette.primary.join(' '),
    '--ambient-secondary': palette.secondary.join(' '),
    '--ambient-edge': palette.edge.join(' '),
  }
}
