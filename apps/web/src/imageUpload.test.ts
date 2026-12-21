import { afterEach, describe, expect, it, vi } from 'vitest'
import { encodePhoto, validPhoto, PACKING_PHOTO } from './imageUpload'

const MiB = 1024 * 1024

function browser(width = 4032, height = 3024, sizes = [4]) {
  const bitmap = { width, height, close: vi.fn() }
  const decode = vi.fn(async () => bitmap)
  vi.stubGlobal('createImageBitmap', decode)
  const draw = vi.fn()
  const fill = vi.fn()
  const context = { fillStyle: '', fillRect: fill, drawImage: draw }
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
    context as unknown as ReturnType<HTMLCanvasElement['getContext']>,
  )
  const encode = vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(callback => {
    const size = sizes.shift() ?? 4
    const bytes = new Uint8Array(size)
    bytes.set([255, 216, 255, 217])
    const blob = new Blob([bytes], { type: 'image/jpeg' })
    Object.defineProperty(blob, 'arrayBuffer', { value: async () => bytes.buffer })
    callback(blob)
  })
  return { bitmap, decode, draw, fill, context, encode }
}

describe('phone photo preparation', () => {
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

  it('accepts larger JPEG and PNG inputs but rejects HEIC, empty and excessive files', () => {
    expect(validPhoto(new File([new Uint8Array(2 * MiB)], 'phone.jpg', { type: 'image/jpeg' }))).toBe(true)
    expect(validPhoto(new File(['png'], 'phone.png', { type: 'image/png' }))).toBe(true)
    expect(validPhoto(new File(['heic'], 'phone.heic', { type: 'image/heic' }))).toBe(false)
    expect(validPhoto(new File([], 'empty.jpg', { type: 'image/jpeg' }))).toBe(false)
    expect(validPhoto(new File([new Uint8Array(26 * MiB)], 'huge.jpg', { type: 'image/jpeg' }))).toBe(false)
  })

  it('decodes with orientation, fits within 1280 pixels, flattens and encodes JPEG', async () => {
    const b = browser()
    const file = new File([new Uint8Array(2 * MiB)], 'phone.jpg', { type: 'image/jpeg' })
    expect(await encodePhoto(file)).toBe('/9j/2Q==')
    expect(b.decode).toHaveBeenCalledWith(file, { imageOrientation: 'from-image' })
    expect(b.context.fillStyle).toBe('white')
    expect(b.fill).toHaveBeenCalledWith(0, 0, 1280, 960)
    expect(b.draw).toHaveBeenCalledWith(b.bitmap, 0, 0, 1280, 960)
    expect(b.encode).toHaveBeenCalledWith(expect.any(Function), 'image/jpeg', 0.85)
    expect(b.bitmap.close).toHaveBeenCalledOnce()
  })

  it('does not upscale a small image and retries encoding at lower quality within the upload limit', async () => {
    const b = browser(200, 300, [MiB + 1, 4])
    expect(await encodePhoto(new File(['png'], 'small.png', { type: 'image/png' }))).toBe('/9j/2Q==')
    expect(b.draw).toHaveBeenCalledWith(b.bitmap, 0, 0, 200, 300)
    expect(b.encode.mock.calls.map(call => call[2])).toEqual([0.85, 0.7])
  })

  it('rejects excessive decoded dimensions and releases the decoded image', async () => {
    const b = browser(10000, 10000)
    await expect(encodePhoto(new File(['jpeg'], 'large.jpg', { type: 'image/jpeg' }))).rejects.toThrow()
    expect(b.draw).not.toHaveBeenCalled()
    expect(b.bitmap.close).toHaveBeenCalledOnce()
  })

  it('rejects a decode failure or an encoder unable to fit the limit', async () => {
    const b = browser(1280, 1280, Array(4).fill(MiB + 1))
    const file = new File(['jpeg'], 'phone.jpg', { type: 'image/jpeg' })
    b.decode.mockRejectedValueOnce(new Error('decode failed'))
    await expect(encodePhoto(file)).rejects.toThrow()
    expect(b.encode).not.toHaveBeenCalled()
    await expect(encodePhoto(file)).rejects.toThrow()
    expect(b.encode).toHaveBeenCalledTimes(4)
    expect(b.bitmap.close).toHaveBeenCalledOnce()
  })

  it('packing capture resizes a phone photo to a 2048 px longest edge at JPEG 0.85', async () => {
    const b = browser(4032, 3024)
    const file = new File([new Uint8Array(3 * MiB)], 'camera.jpg', { type: 'image/jpeg' })
    expect(await encodePhoto(file, PACKING_PHOTO)).toBe('/9j/2Q==')
    expect(b.draw).toHaveBeenCalledWith(b.bitmap, 0, 0, 2048, 1536)
    expect(b.encode.mock.calls.map(call => call[2])).toEqual([0.85])
    expect(b.bitmap.close).toHaveBeenCalledOnce()
  })

  it('packing capture steps down quality, then size, to fit the existing 1 MiB upload limit', async () => {
    const b = browser(3024, 4032, [...Array(4).fill(MiB + 1), 4])
    expect(await encodePhoto(new File(['jpeg'], 'tall.jpg', { type: 'image/jpeg' }), PACKING_PHOTO)).toBe('/9j/2Q==')
    expect(b.encode.mock.calls.map(call => call[2])).toEqual([0.85, 0.75, 0.65, 0.55, 0.85])
    expect(b.draw).toHaveBeenNthCalledWith(1, b.bitmap, 0, 0, 1536, 2048)
    expect(b.draw).toHaveBeenNthCalledWith(2, b.bitmap, 0, 0, 1200, 1600)
  })

  it('packing capture reports an undecodable library photo (HEIC) instead of uploading it', async () => {
    const b = browser()
    await expect(encodePhoto(new File(['heic'], 'library.heic', { type: 'image/heic' }), PACKING_PHOTO)).rejects.toThrow()
    b.decode.mockRejectedValueOnce(new Error('cannot decode'))
    await expect(encodePhoto(new File(['jpeg'], 'broken.jpg', { type: 'image/jpeg' }), PACKING_PHOTO)).rejects.toThrow()
    expect(b.encode).not.toHaveBeenCalled()
  })
})
