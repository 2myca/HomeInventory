import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { CameraRead } from '../productBarcode'

enableAutoUnmount(afterEach)

const loadSoftwareBarcode = vi.fn<() => Promise<unknown>>()
const readSoftwareBarcodes = vi.fn<(pixels: ImageData) => Promise<CameraRead>>()
const decoderFileMissing = vi.fn<() => Promise<boolean>>()
const seen = (...codes: string[]): CameraRead => ({ codes, tooSmall: null, shortSeen: false })
const shortSeen: CameraRead = { codes: [], tooSmall: null, shortSeen: true }
const tooSmall = (code: string): CameraRead => ({ codes: [], tooSmall: code, shortSeen: false })
vi.mock('../softwareBarcodeBrowser', () => ({ loadSoftwareBarcode, readSoftwareBarcodes, decoderFileMissing }))
const jsQR = vi.fn()
vi.mock('jsqr', () => ({ default: jsQR }))

const unavailable = 'Barcode scanning unavailable.'
const drawImage = vi.fn()
const trackStop = vi.fn()
let warn: ReturnType<typeof vi.spyOn>

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  vi.resetModules() // The warning is reported once per page load, so start a new one.
  jsQR.mockReturnValue(null)
  loadSoftwareBarcode.mockResolvedValue(undefined)
  readSoftwareBarcodes.mockResolvedValue(seen())
  decoderFileMissing.mockResolvedValue(false)
  warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  vi.stubGlobal('isSecureContext', true)
  vi.stubGlobal('BarcodeDetector', undefined)
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: {
    getUserMedia: vi.fn().mockImplementation(async () => ({ getTracks: () => [{ stop: trackStop }] })),
  } })
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined)
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
  vi.spyOn(HTMLMediaElement.prototype, 'readyState', 'get').mockReturnValue(4)
  frame(1280, 720)
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(function (this: HTMLCanvasElement) {
    return { canvas: this, drawImage, getImageData: (_x: number, _y: number, width: number, height: number) => ({ width, height, data: [] }) } as never
  })
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
  Reflect.deleteProperty(navigator, 'mediaDevices')
})

function frame(width: number, height: number) {
  vi.spyOn(HTMLVideoElement.prototype, 'videoWidth', 'get').mockReturnValue(width)
  vi.spyOn(HTMLVideoElement.prototype, 'videoHeight', 'get').mockReturnValue(height)
}
async function scanner(productCodes = true) {
  const { default: LocalCameraScanner } = await import('./LocalCameraScanner.vue')
  const wrapper = mount(LocalCameraScanner, { props: { autoStart: true, productCodes } })
  // The decoder is a dynamic import, so give real tasks time to settle.
  await vi.waitFor(() => { if (!vi.getTimerCount()) throw new Error('camera not scanning yet') })
  await flushPromises()
  return wrapper
}
async function nextFrame() {
  vi.advanceTimersByTime(150)
  await flushPromises()
}
async function finishAccepted() {
  vi.advanceTimersByTime(600)
  await flushPromises()
}
const sizes = () => readSoftwareBarcodes.mock.calls.map(([pixels]) => [pixels.width, pixels.height])

describe('camera scanner reading order', () => {
  it.each([true, false])('renders controls and announcements in reading order (phone: %s)', async phoneLayout => {
    loadSoftwareBarcode.mockRejectedValue(new Error('blocked'))
    const { default: LocalCameraScanner } = await import('./LocalCameraScanner.vue')
    const wrapper = mount(LocalCameraScanner, { attachTo: document.body, props: { autoStart: true, productCodes: true, phoneLayout } })
    try {
      await vi.waitFor(() => { if (!vi.getTimerCount()) throw new Error('camera not scanning yet') })
      await flushPromises()
      const children = Array.from(wrapper.element.children)
      const preview = wrapper.get('.scanner-preview').element
      const instruction = wrapper.get('.scanner-preview + p').element
      const status = wrapper.get('[role="status"]').element
      const hint = wrapper.get('p.subtle').element
      const stop = wrapper.get('button').element
      expect(hint.textContent).toContain(unavailable)
      expect(children).toEqual(phoneLayout
        ? [preview, instruction, status, hint, stop]
        : [stop, preview, instruction, status, hint])
      wrapper.vm.focusAction()
      expect(document.activeElement).toBe(stop)
      await wrapper.get('button').trigger('click')
      expect(wrapper.get('button').text()).toBe('Scan with camera')
      wrapper.vm.focusAction()
      expect(document.activeElement).toBe(wrapper.get('button').element)
    } finally { wrapper.unmount() }
  })

  it('keeps the active preview and populated live region mounted when switching layouts', async () => {
    frame(960, 540)
    readSoftwareBarcodes.mockResolvedValue(tooSmall('036000291452'))
    const { default: LocalCameraScanner } = await import('./LocalCameraScanner.vue')
    const wrapper = mount(LocalCameraScanner, { attachTo: document.body, props: { autoStart: true, productCodes: true } })
    await vi.waitFor(() => { if (!vi.getTimerCount()) throw new Error('camera not scanning yet') })
    await nextFrame()
    wrapper.vm.focusAction()
    expect(document.activeElement).toBe(wrapper.get('button').element)
    const preview = wrapper.get('video').element
    const status = wrapper.get('[role="status"]').element
    expect(status.textContent).toBe('Move closer')
    for (const phoneLayout of [true, false]) {
      await wrapper.setProps({ phoneLayout })
      expect(wrapper.get('video').element).toBe(preview)
      expect(wrapper.get('[role="status"]').element).toBe(status)
      expect(status.textContent).toBe('Move closer')
      expect(navigator.mediaDevices.getUserMedia).toHaveBeenCalledTimes(1)
      expect(trackStop).not.toHaveBeenCalled()
      expect(wrapper.findAll('button')).toHaveLength(1)
      await flushPromises()
      expect(document.activeElement).toBe(wrapper.get('button').element)
      const children = Array.from(wrapper.element.children)
      expect(children.indexOf(wrapper.get('button').element) < children.indexOf(status)).toBe(!phoneLayout)
    }
  })
})

describe('camera fallback copy', () => {
  it.each([true, false])('names the manual options when the camera is unavailable (barcodes: %s)', async productCodes => {
    vi.stubGlobal('isSecureContext', false)
    const { default: LocalCameraScanner } = await import('./LocalCameraScanner.vue')
    const wrapper = mount(LocalCameraScanner, { props: { autoStart: true, productCodes } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toBe(productCodes
      ? 'Camera unavailable. Enter a label code or barcode instead.'
      : 'Camera unavailable. Enter the label code instead.')
    expect(wrapper.find('video').exists()).toBe(false)
    expect(wrapper.get('button').text()).toBe('Scan with camera')
  })

  it.each([true, false])('offers permissions and manual entry after camera denial (barcodes: %s)', async productCodes => {
    vi.mocked(navigator.mediaDevices.getUserMedia).mockRejectedValue(new DOMException('Denied', 'NotAllowedError'))
    const { default: LocalCameraScanner } = await import('./LocalCameraScanner.vue')
    const wrapper = mount(LocalCameraScanner, { props: { autoStart: true, productCodes } })
    await vi.waitFor(() => expect(wrapper.get('[role="alert"]').text()).toBe(productCodes
      ? "Couldn't use camera. Check permissions or enter a label code or barcode."
      : "Couldn't use camera. Check permissions or enter the label code."))
    expect(wrapper.find('video').exists()).toBe(false)
    expect(wrapper.emitted('code')).toBeUndefined()
  })
})

describe('camera scanner decoder failures', () => {
  it('warns once with the reason, keeps the existing hint and keeps reading labels', async () => {
    const reason = new Error("WebAssembly blocked by script-src 'self'")
    loadSoftwareBarcode.mockRejectedValue(reason)
    const wrapper = await scanner()
    expect(wrapper.text()).toContain(unavailable)
    expect(wrapper.text()).toContain('Aim at a Comb label.')
    expect(warn).toHaveBeenCalledExactlyOnceWith(expect.stringContaining('failed to load'), reason)

    const buttons = () => wrapper.findAll('button')
    await buttons().find(button => button.text() === 'Stop')!.trigger('click')
    await buttons().find(button => button.text() === 'Scan with camera')!.trigger('click')
    await vi.waitFor(() => { if (loadSoftwareBarcode.mock.calls.length !== 2 || !vi.getTimerCount()) throw new Error('camera not restarted yet') })
    expect(warn).toHaveBeenCalledOnce()

    const label = 'boxtrack:v1:018f0000-0000-7000-8000-000000000001:container:018f0000-0000-7000-8000-000000000002'
    jsQR.mockReturnValue({ data: label })
    await nextFrame()
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([[label]])
  })
  // Only a file that is gone can be fixed by a reload.
  async function prompts() {
    const { useToastStore } = await import('../stores/toasts')
    return useToastStore().current?.message
  }
  it('offers a reload when the decoder chunk cannot be imported, with the same fallback and one warning', async () => {
    const decoder = () => ({ loadSoftwareBarcode, readSoftwareBarcodes, decoderFileMissing })
    vi.doMock('../softwareBarcodeBrowser', () => { throw new Error('404') })
    try {
      const wrapper = await scanner()
      expect(await prompts()).toBe('Comb was updated.')
      expect(wrapper.text()).toContain(unavailable)
      expect(warn).toHaveBeenCalledOnce()
    } finally { vi.doMock('../softwareBarcodeBrowser', decoder) }
  })
  it('falls back at once, and offers a reload only when the server says that the file is gone', async () => {
    let answer!: (missing: boolean) => void
    decoderFileMissing.mockReturnValue(new Promise(resolve => { answer = resolve }))
    loadSoftwareBarcode.mockRejectedValue(new Error('Aborted'))
    vi.stubGlobal('BarcodeDetector', class {
      static async getSupportedFormats() { return ['ean_13', 'upc_a'] }
      async detect() { return [{ format: 'upc_a', rawValue: '036000291452', cornerPoints: [{ x: 0, y: 0 }, { x: 400, y: 0 }, { x: 400, y: 60 }, { x: 0, y: 60 }] }] }
    })
    // The server has not answered, but the browser's own detector already reads codes.
    const wrapper = await scanner()
    expect(wrapper.text()).not.toContain(unavailable)
    await nextFrame()
    await nextFrame()
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([['036000291452']])
    expect(await prompts()).toBeUndefined()
    // The answer still counts after the scanner has closed.
    wrapper.unmount()
    answer(true)
    await flushPromises()
    expect(await prompts()).toBe('Comb was updated.')
    expect(warn).toHaveBeenCalledOnce()
  })
  it('does not offer a reload when the file is still there', async () => {
    loadSoftwareBarcode.mockRejectedValue(new Error("WebAssembly blocked by script-src 'self'"))
    const wrapper = await scanner()
    expect(decoderFileMissing).toHaveBeenCalledOnce()
    expect(wrapper.text()).toContain(unavailable)
    expect(await prompts()).toBeUndefined()
    expect(warn).toHaveBeenCalledOnce()
  })
  it('does not load, warn about or mention product codes for label-only scans', async () => {
    const wrapper = await scanner(false)
    await nextFrame()
    expect(loadSoftwareBarcode).not.toHaveBeenCalled()
    expect(warn).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain(unavailable)
    expect(drawImage).toHaveBeenCalledOnce()
  })
})

describe('camera scanner passes', () => {
  it('reads a full-resolution centre crop when the downsampled frame has no code', async () => {
    readSoftwareBarcodes.mockImplementation(async pixels => pixels.width === 768 ? seen('036000291452') : seen())
    const wrapper = await scanner()
    expect(wrapper.text()).toContain('Aim at a barcode or Comb label.')
    expect(wrapper.text()).not.toContain(unavailable)
    await nextFrame()
    expect(drawImage.mock.calls.map(call => call.slice(1))).toEqual([
      [0, 0, 1280, 720, 0, 0, 960, 540],
      [256, 234, 768, 252, 0, 0, 768, 252],
    ])
    expect(jsQR).toHaveBeenCalledOnce()
    expect(wrapper.emitted('code')).toBeUndefined()
    await nextFrame()
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([['036000291452']])
    expect(trackStop).toHaveBeenCalledOnce()
    expect(warn).not.toHaveBeenCalled()
  })
  it('accepts a code that both passes of one frame read', async () => {
    readSoftwareBarcodes.mockResolvedValue(seen('5901234123457'))
    const wrapper = await scanner()
    await nextFrame()
    expect(sizes()).toEqual([[960, 540], [768, 252]])
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([['5901234123457']])
  })
  it('needs two frames and no crop when the picture was not downsampled', async () => {
    frame(960, 540)
    readSoftwareBarcodes.mockResolvedValue(seen('5901234123457'))
    const wrapper = await scanner()
    await nextFrame()
    expect(wrapper.emitted('code')).toBeUndefined()
    await nextFrame()
    expect(sizes()).toEqual([[960, 540], [960, 540]])
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([['5901234123457']])
  })
  it('starts again when another code is read in between', async () => {
    frame(960, 540)
    const wrapper = await scanner()
    for (const code of ['036000291452', '5901234123457', '036000291452']) {
      readSoftwareBarcodes.mockResolvedValueOnce(seen(code))
      await nextFrame()
    }
    expect(wrapper.emitted('code')).toBeUndefined()
    readSoftwareBarcodes.mockResolvedValueOnce(seen('036000291452'))
    await nextFrame()
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([['036000291452']])
  })
  it('does not let a reading from before a stop confirm one after the restart', async () => {
    frame(960, 540)
    readSoftwareBarcodes.mockResolvedValue(seen('036000291452'))
    const wrapper = await scanner()
    await nextFrame()
    await wrapper.findAll('button').find(button => button.text() === 'Stop')!.trigger('click')
    await wrapper.findAll('button').find(button => button.text() === 'Scan with camera')!.trigger('click')
    await vi.waitFor(() => { if (!vi.getTimerCount()) throw new Error('camera not restarted yet') })
    await nextFrame()
    expect(wrapper.emitted('code')).toBeUndefined()
    await nextFrame()
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([['036000291452']])
  })
  it('still accepts a Comb QR label on a single reading', async () => {
    const label = 'boxtrack:v1:018f0000-0000-7000-8000-000000000001:container:018f0000-0000-7000-8000-000000000002'
    jsQR.mockReturnValueOnce({ data: label })
    const wrapper = await scanner()
    await nextFrame()
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([[label]])
    expect(readSoftwareBarcodes).not.toHaveBeenCalled()
  })
  it('never lets the crop choose between two codes in view', async () => {
    readSoftwareBarcodes.mockResolvedValueOnce(seen('036000291452', '5901234123457'))
    const wrapper = await scanner()
    await nextFrame()
    expect(sizes()).toEqual([[960, 540]])
    expect(wrapper.emitted('code')).toBeUndefined()
    await nextFrame()
    expect(sizes().slice(1)).toEqual([[960, 540], [768, 252]])
  })
  it('alternates the passes, one per 150 ms frame, when decoding is slow', async () => {
    let clock = 0
    vi.spyOn(performance, 'now').mockImplementation(() => clock)
    readSoftwareBarcodes.mockImplementation(async () => { clock += 100; return seen() })
    await scanner()
    for (let count = 0; count < 4; count++) await nextFrame()
    expect(sizes()).toEqual([[960, 540], [768, 252], [960, 540], [768, 252], [960, 540]])
  })
})

describe('camera scanner on a slow device', () => {
  const upc = '036000291452', ean = '5901234123457'
  /** Each decode takes 100 ms, so the first frame runs both passes (over budget)
   * and later frames alternate: overview, centre, overview, centre… */
  async function alternating() {
    let clock = 0
    vi.spyOn(performance, 'now').mockImplementation(() => clock)
    let next: string[] = []
    readSoftwareBarcodes.mockImplementation(async () => { clock += 100; return seen(...next) })
    const wrapper = await scanner()
    await nextFrame()
    async function sees(pass: 'overview' | 'centre', ...codes: string[]) {
      next = codes
      await nextFrame()
      next = []
      expect(sizes().at(-1), pass).toEqual(pass === 'overview' ? [960, 540] : [768, 252])
    }
    return { wrapper, sees }
  }

  it('accepts a code read by two consecutive centre passes', async () => {
    const { wrapper, sees } = await alternating()
    await sees('overview')
    await sees('centre', upc)
    expect(wrapper.emitted('code')).toBeUndefined()
    await sees('overview')
    await sees('centre', upc)
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([[upc]])
  })
  it('keeps scanning when two centre passes disagree', async () => {
    const { wrapper, sees } = await alternating()
    await sees('overview')
    await sees('centre', upc)
    await sees('overview')
    await sees('centre', ean)
    expect(wrapper.emitted('code')).toBeUndefined()
    await sees('overview')
    await sees('centre', ean)
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([[ean]])
  })
  it('rejects the pair when the overview between them sees several codes', async () => {
    const { wrapper, sees } = await alternating()
    await sees('overview')
    await sees('centre', upc)
    await sees('overview', upc, ean)
    await sees('centre', upc)
    expect(wrapper.emitted('code')).toBeUndefined()
  })
  it('neither trusts nor is blocked by several codes in an earlier frame', async () => {
    const { wrapper, sees } = await alternating()
    await sees('overview', upc, ean)
    await sees('centre', upc) // The crop is read, but is only the first of a pair.
    expect(wrapper.emitted('code')).toBeUndefined()
    await sees('overview')
    await sees('centre', upc)
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([[upc]])
  })
  it('forgets an unconfirmed code when the camera stops and restarts', async () => {
    const { wrapper, sees } = await alternating()
    await sees('overview')
    await sees('centre', upc)
    await wrapper.findAll('button').find(button => button.text() === 'Stop')!.trigger('click')
    await wrapper.findAll('button').find(button => button.text() === 'Scan with camera')!.trigger('click')
    await vi.waitFor(() => { if (!vi.getTimerCount()) throw new Error('camera not restarted yet') })
    await nextFrame() // Both passes again, with nothing in view.
    await sees('overview')
    await sees('centre', upc)
    expect(wrapper.emitted('code')).toBeUndefined()
    await sees('overview')
    await sees('centre', upc)
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([[upc]])
  })
})

describe('short barcodes', () => {
  const hint = 'Barcode too short. Type it in instead.'
  it('shows a hint, accepts nothing and keeps scanning for a full code', async () => {
    const wrapper = await scanner()
    await nextFrame()
    expect(wrapper.text()).not.toContain(hint)
    readSoftwareBarcodes.mockResolvedValueOnce(shortSeen)
    await nextFrame()
    expect(wrapper.text()).toContain(hint)
    expect(wrapper.emitted('code')).toBeUndefined()
    expect(trackStop).not.toHaveBeenCalled()
    readSoftwareBarcodes.mockResolvedValue(seen('5901234123457'))
    await nextFrame()
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([['5901234123457']])
    expect(wrapper.text()).not.toContain(hint)
  })
  it('hints for one seen only in the centre crop, and clears the hint on restart', async () => {
    readSoftwareBarcodes.mockResolvedValueOnce(seen()).mockResolvedValueOnce(shortSeen)
    const wrapper = await scanner()
    await nextFrame()
    expect(wrapper.text()).toContain(hint)
    await wrapper.findAll('button').find(button => button.text() === 'Stop')!.trigger('click')
    await wrapper.findAll('button').find(button => button.text() === 'Scan with camera')!.trigger('click')
    await vi.waitFor(() => { if (!vi.getTimerCount()) throw new Error('camera not restarted yet') })
    await nextFrame()
    expect(wrapper.text()).not.toContain(hint)
  })
  it('hints and accepts nothing with the native fallback', async () => {
    loadSoftwareBarcode.mockRejectedValue(new Error('blocked'))
    vi.stubGlobal('BarcodeDetector', class {
      static async getSupportedFormats() { return ['ean_8', 'upc_e', 'upc_a'] }
      async detect() { return [{ format: 'upc_e', rawValue: '04252614', cornerPoints: [{ x: 0, y: 0 }, { x: 240, y: 0 }, { x: 240, y: 60 }, { x: 0, y: 60 }] }] }
    })
    const wrapper = await scanner()
    await nextFrame()
    expect(wrapper.text()).toContain(hint)
    expect(wrapper.text()).not.toContain(unavailable)
    expect(wrapper.emitted('code')).toBeUndefined()
  })
})

describe('small barcodes', () => {
  it('asks to move closer, accepts nothing, and reads the code once it is large enough', async () => {
    frame(960, 540)
    readSoftwareBarcodes.mockResolvedValue(tooSmall('036000291452'))
    const wrapper = await scanner()
    for (let count = 0; count < 3; count++) await nextFrame()
    expect(wrapper.text()).toContain('Move closer')
    expect(wrapper.emitted('code')).toBeUndefined()
    expect(trackStop).not.toHaveBeenCalled()
    readSoftwareBarcodes.mockResolvedValue(seen('036000291452'))
    await nextFrame()
    expect(wrapper.text()).not.toContain('Move closer')
    expect(wrapper.emitted('code')).toBeUndefined()
    await nextFrame()
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([['036000291452']])
  })
  it('does not ask to move closer when the crop reads what the overview finds too small', async () => {
    readSoftwareBarcodes.mockImplementation(async pixels => pixels.width === 768 ? seen('036000291452') : tooSmall('036000291452'))
    const wrapper = await scanner()
    await nextFrame()
    expect(wrapper.text()).not.toContain('Move closer')
    await nextFrame()
    await finishAccepted()
    expect(wrapper.emitted('code')).toEqual([['036000291452']])
  })
})

describe('scanner outline lifecycle', () => {
  it('announces once while ambiguous, clears after 600ms, then holds an accepted read', async () => {
    frame(960, 540)
    const a = '036000291452', b = '5901234123457'
    const corners = [{ x: 100, y: 200 }, { x: 400, y: 200 }, { x: 400, y: 300 }, { x: 100, y: 300 }]
    const wrapper = await scanner()
    readSoftwareBarcodes.mockResolvedValue({ ...seen(a, b), symbols: [{ code: a, corners }, { code: b, corners }] })
    await nextFrame()
    const status = wrapper.get('[aria-live="polite"]')
    expect(status.text()).toBe('Two barcodes. Aim at one.')
    const mutations = vi.fn()
    const observer = new MutationObserver(mutations)
    observer.observe(status.element, { childList: true, characterData: true, subtree: true })
    await nextFrame()
    expect(mutations).not.toHaveBeenCalled()
    observer.disconnect()
    readSoftwareBarcodes.mockResolvedValue(seen())
    for (let i = 0; i < 4; i++) await nextFrame()
    expect(status.text()).toBe('')
    readSoftwareBarcodes.mockResolvedValue({ ...seen(a), symbols: [{ code: a, corners }] })
    await nextFrame()
    expect(status.text()).toBe('Hold still')
    await nextFrame()
    expect(status.text()).toBe('Code found')
    expect(wrapper.emitted('code')).toBeUndefined()
    vi.advanceTimersByTime(599)
    await flushPromises()
    expect(wrapper.emitted('code')).toBeUndefined()
    vi.advanceTimersByTime(1)
    await flushPromises()
    expect(wrapper.emitted('code')).toEqual([[a]])
  })

  it('cancels delayed acceptance when stopped', async () => {
    readSoftwareBarcodes.mockResolvedValue(seen('036000291452'))
    const wrapper = await scanner()
    await nextFrame()
    expect(wrapper.get('[aria-live="polite"]').text()).toBe('Code found')
    await wrapper.get('button').trigger('click')
    await finishAccepted()
    expect(wrapper.emitted('code')).toBeUndefined()
  })
})

it('requests 1080p and renegotiates to 720p once a frame exceeds the budget', async () => {
  frame(1920, 1080)
  const applyConstraints = vi.fn(async () => { frame(1280, 720) })
  vi.mocked(navigator.mediaDevices.getUserMedia).mockResolvedValue({
    getTracks: () => [{ stop: trackStop }],
    getVideoTracks: () => [{ applyConstraints }],
  } as unknown as MediaStream)
  let clock = 0
  vi.spyOn(performance, 'now').mockImplementation(() => clock)
  readSoftwareBarcodes.mockImplementation(async () => { clock += 100; return seen() })
  await scanner()
  expect(navigator.mediaDevices.getUserMedia).toHaveBeenCalledWith({
    audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } },
  })
  await nextFrame()
  expect(sizes()).toEqual([[960, 540], [1152, 378]])
  expect(applyConstraints).toHaveBeenCalledWith({ width: { ideal: 1280 }, height: { ideal: 720 } })
  await nextFrame()
  await nextFrame()
  expect(applyConstraints).toHaveBeenCalledTimes(1)
  expect(sizes()).toContainEqual([768, 252])
})
