import { describe, expect, it, vi } from 'vitest'
import { createCameraScanner, type CameraDependencies } from './cameraScanner'

const code = 'boxtrack:v1:018f0000-0000-7000-8000-000000000001:container:018f0000-0000-7000-8000-000000000002'
function fixture(acceptCode?: CameraDependencies['acceptCode']) {
  const stop = vi.fn()
  const stream = { getTracks: () => [{ stop }] } as unknown as MediaStream
  const video = { srcObject: null, play: vi.fn().mockResolvedValue(undefined), pause: vi.fn() } as unknown as HTMLVideoElement
  const decode = vi.fn<CameraDependencies['decode']>()
  const acquire = vi.fn<CameraDependencies['acquire']>().mockResolvedValue(stream)
  const frames = new Map<number, () => void>()
  let next = 0
  const deps: CameraDependencies = {
    acquire, decode, acceptCode,
    schedule: callback => { frames.set(++next, callback); return next },
    cancel: id => { frames.delete(id) },
  }
  const found = vi.fn(), failed = vi.fn()
  const scanner = createCameraScanner(video, deps, found, failed)
  async function frame() {
    const entry = frames.entries().next().value!
    frames.delete(entry[0])
    entry[1]()
    await Promise.resolve()
    await Promise.resolve()
  }
  return { scanner, acquire, decode, stop, stream, video, frames, found, failed, frame }
}

describe('one-shot camera scanning', () => {
  it('ignores external codes and stops before emitting one valid QR', async () => {
    const f = fixture()
    f.decode.mockResolvedValueOnce('https://example.invalid').mockResolvedValueOnce(code)
    await f.scanner.start()
    await f.frame()
    expect(f.found).not.toHaveBeenCalled()
    await f.frame()
    expect(f.found).toHaveBeenCalledExactlyOnceWith(code)
    expect(f.stop).toHaveBeenCalledOnce()
    expect(f.video.srcObject).toBeNull()
    expect(f.frames.size).toBe(0)
  })
  it('accepts explicitly enabled product codes without accepting arbitrary QR URLs', async () => {
    const f = fixture(value => value === '036000291452')
    f.decode.mockResolvedValueOnce('https://example.invalid').mockResolvedValueOnce('036000291452')
    await f.scanner.start()
    await f.frame()
    expect(f.found).not.toHaveBeenCalled()
    await f.frame()
    expect(f.found).toHaveBeenCalledExactlyOnceWith('036000291452')
    expect(f.stop).toHaveBeenCalledOnce()
  })
  it('releases permission granted after cancellation', async () => {
    const f = fixture()
    let resolve!: (stream: MediaStream) => void
    f.acquire.mockReturnValue(new Promise(r => { resolve = r }))
    const starting = f.scanner.start()
    f.scanner.stop()
    resolve(f.stream)
    await starting
    expect(f.stop).toHaveBeenCalledOnce()
    expect(f.video.srcObject).toBeNull()
    expect(f.frames.size).toBe(0)
  })
  it('ignores a decode completing after stop', async () => {
    const f = fixture()
    let resolve!: (value: string | null) => void
    f.decode.mockReturnValue(new Promise(r => { resolve = r }))
    await f.scanner.start()
    await f.frame()
    f.scanner.stop()
    resolve(code)
    await Promise.resolve()
    expect(f.found).not.toHaveBeenCalled()
    expect(f.frames.size).toBe(0)
  })
  it('reports acquisition failure without leaking tracks or scheduling frames', async () => {
    const f = fixture()
    f.acquire.mockRejectedValue(new Error('denied'))
    await f.scanner.start()
    expect(f.failed).toHaveBeenCalledOnce()
    expect(f.frames.size).toBe(0)
  })
})
