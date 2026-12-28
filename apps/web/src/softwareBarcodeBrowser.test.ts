import { afterEach, describe, expect, it, vi } from 'vitest'
import { MissingBuildFile } from './missingBuildFile'
import { loadSoftwareBarcode } from './softwareBarcodeBrowser'

const prepareZXingModule = vi.hoisted(() => vi.fn())
vi.mock('zxing-wasm/reader', async original => ({ ...await original<object>(), prepareZXingModule }))
afterEach(() => { vi.unstubAllGlobals() })

describe('software decoder load failures', () => {
  const reason = new Error('Aborted')

  it('reports a file that is gone, and keeps the original reason', async () => {
    prepareZXingModule.mockRejectedValue(reason)
    const fetcher = vi.fn().mockResolvedValue(new Response(null, { status: 404 }))
    vi.stubGlobal('fetch', fetcher)
    const failure = await loadSoftwareBarcode().catch((cause: unknown) => cause)
    expect(failure).toBeInstanceOf(MissingBuildFile)
    expect((failure as Error).cause).toBe(reason)
    expect(fetcher).toHaveBeenCalledExactlyOnceWith(expect.stringContaining('zxing_reader'))
  })

  it.each([
    ['the browser refused WebAssembly', () => Promise.resolve(new Response())],
    ['the server is unreachable', () => Promise.reject(new TypeError('offline'))],
  ])('does not blame an update when %s', async (_name, reply) => {
    prepareZXingModule.mockRejectedValue(reason)
    vi.stubGlobal('fetch', vi.fn(reply))
    await expect(loadSoftwareBarcode()).rejects.toBe(reason)
  })
})
