import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { decoderFileMissing, loadSoftwareBarcode } from './softwareBarcodeBrowser'

const prepareZXingModule = vi.hoisted(() => vi.fn())
vi.mock('zxing-wasm/reader', async original => ({ ...await original<object>(), prepareZXingModule }))

describe('software decoder load failures', () => {
  const reason = new Error('Aborted')
  const fetcher = vi.fn<typeof fetch>()
  /** Like a real stalled request: it only ends when it is aborted. */
  const stalled: typeof fetch = (_url, init) => new Promise((_resolve, reject) => {
    init!.signal!.addEventListener('abort', () => reject(init!.signal!.reason))
  })
  beforeEach(() => {
    prepareZXingModule.mockRejectedValue(reason)
    vi.stubGlobal('fetch', fetcher)
  })
  afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers() })

  it('passes the original failure on without asking the server first', async () => {
    fetcher.mockImplementation(stalled)
    await expect(loadSoftwareBarcode()).rejects.toBe(reason)
    expect(fetcher).not.toHaveBeenCalled()
  })

  it.each([
    ['gone', true, async () => new Response(null, { status: 404 })],
    ['still there, so the browser refused WebAssembly', false, async () => new Response('file')],
    ['unknown, because the server failed', false, async () => new Response(null, { status: 503 })],
    ['unknown, because the connection was lost', false, async () => { throw new TypeError('offline') }],
  ])('says whether the file is gone: %s', async (_name, missing, reply) => {
    fetcher.mockImplementation(reply)
    expect(await decoderFileMissing()).toBe(missing)
    expect(fetcher).toHaveBeenCalledExactlyOnceWith(expect.stringContaining('zxing_reader'), expect.anything())
    // Whatever the answer, the rest of the file is not downloaded.
    expect(fetcher.mock.calls[0]![1]!.signal!.aborted).toBe(true)
  })

  it('gives up after 3 seconds and then does not call the file gone', async () => {
    vi.useFakeTimers()
    fetcher.mockImplementation(stalled)
    const answered = vi.fn()
    void decoderFileMissing().then(answered)
    await vi.advanceTimersByTimeAsync(2999)
    expect(answered).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    expect(answered).toHaveBeenCalledExactlyOnceWith(false)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('asks once for failures at the same time, and again for a later one', async () => {
    let answer!: (response: Response) => void
    fetcher.mockReturnValueOnce(new Promise(resolve => { answer = resolve }))
    const start = () => loadSoftwareBarcode().then(() => false, () => decoderFileMissing())
    const both = Promise.all([start(), start()])
    await vi.waitFor(() => { expect(fetcher).toHaveBeenCalled() })
    answer(new Response(null, { status: 404 }))
    expect(await both).toEqual([true, true])
    expect(fetcher).toHaveBeenCalledOnce()
    fetcher.mockResolvedValueOnce(new Response('file'))
    expect(await start()).toBe(false)
    expect(fetcher).toHaveBeenCalledTimes(2)
  })
})
