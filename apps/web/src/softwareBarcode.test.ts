// @vitest-environment node
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { beforeAll, describe, expect, it } from 'vitest'
import { prepareZXingModule, readBarcodes } from 'zxing-wasm/reader'
import { prepareZXingModule as prepareWriter, writeBarcode } from 'zxing-wasm/writer'
import { centreCrop } from './scanPasses'
import { decodeSoftwareBarcode, readSoftwareBarcodes, softwareProductCode } from './softwareBarcode'
import { eanModules } from './test/eanSymbol.mjs'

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

// Symbols below are drawn from the published encoding tables, not by zxing.
function picture(width: number, height: number, luminance: (x: number, y: number) => number): ImageData {
  const data = new Uint8ClampedArray(width * height * 4).fill(255)
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    const offset = (y * width + x) * 4
    data[offset] = data[offset + 1] = data[offset + 2] = luminance(x, y)
  }
  return { data, width, height, colorSpace: 'srgb' }
}
/** Part of a printed symbol: 3 px modules with 12 blank modules on both sides. */
function printed(code: string, from = 0, to = (95 + 24) * 3): ImageData {
  const modules = eanModules(code)
  return picture(to - from, 100, x => modules[Math.floor((x + from) / 3) - 12] === '1' ? 0 : 255)
}
describe('synthetic retail symbols from the encoding tables', () => {
  it('draws the published module pattern', () => {
    expect(eanModules('5901234123457')).toBe('101' + '0001011' + '0100111' + '0110011' + '0010011' + '0111101' + '0011101'
      + '01010' + '1100110' + '1101100' + '1000010' + '1011100' + '1001110' + '1000100' + '101')
    expect(eanModules('036000291452')).toBe(eanModules('0036000291452'))
    expect(() => eanModules('036000291453')).toThrow('Wrong check digit')
  })
  it.each([['UPC-A', '036000291452'], ['EAN-13', '5901234123457']])('decodes %s', async (_name, code) => {
    expect(await decodeSoftwareBarcode(printed(code))).toBe(code)
  })
  it('reports two different codes in one picture as ambiguous', async () => {
    const [top, bottom] = [eanModules('036000291452'), eanModules('5901234123457')]
    const both = picture(357, 260, (x, y) => (y < 100 ? top : y >= 160 ? bottom : '')[Math.floor(x / 3) - 12] === '1' ? 0 : 255)
    expect((await readSoftwareBarcodes(both)).sort()).toEqual(['036000291452', '5901234123457'])
    expect(await decodeSoftwareBarcode(both)).toBeNull()
  })
  it('reads a small barcode in the centre crop that downsampling to 960 px loses', async () => {
    // 1.8 px modules in a 1280 × 720 frame: about 13% of the frame width.
    const modules = eanModules('036000291452'), left = (1280 - 95 * 1.8) / 2
    const row = Array.from({ length: 1280 }, (_, x) => {
      let light = 0
      for (let step = 0; step < 32; step++) light += modules[Math.floor((x - 0.5 + step / 16 - left) / 1.8)] === '1' ? 40 : 210
      return light / 32 // A two-pixel box: the lens and sensor blur a real camera adds.
    })
    const camera = (x: number, y: number) => y >= 320 && y < 400 ? row[x]! : 210
    const downsampled = picture(960, 540, (x, y) => {
      const source = (x + 0.5) * 4 / 3 - 0.5, whole = Math.max(0, Math.floor(source)), part = source - whole
      const sourceY = Math.round((y + 0.5) * 4 / 3 - 0.5)
      return camera(whole, sourceY) * (1 - part) + camera(Math.min(1279, whole + 1), sourceY) * part
    })
    expect(await decodeSoftwareBarcode(downsampled)).toBeNull()
    const crop = centreCrop(1280, 720)
    expect(await decodeSoftwareBarcode(picture(crop.width, crop.height, (x, y) => camera(x + crop.x, y + crop.y)))).toBe('036000291452')
  })
  it('never reads part of a cut barcode as a different product', async () => {
    // Without the quiet-zone rule these become UPC-E 14352287 and EAN-8 63852226.
    for (const code of ['7435228250860', '0136385222666']) {
      const own = code.replace(/^0/, ''), width = (95 + 24) * 3, wrong: string[] = []
      for (let cut = 1; cut < width - 45 * 3; cut++) {
        for (const part of [printed(code, 0, width - cut), printed(code, cut)]) {
          wrong.push(...(await readSoftwareBarcodes(part)).filter(read => read !== own))
        }
      }
      expect(wrong).toEqual([])
    }
  })
})
