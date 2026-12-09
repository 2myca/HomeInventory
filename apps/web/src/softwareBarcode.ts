import { readBarcodes } from 'zxing-wasm/reader'
import { isCameraBarcode } from './productBarcode'

const formats = {
  UPCA: 'upc_a', UPCE: 'upc_e', EAN8: 'ean_8', EAN13: 'ean_13', Code128: 'code_128',
} as const

/** No lookup or network traffic: decode RGBA pixels and return a single
 * exact numeric identifier. Never interpret arbitrary URLs or text. */
export async function decodeSoftwareBarcode(pixels: ImageData): Promise<string | null> {
  try {
    const rows = await readBarcodes(pixels, {
      formats: ['UPCA', 'UPCE', 'EAN8', 'EAN13', 'Code128'],
      tryHarder: true, maxNumberOfSymbols: 8,
    })
    const codes = new Set<string>()
    for (const row of rows) {
      const format = formats[row.format as keyof typeof formats]
      if (format && row.isValid && isCameraBarcode(row.text, format)) codes.add(row.text)
    }
    return codes.size === 1 ? [...codes][0]! : null
  } catch { return null }
}
