import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import LocalLabelPreview from './LocalLabelPreview.vue'

const record = {
  groupId: '018f0000-0000-7000-8000-000000000001',
  id: '018f0000-0000-7000-8000-000000000002',
}

describe('contextual QR print preview', () => {
  afterEach(() => vi.restoreAllMocks())
  it('opens preview without printing and prints only the selected label after explicit confirmation', async () => {
    const doc = document.implementation.createHTMLDocument('')
    const print = vi.fn()
    const target = { document: doc, opener: window, focus: vi.fn(), print, close: vi.fn() }
    const popup = vi.spyOn(window, 'open').mockReturnValue(target as unknown as Window)
    const wrapper = mount(LocalLabelPreview, { props: { kind: 'container', record, heading: 'BOX 42', description: '<script>literal text</script>' } })
    await wrapper.get('button').trigger('click')
    await flushPromises()
    const modal = wrapper.get('dialog[open]')
    expect(modal.text()).toContain('Print QR label')
    expect(modal.find('svg[aria-label="Comb QR code"]').exists()).toBe(true)
    expect(popup).not.toHaveBeenCalled()
    expect(modal.find('select').exists()).toBe(false)
    const size = modal.get('[role="group"][aria-label="Label size"]')
    expect(size.get('[aria-pressed="true"]').text()).toBe('50 × 30 mm')
    await size.findAll('button').find(button => button.text() === '40 × 60 mm')!.trigger('click')
    expect(size.get('[aria-pressed="true"]').text()).toBe('40 × 60 mm')
    const orientation = modal.get('[role="group"][aria-label="Orientation"]')
    await orientation.findAll('button').find(button => button.text() === 'Portrait')!.trigger('click')
    expect(orientation.get('[aria-pressed="true"]').text()).toBe('Portrait')
    expect(popup).not.toHaveBeenCalled()
    expect(modal.get('.local-label-paper').attributes('style')).toContain('width: 40mm')
    expect(modal.get('.local-label-paper').attributes('style')).toContain('height: 60mm')
    await modal.findAll('button').find(button => button.text() === 'Print label')!.trigger('click')
    expect(print).toHaveBeenCalledTimes(1)
    expect(doc.body.children).toHaveLength(1)
    expect(doc.body.firstElementChild?.className).toBe('local-label-paper')
    expect(doc.body.textContent).toContain('<script>literal text</script>')
    expect(doc.body.querySelector('script')).toBeNull()
    expect(doc.head.querySelector('style')?.textContent).toContain('@page { size: 40mm 60mm; margin: 0; }')
    expect(target.opener).toBeNull()
    await modal.trigger('cancel')
    expect(wrapper.find('dialog').exists()).toBe(false)
    wrapper.unmount()
  })
  it('keeps the preview available when the browser blocks the print popup', async () => {
    vi.spyOn(window, 'open').mockReturnValue(null)
    const wrapper = mount(LocalLabelPreview, { props: { kind: 'location', record, heading: 'Garage' } })
    await wrapper.get('button').trigger('click')
    await flushPromises()
    const modal = wrapper.get('dialog[open]')
    await modal.findAll('button').find(button => button.text() === 'Print label')!.trigger('click')
    expect(modal.get('[role="alert"]').text()).toContain('Allow pop-ups')
    expect(wrapper.find('dialog[open]').exists()).toBe(true)
    wrapper.unmount()
  })
})
