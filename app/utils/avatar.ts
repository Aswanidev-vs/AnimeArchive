export const AVATAR_EDGE = 256
export const AVATAR_MAX_BYTES = 5 * 1024 * 1024
export const AVATAR_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif']

export const isAvatarType = (type: string) => AVATAR_TYPES.includes(type)

export function loadAvatarDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const image = new Image()
    const cleanup = () => URL.revokeObjectURL(url)

    image.onload = () => {
      try {
        const sourceWidth = image.naturalWidth || image.width
        const sourceHeight = image.naturalHeight || image.height
        if (!sourceWidth || !sourceHeight) throw new Error('empty')
        const side = Math.min(sourceWidth, sourceHeight)
        const canvas = document.createElement('canvas')
        canvas.width = AVATAR_EDGE
        canvas.height = AVATAR_EDGE
        const context = canvas.getContext('2d')
        if (!context) throw new Error('canvas')
        context.drawImage(
          image,
          (sourceWidth - side) / 2,
          (sourceHeight - side) / 2,
          side,
          side,
          0,
          0,
          AVATAR_EDGE,
          AVATAR_EDGE,
        )
        const webp = canvas.toDataURL('image/webp', 0.86)
        resolve(webp.startsWith('data:image/webp') ? webp : canvas.toDataURL('image/png'))
      } catch {
        reject(new Error('That image could not be processed. Try a JPG, PNG, WebP or GIF.'))
      } finally {
        cleanup()
      }
    }
    image.onerror = () => {
      cleanup()
      reject(new Error('That file is not an image this browser can read.'))
    }
    image.src = url
  })
}
