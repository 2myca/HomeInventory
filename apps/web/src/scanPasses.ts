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
