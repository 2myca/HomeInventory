import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalQuickPack from './LocalQuickPack.vue'
import LocalCameraScanner from './LocalCameraScanner.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'
import { labelCode } from '../labelCode'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const box: LocalInventory['Container'] = {
  id: id(3), groupId: session.groupId, number: 42, version: 1, label: 'Destination', description: null,
  locationId: null, moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null,
  storedFor: null, qrStatus: null, contentsStatus: null,
}
const sourceBox = { ...box, id: id(4), number: 17, label: 'Source' }
const item: LocalInventory['CatalogueItem'] = { id: id(5), groupId: session.groupId, version: 1, name: 'Cable', upc: '000123', category: null }
const duplicate = { ...item, id: id(6), name: 'Other cable' }
const unrelated = { ...item, id: id(7), name: 'Unrelated', upc: '1000123' }
const placement: LocalInventory['Placement'] = { id: id(8), groupId: session.groupId, version: 7, itemId: item.id,
  containerId: sourceBox.id, locationId: null, locationNote: null, quantity: 5, notes: null }
const match: LocalInventory['SearchMatch'] = { item, placement, container: sourceBox, effectiveLocationId: null }
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
function fixture(barcodeMatches = [item]) {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const url = new URL(req.url)
    const page = (data: unknown[]) => json({ data, meta: { requestId: 'fixture', page: 1, pageSize: 16, totalCount: data.length } })
    const envelope = (data: unknown) => json({ data, meta: { requestId: 'fixture' } })
    if (url.pathname.endsWith('/labels/resolve')) return envelope({ kind: 'container', container: url.searchParams.get('code') === labelCode('container', box) ? box : sourceBox })
    if (url.pathname.endsWith('/catalogue-items/by-barcode')) return page(url.searchParams.get('q') === '000123' ? barcodeMatches : [])
    if (url.pathname.endsWith('/catalogue-items')) return page([item, unrelated])
    if (url.pathname.endsWith('/containers/' + sourceBox.id + '/stock')) return page([match])
    if (url.pathname.endsWith('/additions')) return page([])
    if (url.pathname.endsWith('/transfer') && req.method === 'POST') return envelope(placement)
    throw new Error('Unexpected request: ' + url.pathname)
  })
  const wrapper = mount(LocalQuickPack, { props: { box, sessionId: id(9), locations: [], finishing: false, packingError: '',
    inventory: createLocalApi(fetcher).forSession(session) }, global: { stubs: { LocalCameraScanner: true } } })
  const requests = () => fetcher.mock.calls.map(([request]) => request as Request)
  const scan = async (code: string) => {
    await wrapper.get('[aria-label="Scan item or box code"]').trigger('click')
    await wrapper.get('#selector-code').setValue(code)
    await wrapper.get('form:has(#selector-code)').trigger('submit')
    await flushPromises()
  }
  return { wrapper, requests, scan }
}

describe('packing scan selection', () => {
  it('uses an exact numeric lookup and selects one match without creating stock', async () => {
    const f = fixture()
    await flushPromises()
    await f.scan('000123')
    expect((f.wrapper.get('#movement-item').element as HTMLInputElement).value).toBe('Cable')
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeUndefined()
    expect(f.requests().some(req => new URL(req.url).pathname.endsWith('/catalogue-items/by-barcode') &&
      new URL(req.url).searchParams.get('q') === '000123')).toBe(true)
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
  it('keeps duplicate exact matches selectable and prefills an unknown barcode only on explicit creation', async () => {
    const f = fixture([item, duplicate])
    await flushPromises()
    await f.scan('000123')
    expect(f.wrapper.findAll('[role=option]')).toHaveLength(2)
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeDefined()
    await f.wrapper.findAll('[role=option]')[1]!.trigger('click')
    expect((f.wrapper.get('#movement-item').element as HTMLInputElement).value).toBe('Other cable')
    await f.scan('000999')
    await f.wrapper.findAll('button').find(button => button.text().startsWith('+ New item'))!.trigger('click')
    expect((f.wrapper.get('#pack-create-upc').element as HTMLInputElement).value).toBe('000999')
    expect((f.wrapper.get('#pack-create-name').element as HTMLInputElement).value).toBe('')
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
  it('scopes a scanned source box to actual stock, never selects a unit implicitly', async () => {
    const f = fixture()
    await flushPromises()
    await f.wrapper.findAll('button').find(button => button.text() === 'Move existing stock')!.trigger('click')
    await f.scan(labelCode('container', box))
    expect(f.wrapper.text()).toContain('Choose a different box')
    await f.wrapper.get('#selector-code').setValue(labelCode('container', sourceBox))
    await f.wrapper.get('form:has(#selector-code)').trigger('submit')
    await flushPromises()
    expect(f.wrapper.get('[aria-label="Stock box filter"]').text()).toContain('Box 17')
    expect(f.wrapper.find('#movement-item').exists()).toBe(false)
    expect(f.wrapper.findAll('input[name="quick-pack-source"]')).toHaveLength(1)
    expect(f.wrapper.text()).toContain('Cable · Box 17')
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeDefined()
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    await f.wrapper.get('input[name="quick-pack-source"]').setValue(true)
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeUndefined()
    await f.wrapper.findAll('button').find(button => button.text() === 'Clear box filter')!.trigger('click')
    await flushPromises()
    expect(f.wrapper.find('#movement-item').exists()).toBe(true)
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeDefined()
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
  it('routes decoded QR values through the same authorized selection', async () => {
    const f = fixture()
    await flushPromises()
    await f.wrapper.findAll('button').find(button => button.text() === 'Move existing stock')!.trigger('click')
    await f.wrapper.get('[aria-label="Scan item or box code"]').trigger('click')
    f.wrapper.getComponent(LocalCameraScanner).vm.$emit('code', labelCode('container', sourceBox))
    await flushPromises()
    expect(f.wrapper.get('[aria-label="Stock box filter"]').text()).toContain('Box 17')
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
})
