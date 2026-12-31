import { afterEach, describe, expect, it, vi } from 'vitest'
import { centreCrop } from './scanPasses'
import { mapFrameRect, mapFramePoint, frameCorners, useScanOutline } from './scanOverlay'

describe('scanner coordinate mapping', () => {
  it('maps the real crop at contain with vertical letterboxing', () => {
    expect(mapFrameRect(centreCrop(1280, 720), 1280, 720, 320, 320, 'contain')).toEqual({
      x: 64, y: 128.5, width: 192, height: 63,
    })
  })
  it('maps portrait contain with horizontal letterboxing', () => {
    expect(mapFrameRect(centreCrop(720, 1280), 720, 1280, 320, 320, 'contain')).toEqual({
      x: 106, y: 104, width: 108, height: 112,
    })
  })
  it('maps cover with horizontal cropping, including offscreen points', () => {
    expect(mapFrameRect(centreCrop(1280, 720), 1280, 720, 180, 360, 'cover')).toEqual({
      x: -102, y: 117, width: 384, height: 126,
    })
    expect(mapFramePoint({ x: 0, y: 0 }, 1280, 720, 180, 360, 'cover')).toEqual({ x: -230, y: 0 })
  })
  it('maps portrait cover with vertical cropping', () => {
    expect(mapFrameRect(centreCrop(720, 1280), 720, 1280, 360, 180, 'cover')).toEqual({
      x: 72, y: -22, width: 216, height: 224,
    })
  })
  it('maps corners from rounded overview dimensions and crop offsets', () => {
    expect(frameCorners([{ x: 480, y: 270 }], { x: 0, y: 0, width: 1280, height: 720 }, 960, 540)).toEqual([{ x: 640, y: 360 }])
    expect(frameCorners([{ x: 100, y: 20 }], centreCrop(1280, 720), 768, 252)).toEqual([{ x: 356, y: 254 }])
    expect(frameCorners([{ x: 960, y: 541 }], { x: 0, y: 0, width: 1281, height: 722 }, 960, 541)).toEqual([{ x: 1281, y: 722 }])
  })
})

describe('scanner outline state', () => {
  afterEach(() => vi.useRealTimers())
  it('represents ambiguity, small codes, acceptance and clearing without changing codes', () => {
    vi.useFakeTimers()
    const outline = useScanOutline(), a = '036000291452', b = '5901234123457'
    const corners = [{ x: 0, y: 0 }, { x: 220, y: 0 }, { x: 220, y: 60 }, { x: 0, y: 60 }]
    const symbols = [{ code: a, corners }, { code: b, corners }]
    outline.observe({ codes: [a,b], tooSmall: null, shortSeen: false, symbols }, null)
    expect(outline.state.value).toBe('ambiguous')
    expect(outline.symbols.value).toEqual(symbols)
    outline.observe({ codes: [], tooSmall: a, shortSeen: false, symbols }, null)
    expect(outline.state.value).toBe('small')
    expect(outline.symbols.value).toEqual([symbols[0]])
    vi.advanceTimersByTime(600)
    expect(outline.state.value).toBe('clear')
    expect(outline.symbols.value).toEqual([])
    outline.observe({ codes: [a], tooSmall: null, shortSeen: false, symbols }, null)
    expect(outline.state.value).toBe('pending')
    expect(outline.message.value).toBe('Hold still')
    expect(outline.symbols.value).toEqual([symbols[0]])
    outline.observe({ codes: [a], tooSmall: null, shortSeen: false, symbols }, a)
    expect(outline.state.value).toBe('accepted')
    expect(outline.message.value).toBe('Barcode found')
    outline.clear()
    expect(outline.message.value).toBe('')
  })
})
