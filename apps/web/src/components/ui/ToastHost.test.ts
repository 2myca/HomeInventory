import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import ToastHost from './ToastHost.vue'
import { useToastStore } from '../../stores/toasts'

describe('ToastHost', () => {
  it('queues notifications, expires each independently and invokes Undo once', async () => {
    vi.useFakeTimers()
    const wrapper = mount(ToastHost)
    try {
      const toast = useToastStore()
      const undo = vi.fn()
      expect(wrapper.find('.comb-toast').exists()).toBe(false)
      const liveRegion = wrapper.get('[role="status"][aria-live="polite"][aria-atomic="true"]')
      expect(liveRegion.text()).toBe('')
      const liveNode = liveRegion.element
      toast.show({ message: 'Box moved.' })
      toast.show({ message: 'Item removed.', action: { label: 'Undo', handler: undo } })
      await nextTick()
      expect(wrapper.get('[aria-live="polite"]').text()).toBe('Box moved.')
      expect(wrapper.get('[aria-live="polite"]').element).toBe(liveNode)
      await vi.advanceTimersByTimeAsync(5000)
      expect(wrapper.get('[aria-live="polite"]').text()).toBe('Item removed.')
      expect(wrapper.get('[aria-live="polite"]').element).toBe(liveNode)
      await wrapper.get('.comb-toast-action').trigger('click')
      expect(undo).toHaveBeenCalledTimes(1)
      expect(wrapper.get('[aria-live="polite"]').text()).toBe('')
      expect(wrapper.get('[aria-live="polite"]').element).toBe(liveNode)
      expect(wrapper.find('.comb-toast').exists()).toBe(false)
    } finally { wrapper.unmount(); vi.useRealTimers() }
  })

  it('pauses for hover and focus and resumes with remaining time', async () => {
    vi.useFakeTimers()
    const wrapper = mount(ToastHost, { attachTo: document.body })
    try {
      const toast = useToastStore()
      toast.show({ message: 'Saved.', timeout: 1000 })
      await nextTick()
      await vi.advanceTimersByTimeAsync(400)
      await wrapper.get('.comb-toast').trigger('mouseenter')
      await vi.advanceTimersByTimeAsync(2000)
      const button = wrapper.get('button')
      button.element.focus()
      await wrapper.get('.comb-toast').trigger('mouseleave')
      await vi.advanceTimersByTimeAsync(2000)
      expect(wrapper.text()).toContain('Saved.')
      button.element.blur()
      await vi.advanceTimersByTimeAsync(599)
      expect(wrapper.text()).toContain('Saved.')
      await vi.advanceTimersByTimeAsync(1)
      expect(wrapper.find('.comb-toast').exists()).toBe(false)
      toast.show({ message: 'Moved.' })
      await nextTick()
      await wrapper.get('[aria-label="Dismiss notification"]').trigger('click')
      expect(wrapper.find('.comb-toast').exists()).toBe(false)
    } finally { wrapper.unmount(); vi.useRealTimers() }
  })
})
