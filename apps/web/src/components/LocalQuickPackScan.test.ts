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
function fixture(barcodeMatches = [item], stockPages: LocalInventory['SearchMatch'][][] = [[match]]) {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const url = new URL(req.url)
    const page = (data: unknown[]) => json({ data, meta: { requestId: 'fixture', page: 1, pageSize: 16, totalCount: data.length } })
    const envelope = (data: unknown) => json({ data, meta: { requestId: 'fixture' } })
    if (url.pathname.endsWith('/labels/resolve')) return envelope({ kind: 'container', container: url.searchParams.get('code') === labelCode('container', box) ? box : sourceBox })
    if (url.pathname.endsWith('/catalogue-items/by-barcode')) return page(url.searchParams.get('q') === '000123' ? barcodeMatches : [])
    if (url.pathname.endsWith('/catalogue-items')) return page([item, unrelated])
    if (url.pathname.endsWith('/containers/' + sourceBox.id + '/stock')) {
      const number = Number(url.searchParams.get('page') || 1)
      return json({ data: stockPages[number - 1] ?? [], meta: { requestId: 'fixture', page: number, pageSize: 16, totalCount: (stockPages.length - 1) * 16 + (stockPages.at(-1)?.length ?? 0) } })
    }
    if (url.pathname.endsWith('/catalogue-items/' + item.id + '/placements')) return page([match])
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
  return { wrapper, requests, scan, fetcher }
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
    expect(f.wrapper.get('#quick-pack-source').attributes('role')).toBe('combobox')
    expect(f.wrapper.get('[role="listbox"][aria-label="Choose where to move from"]').findAll('[role="option"]')).toHaveLength(1)
    expect(f.wrapper.text()).toContain('Cable · Box 17')
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeDefined()
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    await f.wrapper.get('#quick-pack-source').trigger('focus')
    await f.wrapper.get('[role="listbox"][aria-label="Choose where to move from"] [role="option"]').trigger('click')
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeUndefined()
    await f.wrapper.findAll('button').find(button => button.text() === 'Clear box filter')!.trigger('click')
    await flushPromises()
    expect(f.wrapper.find('#movement-item').exists()).toBe(true)
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeDefined()
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
  it('searches scoped source pages beyond the first batch and selects the exact placement version', async () => {
    const target = { ...match, item: { ...item, name: 'Tent peg', upc: '000987' },
      placement: { ...placement, id: id(19), version: 11, quantity: 2 } }
    const f = fixture([item], [[match], [match], [match], [match], [target]])
    await flushPromises()
    await f.wrapper.findAll('button').find(button => button.text() === 'Move existing stock')!.trigger('click')
    await f.scan(labelCode('container', sourceBox))
    const picker = () => f.wrapper.get('[role="listbox"][aria-label="Choose where to move from"]')
    await f.wrapper.get('#quick-pack-source').setValue('Tent peg')
    await f.wrapper.get('#quick-pack-source').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(picker().findAll('[role="option"]')).toHaveLength(0)
    expect(f.wrapper.text()).toContain('No matching movable stock on these source pages.')
    expect(f.wrapper.text()).toContain('Source pages 1–4 of 5')
    await f.wrapper.get('[aria-label="Stock sources pages"]').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(picker().text()).toContain('Tent peg')
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    await f.wrapper.get('#quick-pack-source').trigger('keydown', { key: 'ArrowDown' })
    await f.wrapper.get('#quick-pack-source').trigger('keydown', { key: 'Enter' })
    expect((f.wrapper.get('#quick-pack-source').element as HTMLInputElement).value).toContain('Tent peg')
    await f.wrapper.get('#movement-quantity').setValue('2')
    await f.wrapper.get('.quick-pack-stock-form').trigger('submit')
    await flushPromises()
    const write = f.requests().find(req => req.method === 'POST')!
    expect(new URL(write.url).pathname.endsWith('/placements/' + target.placement.id + '/transfer')).toBe(true)
    expect(write.headers.get('If-Match')).toBe('"11"')
    expect(write.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await write.json()).toEqual({ quantity: 2, containerId: box.id, packingSessionId: id(9) })
    f.wrapper.unmount()
  })

  it('keeps a scanned product barcode inside the selected source box and never auto-selects stock', async () => {
    const target = { ...match, item: { ...item, upc: '000987', name: 'Peg' },
      placement: { ...placement, id: id(19) } }
    const f = fixture([item], [[match, target]])
    await flushPromises()
    await f.wrapper.findAll('button').find(button => button.text() === 'Move existing stock')!.trigger('click')
    await f.scan(labelCode('container', sourceBox))
    await f.scan('000987')
    expect(f.wrapper.get('[aria-label="Stock box filter"]').text()).toContain('Box 17')
    expect(f.wrapper.text()).toContain('Exact barcode in this box: 000987')
    expect(f.wrapper.get('[role="listbox"][aria-label="Choose where to move from"]').findAll('[role="option"]')).toHaveLength(1)
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeDefined()
    expect(f.requests().some(req => new URL(req.url).pathname.endsWith('/catalogue-items/by-barcode'))).toBe(false)
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })

  it('rejects foreign stock and invalidates the selected placement on search edit', async () => {
    const f = fixture()
    await flushPromises()
    await f.wrapper.findAll('button').find(button => button.text() === 'Move existing stock')!.trigger('click')
    await f.scan(labelCode('container', sourceBox))
    await f.wrapper.get('[role="listbox"][aria-label="Choose where to move from"] [role="option"]').trigger('click')
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeUndefined()
    f.fetcher.mockResolvedValueOnce(json({ data: [{ ...match, placement: { ...placement, groupId: id(99) } }], meta: { requestId: 'fixture', page: 1, pageSize: 16, totalCount: 1 } }))
    await f.wrapper.get('#quick-pack-source').setValue('Cable')
    await f.wrapper.get('#quick-pack-source').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(f.wrapper.text()).toContain('Recorded stock could not be loaded.')
    expect(f.wrapper.get('.quick-pack-stock-form button[type=submit]').attributes('disabled')).toBeDefined()
    await f.wrapper.get('.quick-pack-stock-form').trigger('submit')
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
