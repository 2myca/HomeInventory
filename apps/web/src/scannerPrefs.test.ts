import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createScannerFeedback, readScannerPrefs, SCANNER_PREFS_KEY, useScannerPrefs } from './scannerPrefs'
import { mount } from '@vue/test-utils'
import ScannerSettings from './components/ScannerSettings.vue'

beforeEach(() => localStorage.clear())
afterEach(() => { vi.unstubAllGlobals(); Reflect.deleteProperty(navigator, 'vibrate'); localStorage.clear() })

describe('scanner device preferences', () => {
  it('defaults and recovers from improper storage', () => {
    for (const raw of [null, '{', 'null', '{"sound":1,"vibrate":"no"}']) {
      if (raw === null) localStorage.removeItem(SCANNER_PREFS_KEY)
      else localStorage.setItem(SCANNER_PREFS_KEY, raw)
      expect(readScannerPrefs()).toEqual({ sound: false, vibrate: true })
    }
  })
  it('persists each toggle immediately independently of household settings', async () => {
    const wrapper = mount(ScannerSettings)
    const [beep, vibrate] = wrapper.findAll('input')
    await beep!.setValue(true)
    await vibrate!.setValue(false)
    expect(useScannerPrefs().prefs.value).toEqual({ sound: true, vibrate: false })
    wrapper.unmount()
  })
  it('plays optional vibration only if enabled and supported', () => {
    const vibrate = vi.fn()
    Object.defineProperty(navigator, 'vibrate', { configurable: true, value: vibrate })
    createScannerFeedback({ sound: false, vibrate: false }).play()
    expect(vibrate).not.toHaveBeenCalled()
    createScannerFeedback({ sound: false, vibrate: true }).play()
    expect(vibrate).toHaveBeenCalledExactlyOnceWith(40)
    Reflect.deleteProperty(navigator, 'vibrate')
    expect(() => createScannerFeedback({ sound: false, vibrate: true }).play()).not.toThrow()
  })
  it('arms audio only when enabled and plays after the gesture', () => {
    const start = vi.fn(), stop = vi.fn(), close = vi.fn().mockResolvedValue(undefined)
    const frequency = { value: 0 }
    const createOscillator = vi.fn(() => ({ frequency, start, stop, connect: vi.fn(), disconnect: vi.fn() }))
    const gain = { setValueAtTime: vi.fn(), linearRampToValueAtTime: vi.fn() }
    const context = vi.fn(function () { return {
      state: 'running', currentTime: 1, resume: vi.fn().mockResolvedValue(undefined),
      createOscillator, createGain: () => ({ gain, connect: vi.fn(), disconnect: vi.fn() }), close,
    } })
    vi.stubGlobal('AudioContext', context)
    const off = createScannerFeedback({ sound: false, vibrate: false })
    off.arm(); off.play()
    expect(context).not.toHaveBeenCalled()
    const on = createScannerFeedback({ sound: true, vibrate: false })
    on.play()
    expect(context).not.toHaveBeenCalled()
    on.arm(); on.play()
    expect(context).toHaveBeenCalledOnce()
    expect(frequency.value).toBe(880)
    expect(start).toHaveBeenCalledExactlyOnceWith(1)
    expect(stop).toHaveBeenCalledExactlyOnceWith(1.08)
    on.close()
    expect(close).toHaveBeenCalledOnce()
  })
})
