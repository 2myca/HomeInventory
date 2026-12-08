import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import LocalModal from './LocalModal.vue'

describe('contextual modal close guard', () => {
  it('blocks Escape and close button while saving or unresolved, then permits dismissal', async () => {
    const wrapper = mount(LocalModal, { props: { title: 'Move box', closeBlocked: true } })
    expect(wrapper.get('dialog').attributes('open')).toBeDefined()
    expect(wrapper.get('[aria-label="Close dialog"]').attributes('disabled')).toBeDefined()
    await wrapper.get('dialog').trigger('cancel')
    expect(wrapper.emitted('close')).toBeUndefined()
    await wrapper.setProps({ closeBlocked: false })
    await wrapper.get('dialog').trigger('cancel')
    expect(wrapper.emitted('close')).toHaveLength(1)
    await wrapper.get('[aria-label="Close dialog"]').trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(2)
    wrapper.unmount()
  })
})
