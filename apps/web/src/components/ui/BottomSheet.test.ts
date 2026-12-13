import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import BottomSheet from './BottomSheet.vue'
import { useRouteStore } from '../../stores/route'

describe('BottomSheet', () => {
  it('opens from props, requests close, and restores opener focus', async () => {
    const opener = document.createElement('button')
    document.body.append(opener)
    opener.focus()
    const wrapper = mount(BottomSheet, { attachTo: document.body, props: { open: false, title: 'Move box' } })
    try {
      expect(wrapper.get('dialog').element.open).toBe(false)
      await wrapper.setProps({ open: true })
      await nextTick()
      expect(wrapper.get('dialog').element.open).toBe(true)
      expect(wrapper.get('dialog').attributes('aria-labelledby')).toBe(wrapper.get('h2').attributes('id'))
      await wrapper.get('dialog').trigger('cancel')
      expect(wrapper.emitted('close')).toHaveLength(1)
      await wrapper.setProps({ open: false })
      await nextTick()
      expect(wrapper.get('dialog').element.open).toBe(false)
      expect(document.activeElement).toBe(opener)
    } finally { wrapper.unmount(); opener.remove() }
  })

  it('guards Escape, backdrop, swipe and close button during a blocked write', async () => {
    const wrapper = mount(BottomSheet, { attachTo: document.body, props: { open: true, title: 'Save box', closeBlocked: true } })
    const dialog = wrapper.get('dialog')
    const handle = wrapper.get('.comb-sheet-handle')
    function swipe() {
      for (const [type, clientY] of [['pointerdown', 10], ['pointerup', 100]] as const) {
        const event = new MouseEvent(type, { bubbles: true, button: 0, clientY })
        Object.defineProperty(event, 'pointerId', { value: 1 })
        handle.element.dispatchEvent(event)
      }
    }
    try {
      expect(dialog.attributes('data-close-blocked')).toBe('true')
      expect(wrapper.get('button').element.disabled).toBe(true)
      await dialog.trigger('cancel')
      await dialog.trigger('click', { clientX: -1, clientY: -1 })
      swipe()
      expect(wrapper.emitted('close')).toBeUndefined()
      await wrapper.setProps({ closeBlocked: false })
      await dialog.trigger('cancel')
      await dialog.trigger('click', { clientX: -1, clientY: -1 })
      swipe()
      await wrapper.get('button').trigger('click')
      expect(wrapper.emitted('close')).toHaveLength(4)
    } finally { wrapper.unmount() }
  })

  it('participates in the existing route store navigation lock', async () => {
    const wrapper = mount(BottomSheet, { attachTo: document.body, props: { open: true, closeBlocked: true, title: 'Save' } })
    const route = useRouteStore()
    route.start(vi.fn(), () => ({
      form: null, movement: null, scanPlacement: null, boxItemEditor: null,
      managerEditing: false, barcodeCreating: false, preferencesSaving: false,
      packingSwitch: null, packingBusy: false, packing: null,
    }))
    try {
      expect(route.blockedNavigation()).toBe(true)
      await wrapper.setProps({ closeBlocked: false })
      expect(route.blockedNavigation()).toBe(false)
      await wrapper.setProps({ closeBlocked: true })
      expect(route.blockedNavigation()).toBe(true)
      await wrapper.setProps({ open: false })
      await nextTick()
      expect(route.blockedNavigation()).toBe(false)
    } finally { route.stop(); wrapper.unmount() }
  })
})
