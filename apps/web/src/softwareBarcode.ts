import { readBarcodes, type ReadResult } from 'zxing-wasm/reader'
import { cameraProductCode, cameraRead, distance, expandUpce, type CameraRead } from './productBarcode'

const formats = {
  UPCA: 'upc_a', EAN8: 'ean_8', EAN13: 'ean_13', Code128: 'code_128',
} as const

/** ZXing-C++ 3.x normalizes UPC-E to GTIN-13. Recover the original
 * eight printed digits only when its expansion matches the decoded GTIN. */
export function softwareProductCode(row: Pick<ReadResult, 'format' | 'isValid' | 'text' | 'extra'>): string | null {
  if (!row.isValid) return null
  if (row.format === 'UPCE') {
    if (expandUpce(row.text)) return row.text
    try {
      const extra: unknown = JSON.parse(row.extra)
      if (!extra || typeof extra !== 'object' || !('UPCE' in extra) || typeof extra.UPCE !== 'string') return null
      const expanded = expandUpce(extra.UPCE)
      return expanded && (row.text === expanded || row.text === '0' + expanded) ? extra.UPCE : null
    } catch { return null }
  }
  const format = formats[row.format as keyof typeof formats]
  return format ? cameraProductCode(row.text, format) : null
}

/** Decode real RGBA camera pixels locally. Exceptions reach camera cleanup. */
export async function readSoftwareBarcodes(pixels: ImageData): Promise<CameraRead> {
  if (pixels.width <= 0 || pixels.height <= 0 || pixels.data.length !== pixels.width * pixels.height * 4) {
    throw new Error('Invalid RGBA camera frame')
  }
  const rows = await readBarcodes(pixels, {
    formats: ['UPCA', 'UPCE', 'EAN8', 'EAN13', 'Code128'],
    textMode: 'Plain', returnErrors: false, tryHarder: true, maxNumberOfSymbols: 8,
  })
  return cameraRead(rows.map(row => {
    const { topLeft, topRight, bottomLeft, bottomRight } = row.position
    return {
      corners: [topLeft, topRight, bottomRight, bottomLeft],
      code: softwareProductCode(row), short: row.format === 'UPCE' || row.format === 'EAN8',
      width: row.format === 'Code128' ? Infinity : Math.min(distance(topLeft, topRight), distance(bottomLeft, bottomRight)),
    }
  }))
}

/** The one accepted product code in the picture, or null when there is none or several. */
export async function decodeSoftwareBarcode(pixels: ImageData): Promise<string | null> {
  const { codes } = await readSoftwareBarcodes(pixels)
  return codes.length === 1 ? codes[0]! : null
}
