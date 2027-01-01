/* Archive formatting: one place for numbers, codes and dates.
   Every figure in the interface is tabular and every cut carries its slug. */

export const catalogNo = (id: string, prefix = 'AA', pad = 3) => {
  const digits = id.replace(/\D/g, '')
  return `${prefix}-${(digits || '0').padStart(pad, '0')}`
}

export const cutNo = (id: string) => catalogNo(id, 'CUT', 3)

/** Archive code prefix by media type: Screenshots → CUT, Clips (video) → VID,
   Audio → AUD. Falls back to CUT when the mime type is unknown. */
export const mediaNo = (item: { id: string; mimeType?: string | null }) => {
  const mime = item.mimeType || ''
  const prefix = mime.startsWith('video/') ? 'VID' : mime.startsWith('audio/') ? 'AUD' : 'CUT'
  return catalogNo(item.id, prefix, 3)
}

export const animeNo = (id: string) => catalogNo(id, 'AN', 2)
export const collectionNo = (id: string) => catalogNo(id, 'CL', 2)

export const episodeNo = (episodeId?: string | null) => {
  const n = (episodeId || '').split('-').pop() || '1'
  return `E${n.padStart(2, '0')}`
}

/** Episode badge for any archive image: artworks never show an episode code. */
export const frameEpisodeLabel = (item: { kind?: string; episodeId?: string | null }) =>
  item.kind === 'artwork' ? 'Artwork' : episodeNo(item.episodeId)

export const formatBytes = (bytes: number) => {
  const gb = bytes / 1024 / 1024 / 1024
  if (gb >= 1) return `${gb.toFixed(1)} GB`
  return `${(bytes / 1024 / 1024).toFixed(0)} MB`
}

export const timeAgo = (iso: string) => {
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000)
  if (days <= 0) return 'today'
  if (days === 1) return 'yesterday'
  if (days < 30) return `${days} days ago`
  return new Date(iso).toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' })
}

export const shortDate = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' })

export const shortDateTime = (iso: string) =>
  new Date(iso).toLocaleString(undefined, {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })

export const dimensions = (width?: number, height?: number) =>
  width && height ? `${width} × ${height}` : ''
