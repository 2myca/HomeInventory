import { mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import SelectField from './SelectField.vue'

describe('SelectField', () => {
  it('preserves the native select, option values, label, validation, change event and focus', async () => {
    const changed = vi.fn()
    const wrapper = mount(SelectField, {
      attachTo: document.body,
      attrs: { id: 'currency', name: 'currency', value: 'CAD', required: true, 'aria-describedby': 'hint', onChange: changed },
      slots: { default: '<option value="CAD">CAD</option><option value="USD">USD</option>' },
    })
    try {
      const select = wrapper.get('select')
      expect(select.element.value).toBe('CAD')
      expect(select.attributes('id')).toBe('currency')
      expect(select.attributes('name')).toBe('currency')
      expect(select.element.required).toBe(true)
      expect(select.attributes('aria-describedby')).toBe('hint')
      expect(select.classes()).toContain('select-field')
      await select.setValue('USD')
      expect(changed).toHaveBeenCalledTimes(1)
      expect((changed.mock.calls[0]![0] as Event).target).toBe(select.element)
      wrapper.vm.focus()
      expect(document.activeElement).toBe(select.element)
    } finally { wrapper.unmount() }
  })
})
