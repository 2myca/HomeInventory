import { readBarcodes, type ReadResult } from 'zxing-wasm/reader'
import { cameraProductCode, expandUpce } from './productBarcode'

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

/** An edge of the picture that cuts an EAN-13 can leave a half that looks like a
 * complete UPC-E or EAN-8 with a valid check digit, because ZXing accepts that
 * edge as blank margin. Trust these short forms only when most of their own
 * printed quiet zone (seven modules) is inside the picture: 9% of the symbol is
 * wider than the four-module gaps that occur inside an EAN-13. */
function hasVisibleQuietZone(row: Pick<ReadResult, 'format' | 'position'>, width: number, height: number): boolean {
  if (row.format !== 'UPCE' && row.format !== 'EAN8') return true
  const { topLeft, topRight, bottomLeft, bottomRight } = row.position
  return [[topLeft, topRight], [topRight, topLeft], [bottomLeft, bottomRight], [bottomRight, bottomLeft]].every(([end, other]) => {
    const x = end!.x + (end!.x - other!.x) * 0.09
    const y = end!.y + (end!.y - other!.y) * 0.09
    return x >= 0 && x <= width && y >= 0 && y <= height
  })
}

/** Distinct valid product codes in real RGBA camera pixels, decoded locally.
 * More than one is ambiguous. Exceptions reach camera cleanup. */
export async function readSoftwareBarcodes(pixels: ImageData): Promise<string[]> {
  if (pixels.width <= 0 || pixels.height <= 0 || pixels.data.length !== pixels.width * pixels.height * 4) {
    throw new Error('Invalid RGBA camera frame')
  }
  const rows = await readBarcodes(pixels, {
    formats: ['UPCA', 'UPCE', 'EAN8', 'EAN13', 'Code128'],
    textMode: 'Plain', returnErrors: false, tryHarder: true, maxNumberOfSymbols: 8,
  })
  const codes = rows.filter(row => hasVisibleQuietZone(row, pixels.width, pixels.height)).map(softwareProductCode)
  return [...new Set(codes.filter(code => code !== null))]
}

/** The one product code in the picture, or null when there is none or several. */
export async function decodeSoftwareBarcode(pixels: ImageData): Promise<string | null> {
  const codes = await readSoftwareBarcodes(pixels)
  return codes.length === 1 ? codes[0]! : null
}
