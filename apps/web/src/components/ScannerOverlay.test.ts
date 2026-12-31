import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ScannerOverlay from './ScannerOverlay.vue'

afterEach(() => vi.unstubAllGlobals())
describe('scanner overlay', () => {
  it.each([true, false])('respects reduced motion (%s) and uses distinct outline shapes', async reduced => {
    vi.stubGlobal('matchMedia', () => ({ matches: reduced, addEventListener: vi.fn(), removeEventListener: vi.fn() }))
    const video = document.createElement('video')
    Object.defineProperties(video, { videoWidth: { value: 1280 }, videoHeight: { value: 720 } })
    video.getBoundingClientRect = () => ({ width: 320, height: 180 }) as DOMRect
    const symbols = [{ code: '036000291452', corners: [{ x: 400, y: 320 }, { x: 800, y: 320 }, { x: 800, y: 400 }, { x: 400, y: 400 }] }]
    const wrapper = mount(ScannerOverlay, { props: { video, guide: true, state: 'pending', symbols } })
    expect(wrapper.get('svg').attributes('aria-hidden')).toBe('true')
    expect(wrapper.find('.scanner-laser-moving').exists()).toBe(!reduced)
    expect(wrapper.get('.scanner-outline-colour').attributes('points')).toBe('100,80 200,80 200,100 100,100')
    expect(wrapper.find('.scanner-detection-accepted').exists()).toBe(false)
    await wrapper.setProps({ state: 'accepted' })
    expect(wrapper.find('.scanner-detection-accepted').exists()).toBe(true)
    await wrapper.setProps({ state: 'clear', symbols: [] })
    expect(wrapper.find('.scanner-detection').exists()).toBe(false)
    wrapper.unmount()
  })
})

it('maps the guide and outlines to the actual cover or contain video fit on resize', async () => {
  const video = document.createElement('video')
  Object.defineProperties(video, { videoWidth: { value: 1280 }, videoHeight: { value: 720 } })
  video.getBoundingClientRect = () => ({ width: 360, height: 504 }) as DOMRect
  video.style.objectFit = 'cover'
  document.body.append(video)
  const symbols = [{ code: '036000291452', corners: [{ x: 540, y: 320 }, { x: 740, y: 320 }, { x: 740, y: 400 }, { x: 540, y: 400 }] }]
  const wrapper = mount(ScannerOverlay, { props: { video, guide: true, state: 'accepted', symbols } })
  try {
    const guide = () => wrapper.get('svg svg')
    // Centre crop = 768 x 252 at (256, 234); cover scale = .7.
    expect(Number(guide().attributes('x'))).toBeCloseTo(-88.8)
    expect(Number(guide().attributes('y'))).toBeCloseTo(163.8)
    expect(Number(guide().attributes('width'))).toBeCloseTo(537.6)
    expect(Number(guide().attributes('height'))).toBeCloseTo(176.4)
    const points = () => wrapper.get('.scanner-outline-colour').attributes('points')!.split(/[ ,]/).map(Number)
    expect(points()[0]).toBeCloseTo(110)
    expect(points()[1]).toBeCloseTo(224)
    video.style.objectFit = 'contain'
    video.dispatchEvent(new Event('resize'))
    await wrapper.vm.$nextTick()
    expect(Number(guide().attributes('width'))).toBeCloseTo(216)
    expect(Number(guide().attributes('x'))).toBeCloseTo(72)
    expect(points()[0]).toBeCloseTo(151.875)
  } finally { wrapper.unmount(); video.remove() }
})
