const MiB = 1024 * 1024
const MAX_SOURCE_BYTES = 25 * MiB
const MAX_SOURCE_PIXELS = 60_000_000
const MAX_UPLOAD_BYTES = MiB
const MAX_EDGE = 1280
const JPEG_QUALITIES = [0.85, 0.7, 0.55, 0.4]
// Packing capture keeps more detail (longest edge 2048, JPEG ~0.85) and steps
// down quality, then size, only when needed to fit the same 1 MiB upload limit.
export const PACKING_PHOTO = { edges: [2048, 1600, 1280], qualities: [0.85, 0.75, 0.65, 0.55] } as const
export const photoDecodeError = "This photo couldn't be read (HEIC from the photo library isn't supported). Continuing without a photo."

export const photoInputError = 'Choose a JPEG or PNG up to 25 MiB. HEIC is not supported; use a JPEG camera setting or export a JPEG.'
export const photoPreparationError = 'Could not prepare photo. Choose a readable JPEG or PNG, up to 60 megapixels.'

export function validPhoto(file: File) {
  return ['image/jpeg', 'image/png'].includes(file.type) && file.size > 0 && file.size <= MAX_SOURCE_BYTES
}

type DecodedPhoto = {
  source: CanvasImageSource
  width: number
  height: number
  release: () => void
}

async function decodePhoto(file: File): Promise<DecodedPhoto> {
  if (typeof createImageBitmap === 'function') {
    const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' })
    return { source: bitmap, width: bitmap.width, height: bitmap.height, release: () => bitmap.close() }
  }
  // Compatibility path for browsers without ImageBitmap. The image stays
  // local; the object URL is revoked on success, failure and after drawing.
  const url = URL.createObjectURL(file)
  try {
    const image = new Image()
    image.src = url
    await image.decode()
    return { source: image, width: image.naturalWidth, height: image.naturalHeight,
      release: () => URL.revokeObjectURL(url) }
  } catch (cause) {
    URL.revokeObjectURL(url)
    throw cause
  }
}

function encodeJpeg(canvas: HTMLCanvasElement, quality: number): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob(blob => {
      if (!blob || blob.type !== 'image/jpeg' || !blob.size) reject(new Error(photoPreparationError))
      else resolve(blob)
    }, 'image/jpeg', quality)
  })
}

async function base64(blob: Blob) {
  const bytes = new Uint8Array(await blob.arrayBuffer())
  let binary = ''
  for (let offset = 0; offset < bytes.length; offset += 8192) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 8192))
  }
  return btoa(binary)
}

// Never send an original phone photo. The server still validates and
// normalizes the bounded JPEG; client-side limits are only a UX safeguard.
export async function encodePhoto(file: File,
  options: { edges?: readonly number[]; qualities?: readonly number[] } = {}) {
  if (!validPhoto(file)) throw new Error(photoInputError)
  const photo = await decodePhoto(file)
  const canvas = document.createElement('canvas')
  try {
    const { width, height } = photo
    if (!Number.isFinite(width) || !Number.isFinite(height) || width < 1 || height < 1 ||
        width * height > MAX_SOURCE_PIXELS) throw new Error(photoPreparationError)
    for (const edge of options.edges ?? [MAX_EDGE]) {
      const scale = Math.min(1, edge / Math.max(width, height))
      canvas.width = Math.max(1, Math.round(width * scale))
      canvas.height = Math.max(1, Math.round(height * scale))
      const context = canvas.getContext('2d')
      if (!context) throw new Error(photoPreparationError)
      // JPEG has no transparency. Render onto fresh white pixels without
      // copying source EXIF, GPS, comments or other original metadata.
      context.fillStyle = 'white'
      context.fillRect(0, 0, canvas.width, canvas.height)
      context.drawImage(photo.source, 0, 0, canvas.width, canvas.height)
      for (const quality of options.qualities ?? JPEG_QUALITIES) {
        const blob = await encodeJpeg(canvas, quality)
        if (blob.size <= MAX_UPLOAD_BYTES) return await base64(blob)
      }
    }
    throw new Error(photoPreparationError)
  } finally {
    photo.release()
    canvas.width = 0
    canvas.height = 0
  }
}
