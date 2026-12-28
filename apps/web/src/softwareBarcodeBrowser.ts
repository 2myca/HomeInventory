import { prepareZXingModule } from 'zxing-wasm/reader'
import wasmUrl from 'zxing-wasm/reader/zxing_reader.wasm?url'
import { decodeSoftwareBarcode } from './softwareBarcode'
export { readSoftwareBarcodes } from './softwareBarcode'

// Vite emits a matching versioned WASM asset with the application.
// Never fall back to the dependency's default public CDN.
const overrides = { locateFile: (path: string, prefix: string) => path.endsWith('.wasm') ? wasmUrl : prefix + path }
let initialized: Promise<unknown> | null = null
export async function loadSoftwareBarcode() {
  if (!initialized) initialized = prepareZXingModule({ overrides, fireImmediately: true })
  try {
    await initialized
    return decodeSoftwareBarcode
  } catch (cause) {
    initialized = null
    throw cause
  }
}

const PROBE_TIMEOUT_MS = 3000
let probe: Promise<boolean> | null = null
/** After a failed load: is the decoder's WebAssembly file gone from the server?
 *
 * Only a 404 means that a newer build replaced it. A browser that refuses
 * WebAssembly, a lost connection or a slow answer is not fixed by a reload.
 * This never rejects and takes 3 seconds at most, but do not wait for it: the
 * other scan options must start first. Failures at the same time share it.
 */
export function decoderFileMissing() {
  probe ??= askServer().finally(() => { probe = null })
  return probe
}
async function askServer() {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS)
  try { return (await fetch(wasmUrl, { signal: controller.signal })).status === 404 }
  catch { return false }
  finally {
    clearTimeout(timer)
    controller.abort() // The status is enough. Do not download the file.
  }
}
