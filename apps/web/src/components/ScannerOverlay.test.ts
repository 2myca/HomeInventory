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
    const wrapper = mount(ScannerOverlay, { props: { video, guide: true, state: 'small', symbols } })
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
