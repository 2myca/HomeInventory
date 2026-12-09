// @vitest-environment node
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { beforeAll, describe, expect, it } from 'vitest'
import { prepareZXingModule } from 'zxing-wasm/reader'
import { prepareZXingModule as prepareWriter, writeBarcode } from 'zxing-wasm/writer'
import { decodeSoftwareBarcode } from './softwareBarcode'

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
describe('real software barcode decoding without native BarcodeDetector', () => {
  it.each([
    ['UPCA', '036000291452'],
    ['UPCE', '04252614'],
    ['EAN8', '96385074'],
    ['EAN13', '5901234123457'],
    ['Code128', '000123'],
  ] as const)('reads %s from encoded pixels preserving the identifier', async (format, code) => {
    const encoded = await writeBarcode(code, { format, scale: 4, addQuietZones: true })
    const symbol = encoded.symbol
    expect(symbol.width).toBeGreaterThan(0)
    expect(symbol.height).toBeGreaterThan(0)
    // Real RGBA pixels, not a mocked decoder. Writer is used only in tests.
    expect(await decodeSoftwareBarcode(symbol as ImageData)).toBe(code)
  })
  it('ignores nonnumeric Code 128 and non-product QR', async () => {
    for (const format of ['Code128', 'QRCode'] as const) {
      const encoded = await writeBarcode('https://example.invalid', { format, scale: 4, addQuietZones: true })
      expect(await decodeSoftwareBarcode(encoded.symbol as ImageData)).toBeNull()
    }
  })
})
