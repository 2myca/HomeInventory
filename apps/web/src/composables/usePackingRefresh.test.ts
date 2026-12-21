import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { mount } from '@vue/test-utils'
import { usePackingRefresh } from './usePackingRefresh'

function harness(paused: () => boolean) {
  const refresh = vi.fn(async () => undefined)
  const Probe = defineComponent({
    setup() {
      usePackingRefresh({ refresh, paused })
      return () => h('div')
    },
  })
  return { refresh, wrapper: mount(Probe) }
}
function setVisibility(state: 'visible' | 'hidden') {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state })
  document.dispatchEvent(new Event('visibilitychange'))
}

describe('packing live refresh', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => { setVisibility('visible'); vi.useRealTimers() })

  it('polls about every 10 seconds while visible and refreshes on focus', async () => {
    const { refresh, wrapper } = harness(() => false)
    await vi.advanceTimersByTimeAsync(9_999)
    expect(refresh).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    expect(refresh).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(refresh).toHaveBeenCalledTimes(2)
    window.dispatchEvent(new Event('focus'))
    await vi.advanceTimersByTimeAsync(0)
    expect(refresh).toHaveBeenCalledTimes(3)
    wrapper.unmount()
  })

  it('never refreshes while a write is in flight', async () => {
    let writing = true
    const { refresh, wrapper } = harness(() => writing)
    await vi.advanceTimersByTimeAsync(30_000)
    window.dispatchEvent(new Event('focus'))
    expect(refresh).not.toHaveBeenCalled()
    writing = false
    await vi.advanceTimersByTimeAsync(10_000)
    expect(refresh).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('stops while hidden, refreshes again when visible, and stops for good on navigation away', async () => {
    const { refresh, wrapper } = harness(() => false)
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(60_000)
    expect(refresh).not.toHaveBeenCalled()
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(refresh).toHaveBeenCalledTimes(1)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(60_000)
    window.dispatchEvent(new Event('focus'))
    setVisibility('visible')
    expect(refresh).toHaveBeenCalledTimes(1)
  })
})
