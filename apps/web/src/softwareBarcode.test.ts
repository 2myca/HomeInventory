// @vitest-environment node
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { beforeAll, describe, expect, it } from 'vitest'
import { prepareZXingModule, readBarcodes } from 'zxing-wasm/reader'
import { prepareZXingModule as prepareWriter, writeBarcode } from 'zxing-wasm/writer'
import { decodeSoftwareBarcode, softwareProductCode } from './softwareBarcode'

const require = createRequire(import.meta.url)
function binary(path: string) {
  return Uint8Array.from(readFileSync(require.resolve(path))).buffer
}
beforeAll(async () => {
  await Promise.all([
    prepareZXingModule({ overrides: { wasmBinary: binary('zxing-wasm/reader/zxing_reader.wasm') }, fireImmediately: true }),
    prepareWriter({ overrides: { wasmBinary: binary('zxing-wasm/writer/zxing_writer.wasm') }, fireImmediately: true }),
  ])
})
// The writer returns one-channel unscaled modules, not browser RGBA.
// Rasterize the real symbol with white quiet zones and adequate bar height.
function renderSymbol(symbol: { data: Uint8ClampedArray; width: number; height: number }, linear: boolean): ImageData {
  expect(symbol.width).toBeGreaterThan(0)
  expect(symbol.height).toBeGreaterThan(0)
  expect(symbol.data.length).toBe(symbol.width * symbol.height)
  const scale = 4
  const quiet = 12
  const contentHeight = linear ? Math.max(80, symbol.height * scale) : symbol.height * scale
  const width = (symbol.width + 2 * quiet) * scale
  const height = contentHeight + 2 * quiet * scale
  const data = new Uint8ClampedArray(width * height * 4).fill(255)
  for (let y = 0; y < contentHeight; y++) {
    for (let x = 0; x < symbol.width * scale; x++) {
      const sourceY = Math.min(symbol.height - 1, Math.floor(y * symbol.height / contentHeight))
      const gray = symbol.data[sourceY * symbol.width + Math.floor(x / scale)]!
      const offset = ((y + quiet * scale) * width + x + quiet * scale) * 4
      data[offset] = data[offset + 1] = data[offset + 2] = gray
    }
  }
  return { data, width, height, colorSpace: 'srgb' }
}
describe('real software barcode decoding without native BarcodeDetector', () => {
  it.each([
    ['UPCA', '036000291452'],
    ['UPCE', '04252614'],
    ['EAN8', '96385074'],
    ['EAN13', '5901234123457'],
    ['Code128', '000123'],
  ] as const)('reads %s from encoded pixels preserving the identifier', async (format, code) => {
    const encoded = await writeBarcode(code, { format, scale: 4, addQuietZones: true })
    expect(encoded.error).toBe('')
    expect(encoded.image).not.toBeNull()
    const raw = await readBarcodes(encoded.image!, { formats: [format], textMode: 'Plain' })
    expect(raw.some(row => row.isValid)).toBe(true)
    const pixels = renderSymbol(encoded.symbol, true)
    expect(await decodeSoftwareBarcode(pixels)).toBe(code)
  })
  it('ignores nonnumeric Code 128 and non-product QR', async () => {
    for (const format of ['Code128', 'QRCode'] as const) {
      const encoded = await writeBarcode('https://example.invalid', { format, scale: 4, addQuietZones: true })
      expect(encoded.error).toBe('')
      const pixels = renderSymbol(encoded.symbol, format === 'Code128')
      const raw = await readBarcodes(pixels, { formats: [format], textMode: 'Plain' })
      expect(raw.some(row => row.isValid && row.text === 'https://example.invalid')).toBe(true)
      expect(await decodeSoftwareBarcode(pixels)).toBeNull()
    }
  })
  it('reports malformed frames rather than silently returning no result', async () => {
    await expect(decodeSoftwareBarcode({ width: 2, height: 2, data: new Uint8ClampedArray(4), colorSpace: 'srgb' })).rejects.toThrow('Invalid RGBA')
  })
  it('recovers original UPC-E only from matching normalized GTIN and valid metadata', () => {
    const row = { format: 'UPCE', isValid: true, text: '0042100005264', extra: '{"UPCE":"04252614"}' } as const
    expect(softwareProductCode(row)).toBe('04252614')
    expect(softwareProductCode({ ...row, extra: '{}' })).toBeNull()
    expect(softwareProductCode({ ...row, extra: '{"UPCE":"04252615"}' })).toBeNull()
    expect(softwareProductCode({ ...row, text: '0036000291452' })).toBeNull()
    expect(softwareProductCode({ ...row, isValid: false })).toBeNull()
  })
})
