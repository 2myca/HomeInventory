// @vitest-environment node
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { beforeAll, describe, expect, it } from 'vitest'
import { prepareZXingModule, readBarcodes } from 'zxing-wasm/reader'
import { prepareZXingModule as prepareWriter, writeBarcode } from 'zxing-wasm/writer'
import { centreCrop, createConfirmation } from './scanPasses'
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
    ['UPCA', '036000291452', true],
    ['UPCE', '04252614', false],
    ['EAN8', '96385074', false],
    ['EAN13', '5901234123457', true],
    ['Code128', '000123', true],
  ] as const)('reads %s from encoded pixels preserving the identifier', async (format, code, accepted) => {
    const encoded = await writeBarcode(code, { format, scale: 4, addQuietZones: true })
    expect(encoded.error).toBe('')
    expect(encoded.image).not.toBeNull()
    const raw = await readBarcodes(encoded.image!, { formats: [format], textMode: 'Plain' })
    expect(raw.some(row => row.isValid)).toBe(true)
    const pixels = renderSymbol(encoded.symbol, true)
    // UPC-E and EAN-8 are recognized for the hint but never accepted (#234).
    const camera = await readSoftwareBarcodes(pixels)
    expect(camera).toMatchObject({ codes: accepted ? [code] : [], tooSmall: null, shortSeen: !accepted })
    expect(camera.symbols?.find(symbol => symbol.code === code)?.corners).toHaveLength(4)
    expect(await decodeSoftwareBarcode(pixels)).toBe(accepted ? code : null)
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
    expect((await readSoftwareBarcodes(both)).codes.sort()).toEqual(['036000291452', '5901234123457'])
    expect(await decodeSoftwareBarcode(both)).toBeNull()
  })
  it('accepts a small barcode in the centre crop that is too small once downsampled to 960 px', async () => {
    // 2.4 px modules in a 1280 × 720 frame: about 18% of the frame width.
    const modules = eanModules('036000291452'), left = (1280 - 95 * 2.4) / 2
    const row = Array.from({ length: 1280 }, (_, x) => {
      let light = 0
      for (let step = 0; step < 32; step++) light += modules[Math.floor((x - 0.5 + step / 16 - left) / 2.4)] === '1' ? 40 : 210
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
  it('does not read these straight, sharply cut barcodes as a different product', async () => {
    // The decoder itself reads these as UPC-E 14352287 and EAN-8 63852226.
    for (const code of ['7435228250860', '0136385222666']) {
      const own = code.replace(/^0/, ''), width = (95 + 24) * 3, wrong: string[] = []
      for (let cut = 1; cut < width - 45 * 3; cut++) {
        for (const part of [printed(code, 0, width - cut), printed(code, cut)]) {
          wrong.push(...(await readSoftwareBarcodes(part)).codes.filter(read => read !== own))
        }
      }
      expect(wrong).toEqual([])
    }
  })
})

interface View { module?: number; degrees?: number; skew?: number; blur?: number }
/** A printed EAN-13 as a tilted, turned, slightly soft camera sees it, cut by the
 * picture's left or right edge `cut` modules from the symbol's start. `skew` makes
 * one end taller than the other by (1 + skew) / (1 - skew). `blur` is the width in
 * pixels of the box each pixel averages: 1 is sharp, 2 adds a 1 px box blur. */
function photographed(code: string, edge: 'left' | 'right', cut: number, { module = 3, degrees = 0, skew = 0, blur = 1 }: View): ImageData {
  const bars = eanModules(code), half = 95 / 2, tall = 20, ink = [0]
  for (const bar of bars) ink.push(ink.at(-1)! + Number(bar))
  const inkBefore = (u: number) => {
    const at = Math.min(95, Math.max(0, u)), whole = Math.min(94, Math.floor(at))
    return ink[whole]! + (at - whole) * Number(bars[whole])
  }
  const cos = Math.cos(degrees * Math.PI / 180), sin = Math.sin(degrees * Math.PI / 180)
  const toPicture = (u: number, v: number) => {
    const x = module * u / (1 + skew * u / half), y = module * v / (1 + skew * u / half)
    return [cos * x - sin * y, sin * x + cos * y] as const
  }
  const toSymbol = (x: number, y: number) => {
    const across = (cos * x + sin * y) / module, scale = 1 / (1 - skew * across / half)
    return [across * scale, (cos * y - sin * x) / module * scale] as const
  }
  const corners = [toPicture(-half, -tall), toPicture(-half, tall), toPicture(half, -tall), toPicture(half, tall)]
  const xs = corners.map(([x]) => x), ys = corners.map(([, y]) => y), line = Math.round(toPicture(cut - half, 0)[0])
  const left = edge === 'left' ? line : Math.floor(Math.min(...xs) - 12 * module)
  const right = edge === 'right' ? line : Math.ceil(Math.max(...xs) + 12 * module)
  const top = Math.floor(Math.min(...ys) - 6), bottom = Math.ceil(Math.max(...ys) + 6)
  return picture(right - left, bottom - top, (column, row) => {
    const x = left + column + 0.5, y = top + row + 0.5, [u, v] = toSymbol(x, y)
    const size = blur * (Math.abs(toSymbol(x + 0.5, y)[0] - toSymbol(x - 0.5, y)[0]) + Math.abs(toSymbol(x, y + 0.5)[0] - toSymbol(x, y - 0.5)[0]))
    const share = (inkBefore(u + half + size / 2) - inkBefore(u + half - size / 2)) / size
    return Math.abs(v) <= tall ? 225 - 195 * share : 225
  })
}
/** Across every half-pixel cut in a range: codes that the decoder reads and that are
 * not the printed one, and the codes that the camera path accepts. */
async function reads(code: string, edge: 'left' | 'right', from: number, to: number, view: View) {
  const own = code.replace(/^0/, ''), wrong = new Set<string>(), accepted = new Set<string>()
  for (let cut = from; cut <= to; cut += 0.5 / (view.module ?? 3)) {
    const pixels = photographed(code, edge, cut, view)
    for (const row of await readBarcodes(pixels, { formats: ['UPCA', 'UPCE', 'EAN8', 'EAN13', 'Code128'], textMode: 'Plain', maxNumberOfSymbols: 8 })) {
      const read = softwareProductCode(row)
      if (read && read !== own) wrong.add(read)
    }
    for (const read of (await readSoftwareBarcodes(pixels)).codes) accepted.add(read)
  }
  return { wrong: [...wrong], accepted: [...accepted] }
}
// `wrong` proves that each picture really tempts the decoder; `accepted` must stay empty.
describe('cut or tilted EAN-13 symbols as a camera sees them', () => {
  it.each<[string, View]>([
    ['turned 8°', { degrees: 8 }], ['turned -8°', { degrees: -8 }], ['blurred 1 px', { blur: 2 }],
    ['skewed 5%', { skew: 0.05 }], ['skewed -5%', { skew: -0.05 }], ['turned, blurred and skewed', { degrees: 8, blur: 2, skew: 0.05 }],
  ])('are not accepted as another product when cut and %s', async (_name, view) => {
    expect(await reads('7435228250860', 'right', 48, 56, view)).toEqual({ wrong: ['14352287'], accepted: [] })
    expect(await reads('0136385222666', 'left', 9, 17, view)).toEqual({ wrong: ['63852226'], accepted: [] })
  })
  // The four gaps found by the second review of PR #236. A margin check missed all of them.
  it.each<[string, string, number, number, View, string]>([
    ['cut and skewed -10%', '5484262347304', 54, 56, { skew: -0.1 }, '14842625'],
    ['cut straight and sharp, with bars 2.4 px wide', '5484262347304', 54, 56, { module: 2.4 }, '14842625'],
    ['cut and turned 8°', '0403348549260', 85, 91, { module: 2.4, degrees: 8 }, '33485492'],
    ['whole, but too tilted for a level scan line to cross every bar', '7435228250860', 125, 125, { degrees: 25 }, '14352287'],
  ])('are not accepted as another product when %s', async (_name, code, from, to, view, wrong) => {
    expect(await reads(code, 'right', from, to, view)).toEqual({ wrong: [wrong], accepted: [] })
  })
  it('are accepted by their full code even when part of them also reads as a short one', async () => {
    const pixels = photographed('7435228250860', 'right', 125, { degrees: 20 })
    expect(await readSoftwareBarcodes(pixels)).toMatchObject({ codes: ['7435228250860'], tooSmall: null, shortSeen: true })
  })
  // With bars barely over 1 px wide the decoder misreads digits and still finds a valid
  // full-length code. The minimum width refuses these, right or wrong.
  it.each([
    ['5633464424072', 1.2, 4, '2643164224172'], ['5919759417432', 1.3, 4, '5919740411432'],
    ['5912619562549', 1.2, 8, '6225207220219'], ['5311548065914', 1.25, 12, '6311141065914'],
  ])('are not accepted as another full code when very small: %s at %s px per module', async (code, module, degrees, wrong) => {
    const pixels = photographed(code, 'right', 125, { module, degrees })
    expect(await readSoftwareBarcodes(pixels)).toMatchObject({ codes: [], tooSmall: wrong, shortSeen: false })
    expect(await decodeSoftwareBarcode(pixels)).toBeNull()
  })
  it('are measured in the decoded picture, whatever its scale or tilt', async () => {
    const code = '5901234123457'
    for (const degrees of [0, 10]) {
      expect((await readSoftwareBarcodes(photographed(code, 'right', 125, { module: 2.1, degrees }))).tooSmall).toBe(code)
      expect((await readSoftwareBarcodes(photographed(code, 'right', 125, { module: 2.3, degrees }))).codes).toEqual([code])
    }
  })
  it('are not accepted when a blurred symbol gives the same wrong code twice', async () => {
    // Two matching readings are not enough here: at a minimum of 2 px per module this
    // passed. The 2.2 px minimum refuses both.
    const confirm = createConfirmation(), code = '3687470120499'
    const [first, second] = await Promise.all([2, 2.05].map(module =>
      readSoftwareBarcodes(photographed(code, 'right', 125, { module, degrees: 8, blur: 2 }))))
    expect([first!.tooSmall, second!.tooSmall]).toEqual(['681310120499', '681310120499'])
    expect(confirm('centre', first!, 0, 20)).toBeNull()
    expect(confirm('centre', second!, 170, 190)).toBeNull()
  })
  // KNOWN GAP, reported in PR #236: a badly out-of-focus symbol can rarely give the same
  // wrong code twice at any size. `fails` turns red once this is fixed.
  it.fails('KNOWN GAP: are not accepted as another full code when badly out of focus', async () => {
    const confirm = createConfirmation(), code = '2738685828678'
    const [first, second] = await Promise.all([14.5, 15].map(degrees =>
      readSoftwareBarcodes(photographed(code, 'right', 125, { module: 2.6, degrees, blur: 2.5 }))))
    confirm('centre', first!, 0, 20)
    expect([null, code]).toContain(confirm('centre', second!, 170, 190)) // Reads 730087828678 twice.
  })
})
