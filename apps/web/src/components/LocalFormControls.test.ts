import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import LocalRecordPicker from './LocalRecordPicker.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'

describe('shared form controls', () => {
  it('filters through the same editable input and directly selects by keyboard', async () => {
    const wrapper = mount(LocalRecordPicker, { props: { id: 'item', label: 'Item', query: '', options: [{ id: 'a', label: 'Cable', detail: '000123' }] } })
    const input = wrapper.get('input[role=combobox]')
    expect(wrapper.find('select').exists()).toBe(false)
    await input.setValue('000123')
    expect(wrapper.emitted('query')).toEqual([['000123']])
    await input.trigger('keydown', { key: 'ArrowDown' })
    expect(input.attributes('aria-activedescendant')).toBe(wrapper.get('[role=option]').attributes('id'))
    await input.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('choose')).toEqual([['a']])
    expect(input.attributes('aria-expanded')).toBe('false')
    await input.trigger('focus')
    await input.trigger('keydown', { key: 'Escape' })
    expect(input.attributes('aria-expanded')).toBe('false')
    wrapper.unmount()
  })

  it('uses explicit pressed button choices and preserves empty unknown separately from known values', async () => {
    const wrapper = mount(LocalChoiceButtons, { props: { label: 'Contents knowledge', modelValue: '', options: [
      { value: '', label: 'Not assessed' }, { value: 'unknown', label: 'Unknown' }, { value: 'partial', label: 'Partially itemized' },
    ] } })
    expect(wrapper.get('[aria-pressed="true"]').text()).toBe('Not assessed')
    expect(wrapper.findAll('button').every(button => button.attributes('type') === 'button')).toBe(true)
    await wrapper.findAll('button')[1]!.trigger('click')
    expect(wrapper.emitted('update:modelValue')).toEqual([['unknown']])
    await wrapper.setProps({ modelValue: 'unknown' })
    expect(wrapper.get('[aria-pressed="true"]').text()).toBe('Unknown')
    await wrapper.findAll('button')[0]!.trigger('click')
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual([''])
    await wrapper.setProps({ disabled: true })
    expect(wrapper.findAll('button').every(button => button.attributes('disabled') !== undefined)).toBe(true)
    wrapper.unmount()
  })

  it('steps within bounds and retains editable optional number values', async () => {
    const wrapper = mount(LocalNumberStepper, { props: { id: 'count', label: 'quantity', modelValue: '1', max: 9, digits: 2 } })
    expect(wrapper.get('[aria-label="Decrease quantity"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[aria-label="Increase quantity"]').trigger('click')
    expect(wrapper.emitted('update:modelValue')).toEqual([['2']])
    await wrapper.setProps({ modelValue: '9' })
    expect(wrapper.get('[aria-label="Increase quantity"]').attributes('disabled')).toBeDefined()
    await wrapper.get('input').setValue('7')
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['7'])
    await wrapper.setProps({ modelValue: '', optional: true })
    expect(wrapper.get('input').attributes('required')).toBeUndefined()
    wrapper.unmount()
  })
})
