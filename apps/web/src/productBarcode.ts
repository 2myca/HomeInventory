/** Numeric stored codes are strings, including legacy non-GTIN codes. */
export function isStoredBarcode(value: string): boolean {
  return value.length >= 1 && value.length <= 64 && !/[^0-9]/.test(value)
}

/** Type reads include the complete list; older creation and stock rows only have upc. */
export function hasTypeBarcode(item: { upc?: string | null; barcodes?: readonly string[] }, code: string): boolean {
  return isStoredBarcode(code) && (item.barcodes ? item.barcodes.includes(code) : item.upc === code)
}

/** Camera-decoded GTINs must have the expected format and check digit. */
export function isCameraBarcode(value: string, format: string): boolean {
  const lengths: Record<string, number> = { ean_8: 8, upc_a: 12, ean_13: 13, upc_e: 8 }
  if (format === 'code_128') return isStoredBarcode(value)
  if (value.length !== lengths[format] || !isStoredBarcode(value)) return false
  if (format === 'upc_e') return expandUpce(value) !== null
  let sum = 0
  for (let index = value.length - 2, weight = 3; index >= 0; index--, weight = 4 - weight) {
    sum += Number(value[index]) * weight
  }
  return (10 - sum % 10) % 10 === Number(value.at(-1))
}

/** Expand UPC-E to UPC-A and validate its check digit. */
export function expandUpce(value: string): string | null {
  if (value.length !== 8 || !isStoredBarcode(value)) return null
  const [system, a, b, c, d, e, last, check] = value
  if (system !== '0' && system !== '1') return null
  const expanded = last === '0' || last === '1' || last === '2'
    ? system + a + b + last + '0000' + c + d + e + check
    : last === '3' ? system + a + b + c + '00000' + d + e + check
    : last === '4' ? system + a + b + c + d + '00000' + e + check
    : system + a + b + c + d + e + '0000' + last + check
  return isCameraBarcode(expanded, 'upc_a') ? expanded : null
}

/** A zero-prefixed EAN-13 symbol is physically identical to UPC-A.
 * Prefer the printed 12-digit UPC-A form for camera results only. */
export function cameraProductCode(value: string, format: string): string | null {
  if (format === 'upc_a' && value.length === 13 && value.startsWith('0')) {
    return isCameraBarcode(value, 'ean_13') ? value.slice(1) : null
  }
  if (!isCameraBarcode(value, format)) return null
  return format === 'ean_13' && value.startsWith('0') ? value.slice(1) : value
}

/** Narrowest EAN-13 or UPC-A the camera accepts, in pixels of the picture it was
 * decoded from: 95 modules of 2.2 px, less 2 px because corner positions are whole
 * pixels. In smaller ones the decoder can misread digits and still find a valid
 * check digit (#234). */
export const MIN_FULL_CODE_WIDTH = 207

export interface Point { x: number; y: number }
export const distance = (from: Point, to: Point) => Math.hypot(from.x - to.x, from.y - to.y)

export interface ScanSymbol { code: string; corners: Point[] }

/** What one camera picture shows. Decoder coordinates are in the supplied
 * picture; the scanner maps them to full-frame coordinates before display. */
export interface CameraRead {
  /** Distinct codes that may be accepted. More than one is ambiguous. */
  codes: string[]
  /** The only full-length code in the picture, refused because it is too small. */
  tooSmall: string | null
  /** A valid UPC-E or EAN-8 was seen. It is never one of the codes. */
  shortSeen: boolean
  symbols?: ScanSymbol[]
}
interface CameraRow {
  code: string | null
  short: boolean
  /** Infinity for Code 128, which has no fixed number of modules. */
  width: number
  corners?: Point[]
}

/** The camera never accepts UPC-E or EAN-8 (#234). Part of a tilted or cut EAN-13
 * can read as either one with a valid check digit, and no decoder setting that
 * was tried prevents it. Typed and keyboard-scanner entry still accept them. */
export function cameraRead(rows: CameraRow[]): CameraRead {
  const valid = rows.filter(row => row.code !== null), full = valid.filter(row => !row.short)
  const codes = [...new Set(full.map(row => row.code!))]
  const tooSmall = codes.length === 1 && full.every(row => row.width < MIN_FULL_CODE_WIDTH) ? codes[0]! : null
  const symbols = valid.flatMap(row => row.corners?.length === 4 ? [{ code: row.code!, corners: row.corners }] : [])
  return { codes: tooSmall === null ? codes : [], tooSmall, shortSeen: full.length < valid.length, ...(symbols.length ? { symbols } : {}) }
}

interface DetectedBarcode { rawValue: string; format: string; cornerPoints?: Point[] }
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

/** Native fallback for one picture. A failed frame is an empty one. */
export async function decodeProductBarcode(detector: NativeBarcodeDetector, canvas: HTMLCanvasElement): Promise<CameraRead> {
  try {
    const rows = await detector.detect(canvas)
    return cameraRead(rows.map(({ rawValue, format, cornerPoints }) => {
      const [first, second, third] = cornerPoints ?? []
      return {
        code: cameraProductCode(rawValue, format), short: format === 'upc_e' || format === 'ean_8',
        // The first corner is the picture's top left, so a sideways symbol starts with its short side.
        // Without geometry, a full GTIN cannot satisfy the existing minimum-size rule.
        width: format === 'code_128' ? Infinity : first && second && third ? Math.max(distance(first, second), distance(second, third)) : 0,
        corners: cornerPoints,
      }
    }))
  } catch { return cameraRead([]) }
}

