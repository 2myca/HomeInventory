import type { CameraRead } from './productBarcode'

/** Pause between frames. Also the decode time both passes may share. */
export const FRAME_INTERVAL_MS = 150
/** Longest side of the downsampled whole-frame pass. */
export const OVERVIEW_EDGE = 960

export type ScanPass = 'overview' | 'centre'
export interface Region { x: number; y: number; width: number; height: number }

/** Full-resolution area where people aim a 1D barcode: the middle 60% × 35%. */
export function centreCrop(frameWidth: number, frameHeight: number): Region {
  const width = Math.max(1, Math.round(frameWidth * 0.6))
  const height = Math.max(1, Math.round(frameHeight * 0.35))
  return { x: Math.floor((frameWidth - width) / 2), y: Math.floor((frameHeight - height) / 2), width, height }
}

/** Run both passes on a frame while their last measured times fit the budget;
 * otherwise alternate them, one per frame, so a slow phone keeps the cadence.
 * Every run is measured again, so a slow start or a hot phone recovers. */
export function createPassPlanner(budgetMs: number) {
  const cost: Record<ScanPass, number> = { overview: 0, centre: 0 }
  let last: ScanPass = 'centre'
  return {
    next(): ScanPass[] {
      if (cost.overview + cost.centre <= budgetMs) {
        last = 'centre'
        return ['overview', 'centre']
      }
      last = last === 'centre' ? 'overview' : 'centre'
      return [last]
    },
    record(pass: ScanPass, milliseconds: number) { cost[pass] = milliseconds },
  }
}

export const onlyCode = (codes: string[]): string | null => codes.length === 1 ? codes[0]! : null

/** How long a first reading waits for the one that confirms it. */
export const CONFIRM_WITHIN_MS = 1000

/** Accept a product code only after two matching readings in a row (#234). Either
 * pass can give either reading. A pass that sees nothing does not break the pair
 * when the other pass gave the first reading: often only the crop can read a
 * barcode. The pair starts again when the pass that read the code no longer does,
 * when another code or several codes appear (even one refused as too small), or
 * after a second. Create one per camera start: nothing carries over. */
export function createConfirmation() {
  let pending: { code: string; pass: ScanPass; at: number } | null = null
  return (pass: ScanPass, { codes, tooSmall }: CameraRead, started: number, finished: number): string | null => {
    const code = onlyCode(codes)
    if (code !== null) {
      if (pending?.code === code && started - pending.at <= CONFIRM_WITHIN_MS) return code
      pending = { code, pass, at: finished }
    } else if (tooSmall !== pending?.code && (tooSmall !== null || codes.length > 1 || pass === pending?.pass)) {
      pending = null
    }
    return null
  }
}

/** Prefer detail on fixed-focus cameras, but never repeatedly renegotiate.
 * The overview is unchanged; measure the whole decode (capture + both passes).
 * Only a source above 720p benefits from a resolution downgrade. */
export function createResolutionFallback() {
  let attempted = false
  return (width: number, height: number, elapsed: number): boolean => {
    if (attempted || Math.max(width, height) <= 1280 || elapsed <= FRAME_INTERVAL_MS) return false
    attempted = true
    return true
  }
}
export const cameraResolution = (high: boolean) => ({
  width: { ideal: high ? 1920 : 1280 }, height: { ideal: high ? 1080 : 720 },
})
