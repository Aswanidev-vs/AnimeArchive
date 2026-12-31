import {
  ALL_FORMATS,
  BlobSource,
  BufferTarget,
  CanvasSink,
  Conversion,
  Input,
  Mp4OutputFormat,
  Output,
  WebMOutputFormat,
  getFirstEncodableAudioCodec,
  getFirstEncodableVideoCodec,
} from 'mediabunny'
import type { AudioCodec, Input as MediabunnyInput, VideoCodec } from 'mediabunny'

export interface TranscodedMedia {
  file: File
  poster?: Blob
  durationSeconds: number
  width: number
  height: number
}

export const MAX_VIDEO_SECONDS = 180
export const MAX_AUDIO_SECONDS = 3600

const LOSSLESS_AUDIO_TYPES = new Set([
  'audio/flac',
  'audio/x-flac',
  'audio/wav',
  'audio/wave',
  'audio/x-wav',
])

const stemOf = (name: string) => name.replace(/\.[^.]+$/, '') || 'media'

async function mediaDuration(input: MediabunnyInput): Promise<number> {
  try {
    return await input.computeDuration()
  } catch {
    return Number.NaN
  }
}

function canvasToBlob(canvas: HTMLCanvasElement | OffscreenCanvas): Promise<Blob | undefined> {
  if (typeof OffscreenCanvas !== 'undefined' && canvas instanceof OffscreenCanvas) {
    return canvas.convertToBlob({ type: 'image/jpeg', quality: 0.85 }).catch(() => undefined)
  }
  return new Promise((resolve) => {
    try {
      ;(canvas as HTMLCanvasElement).toBlob(
        (blob: Blob | null) => resolve(blob ?? undefined),
        'image/jpeg',
        0.85,
      )
    } catch {
      resolve(undefined)
    }
  })
}

async function extractPoster(input: MediabunnyInput): Promise<Blob | undefined> {
  try {
    const track = await input.getPrimaryVideoTrack()
    if (!track || !(await track.canDecode())) return undefined
    const duration = await track.computeDuration().catch(() => 0)
    const sink = new CanvasSink(track, { width: 640 })
    const at = duration > 2 ? Math.min(2, duration / 2) : 0
    const result = await sink.getCanvas(at)
    return result ? canvasToBlob(result.canvas) : undefined
  } catch {
    return undefined
  }
}

async function runConversion(
  input: MediabunnyInput,
  source: File,
  videoCodec: VideoCodec | null,
  audioCodec: AudioCodec | null,
  extension: string,
  mimeType: string,
  onProgress?: (progress: number) => void,
): Promise<File> {
  const format = extension === '.mp4' || extension === '.m4a' ? new Mp4OutputFormat() : new WebMOutputFormat()
  const target = new BufferTarget()
  const output = new Output({ format, target })
  const conversion = await Conversion.init({
    input,
    output,
    video: videoCodec ? { codec: videoCodec } : { discard: true },
    audio: audioCodec ? { codec: audioCodec } : { discard: true },
  })
  conversion.onProgress = (progress) => onProgress?.(progress)
  await conversion.execute()
  if (!target.buffer) throw new Error('Encoding produced no output.')
  const blob = new Blob([target.buffer], { type: mimeType })
  return new File([blob], `${stemOf(source.name)}${extension}`, { type: mimeType })
}

async function transcodeVideo(
  source: File,
  onProgress?: (progress: number) => void,
): Promise<TranscodedMedia> {
  const input = new Input({ formats: ALL_FORMATS, source: new BlobSource(source) })
  const track = await input.getPrimaryVideoTrack()
  if (!track) throw new Error('No video track found in that file.')
  const durationSeconds = await mediaDuration(input)
  if (Number.isNaN(durationSeconds)) throw new Error('Could not read that video file.')
  if (durationSeconds > MAX_VIDEO_SECONDS) {
    throw new Error(`Videos are limited to ${MAX_VIDEO_SECONDS} seconds per upload.`)
  }
  const width = track.displayWidth || track.codedWidth
  const height = track.displayHeight || track.codedHeight
  const poster = await extractPoster(input)
  const hasAudio = !!(await input.getPrimaryAudioTrack())

  const webmVideo = await getFirstEncodableVideoCodec(['av1', 'vp9'], { width, height })
  if (webmVideo) {
    const audioCodec = hasAudio ? await getFirstEncodableAudioCodec(['opus']) : null
    // Never silently drop the soundtrack: if this rung cannot encode the
    // audio, fall through to the MP4/AAC rung instead of discarding it.
    if (!hasAudio || audioCodec) {
      const file = await runConversion(input, source, webmVideo, audioCodec, '.webm', 'video/webm', onProgress)
      return { file, poster, durationSeconds, width, height }
    }
  }
  const mp4Video = await getFirstEncodableVideoCodec(['avc'], { width, height })
  if (mp4Video) {
    const audioCodec = hasAudio ? await getFirstEncodableAudioCodec(['aac']) : null
    if (!hasAudio || audioCodec) {
      const file = await runConversion(input, source, mp4Video, audioCodec, '.mp4', 'video/mp4', onProgress)
      return { file, poster, durationSeconds, width, height }
    }
  }
  throw new Error(
    hasAudio
      ? 'This browser cannot encode this video with its soundtrack. Try a recent Chrome or Edge on desktop.'
      : 'This browser cannot encode video. Try a recent Chrome or Edge on desktop.',
  )
}

async function transcodeAudio(
  source: File,
  onProgress?: (progress: number) => void,
): Promise<TranscodedMedia> {
  const input = new Input({ formats: ALL_FORMATS, source: new BlobSource(source) })
  const durationSeconds = await mediaDuration(input)
  if (Number.isNaN(durationSeconds)) throw new Error('Could not read that audio file.')
  if (durationSeconds > MAX_AUDIO_SECONDS) {
    throw new Error(`Audio is limited to ${MAX_AUDIO_SECONDS / 60} minutes per upload.`)
  }
  // Lossless sources are archived as-is: transcoding them to FLAC would only
  // enlarge the file, and lossy sources gain nothing from a FLAC encode.
  if (LOSSLESS_AUDIO_TYPES.has(source.type)) {
    return { file: source, durationSeconds, width: 0, height: 0 }
  }
  const opus = await getFirstEncodableAudioCodec(['opus'])
  if (opus) {
    const file = await runConversion(input, source, null, opus, '.webm', 'audio/webm', onProgress)
    return { file, durationSeconds, width: 0, height: 0 }
  }
  const aac = await getFirstEncodableAudioCodec(['aac'])
  if (aac) {
    const file = await runConversion(input, source, null, aac, '.m4a', 'audio/mp4', onProgress)
    return { file, durationSeconds, width: 0, height: 0 }
  }
  throw new Error('This browser cannot encode audio. Try a recent Chrome or Edge on desktop.')
}

/**
 * Transcode an uploaded video/audio file in the browser (Mediabunny).
 * Video ladder: AV1 → VP9 (WebM), then H.264 (MP4). Audio: Opus (WebM),
 * then AAC (MP4); lossless sources pass through untouched. Also extracts a
 * poster frame for video. Throws friendly errors for unsupported files,
 * overlong clips, and browsers without a usable encoder.
 */
export async function transcodeMedia(
  source: File,
  onProgress?: (progress: number) => void,
): Promise<TranscodedMedia> {
  if (source.type.startsWith('video/')) return transcodeVideo(source, onProgress)
  if (source.type.startsWith('audio/')) return transcodeAudio(source, onProgress)
  throw new Error('Unsupported media type. Upload an image, video or audio file.')
}
