export const labelMedia = {
  '50x30': [50, 30], '40x30': [40, 30], '40x40': [40, 40], '50x50': [50, 50],
  '40x60': [40, 60], '40x70': [40, 70], '50x70': [50, 70], '50x80': [50, 80],
} as const

export type LabelMedia = keyof typeof labelMedia
export type LabelOrientation = 'portrait' | 'landscape'

/** Dimensions in millimetres, including the QR's existing quiet zone. */
export function labelLayout(media: LabelMedia, orientation: LabelOrientation, modules: number) {
  const [a, b] = labelMedia[media]
  const short = Math.min(a, b)
  const long = Math.max(a, b)
  const width = orientation === 'portrait' ? short : long
  const height = orientation === 'portrait' ? long : short
  const padding = 1
  const gap = 1
  const horizontal = orientation === 'landscape'
  const qr = Math.max(20, Math.ceil(modules * 0.4), Math.floor(short * 0.65))
  const textWidth = width - 2 * padding - (horizontal ? qr + gap : 0)
  const textHeight = height - 2 * padding - (horizontal ? 0 : qr + gap)
  if (!Number.isInteger(modules) || modules <= 0 || qr > short - 2 * padding || textWidth < 5 || textHeight < 5) {
    throw new Error('QR and text cannot fit this label size')
  }
  return { width, height, qr, padding, gap, horizontal, textWidth, textHeight }
}
