import { mount } from '@vue/test-utils'
import { h, nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import LocalModal from './LocalModal.vue'
import BottomSheet from './ui/BottomSheet.vue'

describe('contextual modal close guard', () => {
  it('blocks Escape and close button while saving or unresolved, then permits dismissal', async () => {
    const wrapper = mount(LocalModal, { props: { title: 'Move box', closeBlocked: true } })
    await nextTick()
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
    await nextTick()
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
  await nextTick()
  expect(ordinary.get('dialog').element.open).toBe(true)
  expect(ordinary.get('dialog').classes()).not.toContain('local-modal--fullscreen-on-phone')
  expect(ordinary.find('.local-modal-content').exists()).toBe(false)
  ordinary.unmount()
})

// jsdom has no native modal top layer; record actual showModal calls instead.
function recordModalOpens() {
  const prototype = HTMLDialogElement.prototype
  const original = Object.getOwnPropertyDescriptor(prototype, 'showModal')
  const order: string[] = []
  const showModal = vi.fn(function (this: HTMLDialogElement) {
    order.push(this.querySelector('h2')!.textContent!)
    this.setAttribute('open', '')
  })
  Object.defineProperty(prototype, 'showModal', { configurable: true, value: showModal })
  return { order, showModal, restore() {
    if (original) Object.defineProperty(prototype, 'showModal', original)
    else Reflect.deleteProperty(prototype, 'showModal')
  } }
}

it('opens an initially-open sheet before its initially mounted modal', async () => {
  const mock = recordModalOpens()
  const wrapper = mount(BottomSheet, { props: { open: true, title: 'Add item' },
    slots: { default: () => h(LocalModal, { title: 'Scan or enter code' }) } })
  try {
    expect(mock.order).toEqual(['Add item'])
    await nextTick()
    expect(mock.order).toEqual(['Add item', 'Scan or enter code'])
    expect(wrapper.findAll('dialog[open]')).toHaveLength(2)
  } finally {
    wrapper.unmount()
    mock.restore()
  }
})

it('does not open a modal that unmounts before the deferred open', async () => {
  const mock = recordModalOpens()
  const wrapper = mount(LocalModal, { props: { title: 'Scan or enter code' } })
  const node = wrapper.get('dialog').element
  try {
    wrapper.unmount()
    await nextTick()
    expect(mock.showModal).not.toHaveBeenCalled()
    expect(node.open).toBe(false)
  } finally {
    mock.restore()
  }
})

it('only closes on a complete outside click when the modal opts in', async () => {
  const wrapper = mount(LocalModal, { props: { title: 'Edit purchase', closeOnBackdrop: true } })
  try {
    await nextTick()
    const dialog = wrapper.get('dialog')
    vi.spyOn(dialog.element, 'getBoundingClientRect').mockReturnValue({
      x: 20, y: 20, top: 20, left: 20, bottom: 100, right: 100, width: 80, height: 80, toJSON: () => ({}),
    })
    await dialog.trigger('pointerdown', { clientX: 25, clientY: 25 })
    await dialog.trigger('click', { clientX: 5, clientY: 5 })
    expect(wrapper.emitted('close')).toBeUndefined()
    await dialog.trigger('pointerdown', { clientX: 5, clientY: 5 })
    await dialog.trigger('click', { clientX: 25, clientY: 25 })
    expect(wrapper.emitted('close')).toBeUndefined()
    await dialog.trigger('pointerdown', { clientX: 5, clientY: 5 })
    await dialog.trigger('click', { clientX: 5, clientY: 5 })
    expect(wrapper.emitted('close')).toHaveLength(1)
    await wrapper.setProps({ closeBlocked: true })
    await dialog.trigger('pointerdown', { clientX: 5, clientY: 5 })
    await dialog.trigger('click', { clientX: 5, clientY: 5 })
    expect(wrapper.emitted('close')).toHaveLength(1)
    await wrapper.setProps({ closeBlocked: false, closeOnBackdrop: false })
    await dialog.trigger('pointerdown', { clientX: 5, clientY: 5 })
    await dialog.trigger('click', { clientX: 5, clientY: 5 })
    expect(wrapper.emitted('close')).toHaveLength(1)
  } finally { wrapper.unmount() }
})
