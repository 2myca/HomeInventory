/** Numeric stored codes are strings, including legacy non-GTIN codes. */
export function isStoredBarcode(value: string): boolean {
  return value.length >= 1 && value.length <= 64 && !/[^0-9]/.test(value)
}

/** Camera-decoded GTINs must have the expected format and check digit. */
export function isCameraBarcode(value: string, format: string): boolean {
  const lengths: Record<string, number> = { ean_8: 8, upc_a: 12, ean_13: 13, upc_e: 8 }
  if (format === 'code_128') return isStoredBarcode(value)
  if (value.length !== lengths[format] || !isStoredBarcode(value)) return false
  if (format === 'upc_e') {
    const [system, a, b, c, d, e, last, check] = value
    if (system !== '0' && system !== '1') return false
    const expanded = last === '0' || last === '1' || last === '2'
      ? system + a + b + last + '0000' + c + d + e + check
      : last === '3' ? system + a + b + c + '00000' + d + e + check
      : last === '4' ? system + a + b + c + d + '00000' + e + check
      : system + a + b + c + d + e + '0000' + last + check
    return isCameraBarcode(expanded, 'upc_a')
  }
  let sum = 0
  for (let index = value.length - 2, weight = 3; index >= 0; index--, weight = 4 - weight) {
    sum += Number(value[index]) * weight
  }
  return (10 - sum % 10) % 10 === Number(value.at(-1))
}

interface DetectedBarcode { rawValue: string; format: string }
interface NativeBarcodeDetector {
  detect(source: HTMLCanvasElement): Promise<DetectedBarcode[]>
}
interface NativeBarcodeDetectorConstructor {
  new(options: { formats: string[] }): NativeBarcodeDetector
  getSupportedFormats(): Promise<string[]>
}

/** Progressive enhancement only. QR remains available through jsQR everywhere
 * the existing camera works; unsupported native barcode APIs use manual entry. */
export async function nativeProductDetector(
  Detector = (globalThis as typeof globalThis & { BarcodeDetector?: NativeBarcodeDetectorConstructor }).BarcodeDetector,
): Promise<NativeBarcodeDetector | null> {
  if (!Detector) return null
  try {
    const supported = await Detector.getSupportedFormats()
    const formats = ['ean_8', 'ean_13', 'upc_a', 'upc_e', 'code_128'].filter(format => supported.includes(format))
    return formats.length ? new Detector({ formats }) : null
  } catch { return null }
}

/** Multiple different valid codes in a frame are ambiguous; scan one at a time. */
export async function decodeProductBarcode(detector: NativeBarcodeDetector, canvas: HTMLCanvasElement) {
  try {
    const rows = await detector.detect(canvas)
    const codes = new Set(rows.filter(row => isCameraBarcode(row.rawValue, row.format)).map(row => row.rawValue))
    return codes.size === 1 ? [...codes][0]! : null
  } catch { return null }
}
