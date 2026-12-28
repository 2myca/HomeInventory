import { describe, expect, it, vi } from 'vitest'
import { cameraProductCode, cameraRead, decodeProductBarcode, expandUpce, isCameraBarcode, isStoredBarcode, MIN_FULL_CODE_WIDTH, nativeProductDetector } from './productBarcode'

/** Clockwise from the top left, as BarcodeDetector reports them. */
const corners = (width: number, height = 60) => [{ x: 0, y: 0 }, { x: width, y: 0 }, { x: width, y: height }, { x: 0, y: height }]

describe('stored product codes and native camera decoding', () => {
  it('preserves leading zeros and validates decoded format and checksum', () => {
    expect(isStoredBarcode('000123')).toBe(true)
    expect(isStoredBarcode('１２３')).toBe(false)
    expect(isStoredBarcode('000123\n')).toBe(false)
    expect(isStoredBarcode('https://example.invalid')).toBe(false)
    expect(isCameraBarcode('036000291452', 'upc_a')).toBe(true)
    expect(isCameraBarcode('0036000291452', 'ean_13')).toBe(true)
    expect(isCameraBarcode('96385074', 'ean_8')).toBe(true)
    expect(isCameraBarcode('036000291453', 'upc_a')).toBe(false)
    expect(isCameraBarcode('036000291452', 'qr_code')).toBe(false)
    expect(isCameraBarcode('04252614', 'upc_e')).toBe(true)
    expect(isCameraBarcode('04252615', 'upc_e')).toBe(false)
    expect(expandUpce('04252614')).toBe('042100005264')
    expect(cameraProductCode('0036000291452', 'ean_13')).toBe('036000291452')
    expect(cameraProductCode('0036000291452', 'upc_a')).toBe('036000291452')
    expect(cameraProductCode('0036000291453', 'ean_13')).toBeNull()
    expect(cameraProductCode('000123', 'code_128')).toBe('000123')
    expect(isCameraBarcode('24252614', 'upc_e')).toBe(false)
    expect(isCameraBarcode('000123', 'code_128')).toBe(true)
    expect(isCameraBarcode('https://example.invalid', 'code_128')).toBe(false)
  })
  it('requests only supported product formats and ignores ambiguous frames', async () => {
    const detect = vi.fn().mockResolvedValue([{ format: 'upc_a', rawValue: '036000291452', cornerPoints: corners(240) }])
    class Detector {
      static async getSupportedFormats() { return ['qr_code', 'upc_a'] }
      constructor(options: { formats: string[] }) { expect(options.formats).toEqual(['upc_a']) }
      detect = detect
    }
    const detector = await nativeProductDetector(Detector)
    const canvas = document.createElement('canvas')
    expect(await decodeProductBarcode(detector!, canvas)).toEqual({ codes: ['036000291452'], tooSmall: null, shortSeen: false, symbols: [{ code: '036000291452', corners: corners(240) }] })
    detect.mockResolvedValue([{ format: 'upc_a', rawValue: '036000291452', cornerPoints: corners(240) }, { format: 'ean_13', rawValue: '5901234123457', cornerPoints: corners(240) }])
    expect(await decodeProductBarcode(detector!, canvas)).toMatchObject({ codes: ['036000291452', '5901234123457'], tooSmall: null, shortSeen: false })
    detect.mockRejectedValue(new Error('frame unavailable'))
    expect(await decodeProductBarcode(detector!, canvas)).toMatchObject({ codes: [], tooSmall: null, shortSeen: false })
    class Unsupported extends Detector { static async getSupportedFormats() { return ['qr_code'] } }
    expect(await nativeProductDetector(Unsupported)).toBeNull()
  })
  it('sees but never accepts UPC-E and EAN-8 from the native detector', async () => {
    const detect = vi.fn(), canvas = document.createElement('canvas')
    for (const short of [{ format: 'upc_e', rawValue: '04252614', cornerPoints: corners(240) }, { format: 'ean_8', rawValue: '96385074', cornerPoints: corners(240) }]) {
      detect.mockResolvedValue([short])
      expect(await decodeProductBarcode({ detect }, canvas)).toMatchObject({ codes: [], tooSmall: null, shortSeen: true })
      detect.mockResolvedValue([short, { format: 'upc_a', rawValue: '036000291452', cornerPoints: corners(240) }])
      expect(await decodeProductBarcode({ detect }, canvas)).toMatchObject({ codes: ['036000291452'], tooSmall: null, shortSeen: true })
    }
    detect.mockResolvedValue([{ format: 'ean_8', rawValue: '96385075', cornerPoints: corners(240) }]) // Wrong check digit.
    expect(await decodeProductBarcode({ detect }, canvas)).toMatchObject({ codes: [], tooSmall: null, shortSeen: false })
  })
  it('refuses full codes under about 2.2 px per module, but keeps them ambiguous', async () => {
    expect(MIN_FULL_CODE_WIDTH).toBe(Math.round(95 * 2.2) - 2)
    const row = (code: string, width: number) => ({ code, short: false, width })
    expect(cameraRead([row('036000291452', 207)])).toMatchObject({ codes: ['036000291452'], tooSmall: null, shortSeen: false })
    expect(cameraRead([row('036000291452', 206.9)])).toMatchObject({ codes: [], tooSmall: '036000291452', shortSeen: false })
    // The same symbol read twice counts at its best size; a second product still makes it ambiguous.
    expect(cameraRead([row('036000291452', 150), row('036000291452', 210)]).codes).toEqual(['036000291452'])
    expect(cameraRead([row('036000291452', 210), row('5901234123457', 120)])).toMatchObject({ codes: ['036000291452', '5901234123457'], tooSmall: null, shortSeen: false })
  })
  it('applies the minimum to native corner positions, upright or sideways, but not to Code 128', async () => {
    const canvas = document.createElement('canvas')
    const read = (format: string, rawValue: string, cornerPoints: { x: number; y: number }[]) =>
      decodeProductBarcode({ detect: vi.fn().mockResolvedValue([{ format, rawValue, cornerPoints }]) }, canvas)
    expect((await read('ean_13', '5901234123457', corners(150))).tooSmall).toBe('5901234123457')
    expect((await read('ean_13', '5901234123457', corners(60, 240))).codes).toEqual(['5901234123457'])
    expect((await read('code_128', '000123', corners(90))).codes).toEqual(['000123'])
  })
})
