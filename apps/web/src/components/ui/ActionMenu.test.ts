import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import ActionMenu from './ActionMenu.vue'

describe('ActionMenu', () => {
  it('opens, skips disabled items, supports arrows and Home/End, and returns focus on Escape', async () => {
    const select = vi.fn()
    const wrapper = mount(ActionMenu, { attachTo: document.body, props: {
      label: 'More actions for Box 42',
      items: [
        { label: 'Edit', onSelect: select },
        { label: 'Unavailable', onSelect: select, disabled: true },
        { label: 'Delete', onSelect: select, danger: true },
      ],
    } })
    try {
      const trigger = wrapper.get<HTMLButtonElement>('[aria-haspopup="menu"]')
      trigger.element.focus()
      await trigger.trigger('keydown', { key: 'ArrowDown' })
      await nextTick()
      const items = wrapper.findAll('[role="menuitem"]')
      expect(trigger.attributes('aria-expanded')).toBe('true')
      expect(document.activeElement).toBe(items[0].element)
      expect(items[2].classes()).toContain('comb-menu-danger')
      await items[0].trigger('keydown', { key: 'ArrowDown' })
      expect(document.activeElement).toBe(items[2].element)
      await items[2].trigger('keydown', { key: 'Home' })
      expect(document.activeElement).toBe(items[0].element)
      await items[0].trigger('keydown', { key: 'End' })
      expect(document.activeElement).toBe(items[2].element)
      await items[2].trigger('keydown', { key: 'Escape' })
      await nextTick()
      expect(trigger.attributes('aria-expanded')).toBe('false')
      expect(document.activeElement).toBe(trigger.element)
      await trigger.trigger('click')
      await wrapper.get('[role="menuitem"]').trigger('click')
      expect(select).toHaveBeenCalledTimes(1)
      expect(wrapper.find('[role="menu"]').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('uses the native sheet on phones with the same actions', async () => {
    vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })))
    const select = vi.fn()
    const wrapper = mount(ActionMenu, { attachTo: document.body, props: {
      label: 'More actions', items: [{ label: 'Move', onSelect: select }],
    } })
    try {
      const trigger = wrapper.get<HTMLButtonElement>('[aria-haspopup="menu"]')
      trigger.element.focus()
      await trigger.trigger('click')
      await nextTick()
      expect(wrapper.get('dialog').element.open).toBe(true)
      await wrapper.get('[role="menuitem"]').trigger('click')
      expect(select).toHaveBeenCalledTimes(1)
      await nextTick()
      expect(wrapper.find('dialog').exists()).toBe(false)
      expect(document.activeElement).toBe(trigger.element)
    } finally { wrapper.unmount(); vi.unstubAllGlobals() }
  })
})
