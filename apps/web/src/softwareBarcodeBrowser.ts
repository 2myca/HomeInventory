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
