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

it('opts in only the scanner dialog and restores focus on dismissal', async () => {
  const opener = document.createElement('button')
  document.body.append(opener)
  opener.focus()
  const wrapper = mount(LocalModal, { attachTo: document.body, props: {
    title: 'Scan QR or product barcode', fullscreenOnPhone: true,
  }, slots: { default: '<button>Camera</button>' } })
  try {
    expect(wrapper.get('dialog').classes()).toContain('local-modal--fullscreen-on-phone')
    expect(wrapper.get('.local-modal-content').text()).toBe('Camera')
    expect(document.activeElement).toBe(wrapper.get('[aria-label="Close dialog"]').element)
    await wrapper.get('[aria-label="Close dialog"]').trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
  } finally {
    wrapper.unmount()
    expect(document.activeElement).toBe(opener)
    opener.remove()
  }
  const ordinary = mount(LocalModal, { props: { title: 'Edit box' } })
  expect(ordinary.get('dialog').classes()).not.toContain('local-modal--fullscreen-on-phone')
  expect(ordinary.find('.local-modal-content').exists()).toBe(false)
  ordinary.unmount()
})
