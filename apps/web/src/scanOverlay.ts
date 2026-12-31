import { ref } from 'vue'
import type { CameraRead, Point, ScanSymbol } from './productBarcode'
import type { Region } from './scanPasses'

export type VideoFit = 'cover' | 'contain'
/** Centred object-position, matching the camera preview. The result may extend
 * past the viewport for cover or sit inside it for contain. */
export function mapFrameRect(rect: Region, videoW: number, videoH: number, boxW: number, boxH: number, fit: VideoFit): Region {
  const scale = (fit === 'cover' ? Math.max : Math.min)(boxW / videoW, boxH / videoH)
  return {
    x: (boxW - videoW * scale) / 2 + rect.x * scale,
    y: (boxH - videoH * scale) / 2 + rect.y * scale,
    width: rect.width * scale, height: rect.height * scale,
  }
}

export function mapFramePoint(point: Point, videoW: number, videoH: number, boxW: number, boxH: number, fit: VideoFit): Point {
  const { x, y } = mapFrameRect({ ...point, width: 0, height: 0 }, videoW, videoH, boxW, boxH, fit)
  return { x, y }
}

/** Use the actual rounded pixel dimensions of the pass, not its nominal scale. */
export function frameCorners(points: Point[], region: Region, pixelW: number, pixelH: number): Point[] {
  return points.map(({ x, y }) => ({ x: region.x + x * region.width / pixelW, y: region.y + y * region.height / pixelH }))
}
export function toFrameRead(read: CameraRead, region: Region, pixelW: number, pixelH: number): CameraRead {
  return { ...read, symbols: read.symbols?.map(symbol => ({
    ...symbol, corners: frameCorners(symbol.corners, region, pixelW, pixelH),
  })) }
}

export type OutlineState = 'accepted' | 'ambiguous' | 'small' | 'short' | 'pending' | 'clear'
export const FOUND_MS = 600
export const CLEAR_MS = 600
const messages: Record<OutlineState, string> = {
  accepted: 'Code found', ambiguous: 'Two barcodes. Aim at one.',
  small: 'Move closer', short: 'Barcode too short. Type it in instead.', pending: 'Hold still', clear: '',
}

/** Presentation only: no change to pass planning or the confirmation decision.
 * A blank pass does not flicker the guide when the other pass sees a code. */
export function useScanOutline() {
  const state = ref<OutlineState>('clear')
  const symbols = ref<ScanSymbol[]>([])
  const message = ref('')
  let expiry: ReturnType<typeof setTimeout> | undefined
  let finish: (() => void) | undefined
  let hold: ReturnType<typeof setTimeout> | undefined

  function clear() {
    clearTimeout(expiry)
    clearTimeout(hold)
    finish?.()
    finish = undefined
    state.value = 'clear'
    symbols.value = []
    message.value = ''
  }
  function show(next: OutlineState, matches: ScanSymbol[]) {
    clearTimeout(expiry)
    state.value = next
    symbols.value = matches
    message.value = messages[next] // Same primitive: Vue does not rewrite the live region.
    if (next !== 'accepted') expiry = setTimeout(clear, CLEAR_MS)
  }
  function observe(read: CameraRead, accepted: string | null) {
    const matches = (codes: string[]) => (read.symbols ?? []).filter(symbol => codes.includes(symbol.code))
    if (accepted) show('accepted', matches([accepted]))
    else if (read.codes.length > 1) show('ambiguous', matches(read.codes))
    else if (read.codes.length === 1) show('pending', matches(read.codes))
    else if (read.tooSmall) show('small', matches([read.tooSmall]))
    else if (read.shortSeen) show('short', [])
  }
  function holdAccepted() {
    return new Promise<void>(resolve => {
      finish = resolve
      hold = setTimeout(() => { finish = undefined; resolve() }, FOUND_MS)
    })
  }
  return { state, symbols, message, observe, clear, holdAccepted }
}
