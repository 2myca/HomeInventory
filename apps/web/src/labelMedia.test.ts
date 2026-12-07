import { describe, expect, it } from 'vitest'
import { labelMedia, labelLayout } from './labelMedia'

describe('physical label layout', () => {
  it('supports the eight legacy roll sizes in both orientations', () => {
    expect(Object.keys(labelMedia)).toEqual(['50x30', '40x30', '40x40', '50x50', '40x60', '40x70', '50x70', '50x80'])
    for (const media of Object.keys(labelMedia) as (keyof typeof labelMedia)[]) {
      for (const orientation of ['portrait', 'landscape'] as const) {
        const result = labelLayout(media, orientation, 49)
        const [w, h] = labelMedia[media]
        expect(result.width * result.height).toBe(w * h)
        expect(orientation === 'portrait' ? result.height >= result.width : result.width >= result.height).toBe(true)
        expect(result.qr / 49).toBeGreaterThanOrEqual(0.4)
        expect(result.qr + 2 * result.padding).toBeLessThanOrEqual(Math.min(w, h))
        expect(result.textWidth).toBeGreaterThan(0)
        expect(result.textHeight).toBeGreaterThan(0)
      }
    }
  })
  it('rejects QR geometry too dense to fit rather than shrinking modules', () => {
    expect(() => labelLayout('40x30', 'landscape', 100)).toThrow()
  })
})
