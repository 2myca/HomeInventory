import { describe, expect, it, vi } from 'vitest'
import { cameraProductCode, decodeProductBarcode, expandUpce, isCameraBarcode, isStoredBarcode, nativeProductDetector } from './productBarcode'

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
    const detect = vi.fn().mockResolvedValue([{ format: 'upc_a', rawValue: '036000291452' }])
    class Detector {
      static async getSupportedFormats() { return ['qr_code', 'upc_a'] }
      constructor(options: { formats: string[] }) { expect(options.formats).toEqual(['upc_a']) }
      detect = detect
    }
    const detector = await nativeProductDetector(Detector)
    const canvas = document.createElement('canvas')
    expect(await decodeProductBarcode(detector!, canvas)).toEqual({ codes: ['036000291452'], shortSeen: false })
    detect.mockResolvedValue([{ format: 'upc_a', rawValue: '036000291452' }, { format: 'ean_13', rawValue: '5901234123457' }])
    expect(await decodeProductBarcode(detector!, canvas)).toEqual({ codes: ['036000291452', '5901234123457'], shortSeen: false })
    detect.mockRejectedValue(new Error('frame unavailable'))
    expect(await decodeProductBarcode(detector!, canvas)).toEqual({ codes: [], shortSeen: false })
    class Unsupported extends Detector { static async getSupportedFormats() { return ['qr_code'] } }
    expect(await nativeProductDetector(Unsupported)).toBeNull()
  })
  it('sees but never accepts UPC-E and EAN-8 from the native detector', async () => {
    const detect = vi.fn(), canvas = document.createElement('canvas')
    for (const short of [{ format: 'upc_e', rawValue: '04252614' }, { format: 'ean_8', rawValue: '96385074' }]) {
      detect.mockResolvedValue([short])
      expect(await decodeProductBarcode({ detect }, canvas)).toEqual({ codes: [], shortSeen: true })
      detect.mockResolvedValue([short, { format: 'upc_a', rawValue: '036000291452' }])
      expect(await decodeProductBarcode({ detect }, canvas)).toEqual({ codes: ['036000291452'], shortSeen: true })
    }
    detect.mockResolvedValue([{ format: 'ean_8', rawValue: '96385075' }]) // Wrong check digit.
    expect(await decodeProductBarcode({ detect }, canvas)).toEqual({ codes: [], shortSeen: false })
  })
})
