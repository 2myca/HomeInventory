import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalLabelLookup from './LocalLabelLookup.vue'
import LocalLabelPreview from './LocalLabelPreview.vue'
import LocalCameraScanner from './LocalCameraScanner.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'
import { labelCode } from '../labelCode'

const session: LocalSession = {
  accountId: '018f0000-0000-7000-8000-000000000001',
  groupId: '018f0000-0000-7000-8000-000000000002',
  username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200,
}
const room: LocalInventory['Location'] = { id: '018f0000-0000-7000-8000-000000000003', groupId: session.groupId,
  version: 1, name: 'Garage', parentId: null }
const shelf: LocalInventory['Location'] = { ...room, id: '018f0000-0000-7000-8000-000000000004', name: 'Shelf', parentId: room.id }
const box: LocalInventory['Container'] = {
  id: '018f0000-0000-7000-8000-000000000005', groupId: session.groupId,
  number: 42, version: 1, label: 'Camping', description: null, locationId: shelf.id, moveStatus: null,
  containerType: null, size: null, bodyColor: null, lidColor: null, storedFor: null, qrStatus: null, contentsStatus: null,
}
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
function fixture() {
  const fetcher = vi.fn<typeof fetch>()
  const wrapper = mount(LocalLabelLookup, { props: {
    inventory: createLocalApi(fetcher).forSession(session), locations: [room],
  } })
  return { fetcher, wrapper }
}

describe('label previews and manual lookup', () => {
  it('renders a real QR and readable heading only when requested', async () => {
    const wrapper = mount(LocalLabelPreview, { props: { kind: 'container', record: box, heading: 'BOX 42', description: box.label } })
    expect(wrapper.find('svg').exists()).toBe(false)
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('svg path').attributes('d')!.length).toBeGreaterThan(100)
    expect((wrapper.get('input').element as HTMLInputElement).value).toBe(labelCode('container', box))
    expect(wrapper.text()).toContain('BOX 42')
    expect(wrapper.text()).toContain('does not print, attach or confirm')
    await wrapper.get('dialog[open] [aria-label="Close dialog"]').trigger('click')
    expect(wrapper.find('dialog[open]').exists()).toBe(false)
    expect(wrapper.find('svg').exists()).toBe(false)
    wrapper.unmount()
  })
  it('changes physical size without changing the code and handles blocked printing', async () => {
    const wrapper = mount(LocalLabelPreview, { props: { kind: 'container', record: box, heading: 'BOX 42', description: 'Long text '.repeat(100) } })
    const open = vi.spyOn(window, 'open').mockReturnValue(null)
    try {
      await wrapper.get('button').trigger('click')
      const original = wrapper.get('svg path').attributes('d')
      expect(wrapper.find('select').exists()).toBe(false)
      const size = wrapper.get('[role="group"][aria-label="Label size"]')
      await size.findAll('button').find(button => button.text() === '40 × 70mm')!.trigger('click')
      expect(size.get('[aria-pressed="true"]').text()).toBe('40 × 70mm')
      const orientation = wrapper.get('[role="group"][aria-label="Orientation"]')
      await orientation.findAll('button').find(button => button.text() === 'Portrait')!.trigger('click')
      expect(orientation.get('[aria-pressed="true"]').text()).toBe('Portrait')
      const paper = wrapper.get('.local-label-paper').element as HTMLElement
      expect(paper.style.width).toBe('40mm')
      expect(paper.style.height).toBe('70mm')
      expect(wrapper.get('svg path').attributes('d')).toBe(original)
      expect(open).not.toHaveBeenCalled()
      const preview = wrapper.get('dialog[open] [aria-label="QR label preview"]')
      await preview.findAll('button').find(button => button.text() === 'Print label')!.trigger('click')
      expect(open).toHaveBeenCalledOnce()
      expect(wrapper.get('[role="alert"]').text()).toContain('Allow pop-ups')
      expect(wrapper.emitted()).not.toHaveProperty('printed')
    } finally {
      open.mockRestore()
      wrapper.unmount()
    }
  })
  it('prints only the selected label with physical page dimensions and safe text', async () => {
    const wrapper = mount(LocalLabelPreview, { props: { kind: 'location', record: shelf, heading: '<script>Garage</script>', description: 'Shelf' } })
    const doc = document.implementation.createHTMLDocument()
    const print = vi.fn()
    const popup = { document: doc, focus: vi.fn(), print, close: vi.fn(), opener: window }
    const open = vi.spyOn(window, 'open').mockReturnValue(popup as unknown as Window)
    try {
      await wrapper.get('button').trigger('click')
      await flushPromises()
      expect(open).not.toHaveBeenCalled()
      const preview = wrapper.get('dialog[open] [aria-label="QR label preview"]')
      await preview.findAll('button').find(button => button.text() === 'Print label')!.trigger('click')
      expect(print).toHaveBeenCalledOnce()
      expect(doc.head.querySelector('style')?.textContent).toContain('size: 50mm 30mm')
      expect(doc.body.children).toHaveLength(1)
      expect(doc.body.querySelector('svg path')?.getAttribute('d')).toBe(wrapper.get('svg path').attributes('d'))
      expect(doc.body.textContent).toContain('<script>Garage</script>')
      expect(doc.body.querySelector('script, button, input')).toBeNull()
      expect(popup.opener).toBeNull()
    } finally {
      open.mockRestore()
      wrapper.unmount()
    }
  })
  it('routes a camera result through the same GET without opening or moving the box', async () => {
    const { fetcher, wrapper } = fixture()
    await wrapper.get('button').trigger('click')
    const code = labelCode('container', box)
    fetcher.mockResolvedValueOnce(json({ data: { kind: 'container', container: box }, meta: { requestId: 'fixture' } }))
    wrapper.getComponent(LocalCameraScanner).vm.$emit('code', code)
    await flushPromises()
    const request = fetcher.mock.calls[0][0] as Request
    expect(request.method).toBe('GET')
    expect(new URL(request.url).searchParams.get('code')).toBe(code)
    expect(fetcher).toHaveBeenCalledOnce()
    expect(wrapper.emitted('box')).toBeUndefined()
    expect(wrapper.text()).toContain('Open box')
    wrapper.unmount()
  })
  it('resolves a box with a scoped GET and emits open only on explicit action', async () => {
    const { fetcher, wrapper } = fixture()
    await wrapper.get('button').trigger('click')
    const code = labelCode('container', box)
    const data: LocalInventory['LabelResolution'] = { kind: 'container', container: box }
    fetcher.mockResolvedValueOnce(json({ data, meta: { requestId: 'fixture' } }))
    await wrapper.get('input').setValue(code)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const request = fetcher.mock.calls[0][0] as Request
    const url = new URL(request.url)
    expect(request.method).toBe('GET')
    expect(url.pathname).toBe('/api/boxtrack/v1/groups/' + session.groupId + '/labels/resolve')
    expect(url.searchParams.get('code')).toBe(code)
    expect(wrapper.emitted('box')).toBeUndefined()
    await wrapper.get('.local-label-result button').trigger('click')
    expect(wrapper.emitted('box')).toEqual([[box.id]])
    expect(fetcher).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
  it('still accepts typed or keyboard-scanned short product codes', async () => {
    // The camera refuses UPC-E and EAN-8 (#234); this is the way in its hint names.
    const wrapper = mount(LocalLabelLookup, { props: {
      inventory: createLocalApi(vi.fn<typeof fetch>()).forSession(session), locations: [room], searchMode: true, autoStartCamera: false, productCodes: true,
    } })
    for (const code of ['04252614', '96385074']) {
      await wrapper.get('input').setValue(code)
      await wrapper.get('form').trigger('submit')
    }
    expect(wrapper.emitted('barcode')).toEqual([['04252614'], ['96385074']])
    wrapper.unmount()
  })
  it('resolves a shelf breadcrumb without a box action and rejects external URLs without fetch', async () => {
    const { fetcher, wrapper } = fixture()
    await wrapper.get('button').trigger('click')
    await wrapper.get('input').setValue('https://legacy.invalid/?box=42')
    await wrapper.get('form').trigger('submit')
    expect(fetcher).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Not a Comb label. Scan a box or place label.')
    const data: LocalInventory['LabelResolution'] = { kind: 'location', location: shelf }
    fetcher.mockResolvedValueOnce(json({ data, meta: { requestId: 'fixture' } }))
    await wrapper.get('input').setValue(labelCode('location', shelf))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Garage / Shelf')
    expect(wrapper.find('.local-label-result button').exists()).toBe(false)
    expect(wrapper.emitted('box')).toBeUndefined()
    wrapper.unmount()
  })
  it('clears old results on denied lookup and emits expiry on 401', async () => {
    const { fetcher, wrapper } = fixture()
    await wrapper.get('button').trigger('click')
    await wrapper.get('input').setValue(labelCode('container', box))
    fetcher.mockResolvedValueOnce(json({ code: 'NOT_FOUND', message: 'Not found' }, 404))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Label not found. Try another.')
    expect(wrapper.find('.local-label-result').exists()).toBe(false)
    fetcher.mockResolvedValueOnce(json({ code: 'UNAUTHORIZED', message: 'Sign in' }, 401))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('expired')).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('scanner dialog layout', () => {
  it.each([700, 701])('shows the right entry controls at %dpx', async width => {
    const original = Object.getOwnPropertyDescriptor(window, 'innerWidth')!
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: width })
    const wrapper = mount(LocalLabelLookup, { attachTo: document.body, props: {
      inventory: createLocalApi(vi.fn<typeof fetch>()).forSession(session), locations: [room],
      searchMode: true, hideClose: true, autoStartCamera: false, productCodes: true,
    } })
    try {
      const scanner = () => wrapper.getComponent(LocalCameraScanner)
      expect(scanner().props('autoStart')).toBe(false)
      expect(scanner().props('phoneLayout')).toBe(width <= 700)
      if (width <= 700) {
        expect(wrapper.find('form').exists()).toBe(false)
        expect(wrapper.get('.local-camera-scanner').element.nextElementSibling?.textContent).toBe('Type a code instead')
        await wrapper.get('.scanner-mode-action').trigger('click')
        expect(scannerExists()).toBe(false)
        expect(document.activeElement).toBe(wrapper.get('input').element)
        await wrapper.get('input').setValue('04252614')
        await wrapper.get('form').trigger('submit')
        expect(wrapper.emitted('barcode')).toEqual([['04252614']])
        await wrapper.get('.scanner-mode-action').trigger('click')
        expect(scanner().props('autoStart')).toBe(true)
        expect(scanner().props('phoneLayout')).toBe(true)
        expect(wrapper.find('form').exists()).toBe(false)
        await flushPromises()
        expect(wrapper.get('.local-camera-scanner').element.contains(document.activeElement)).toBe(true)
      } else {
        expect(wrapper.get('form').element.nextElementSibling).toBe(scanner().element)
        expect(wrapper.find('.scanner-mode-action').exists()).toBe(false)
      }
    } finally {
      wrapper.unmount()
      Object.defineProperty(window, 'innerWidth', original)
    }
    function scannerExists() { return wrapper.findComponent(LocalCameraScanner).exists() }
  })

  it('keeps inline label lookup unchanged on phone', async () => {
    const original = Object.getOwnPropertyDescriptor(window, 'innerWidth')!
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 })
    const { wrapper } = fixture()
    try {
      await wrapper.get('button').trigger('click')
      expect(wrapper.find('form').exists()).toBe(true)
      expect(wrapper.getComponent(LocalCameraScanner).props('phoneLayout')).toBe(false)
      expect(wrapper.find('.scanner-mode-action').exists()).toBe(false)
    } finally {
      wrapper.unmount()
      Object.defineProperty(window, 'innerWidth', original)
    }
  })
})
