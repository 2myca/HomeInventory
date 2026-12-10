import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import LocalQuantityInput from './LocalQuantityInput.vue'

describe('shared exact quantity control', () => {
  it('shows labeled editable decimal draft, explicit errors and bounded exact steps', async () => {
    const wrapper = mount(LocalQuantityInput, { props: {
      id: 'mass', label: 'Quantity', modelValue: '1.250001', basis: 'g', unit: 'g',
      max: { amount: '2.250001', unit: 'g' },
    } })
    expect(wrapper.get('label').attributes('for')).toBe('mass')
    expect(wrapper.get('label').text()).toBe('Quantity (g)')
    const input = wrapper.get('input')
    expect(input.attributes('inputmode')).toBe('decimal')
    expect(input.attributes('aria-invalid')).toBe('false')
    await wrapper.get('[aria-label="Increase Quantity"]').trigger('click')
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['2.250001'])
    await wrapper.setProps({ modelValue: '2.250001' })
    expect(wrapper.get('[aria-label="Increase Quantity"]').attributes('disabled')).toBeDefined()
    await input.setValue('0.0000001')
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['0.0000001'])
    await wrapper.setProps({ modelValue: '0.0000001' })
    expect(input.attributes('aria-invalid')).toBe('true')
    expect(input.attributes('aria-describedby')).toBe('mass-error')
    expect((input.element as HTMLInputElement).checkValidity()).toBe(false)
    await wrapper.setProps({ modelValue: '0.125' })
    expect((input.element as HTMLInputElement).checkValidity()).toBe(true)
    expect(wrapper.get('[aria-label="Decrease Quantity"]').attributes('disabled')).toBeDefined()
    await wrapper.setProps({ disabled: true })
    expect(wrapper.findAll('button').every(button => button.attributes('disabled') !== undefined)).toBe(true)
    wrapper.unmount()
  })
  it('keeps counted input whole and uses the numeric keyboard', () => {
    const wrapper = mount(LocalQuantityInput, { props: {
      id: 'count', label: 'Quantity', modelValue: '1.5', basis: 'count', unit: 'count',
    } })
    expect(wrapper.get('input').attributes('inputmode')).toBe('numeric')
    expect(wrapper.get('input').attributes('aria-invalid')).toBe('true')
    wrapper.unmount()
  })
})
