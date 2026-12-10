import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalQuickPack from './LocalQuickPack.vue'
import LocalPackingItemCreate from './LocalPackingItemCreate.vue'
import { createCandidateV2Api, type LocalInventory as V2 } from '../generated/candidate-local-api'
import type { LocalSession } from '../localApi'
import { labelCode } from '../labelCode'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const box: V2['Container'] = {
  id: id(3), groupId: session.groupId, number: 42, version: 1, label: 'Destination', description: null,
  locationId: null, moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null,
  storedFor: null, qrStatus: null, contentsStatus: null,
}
const sourceBox = { ...box, id: id(4), number: 17, label: 'Source' }
const item: V2['CatalogueItem'] = { id: id(5), groupId: session.groupId, version: 1,
  name: 'Flour', upc: '000123', category: null, quantityUnit: 'g' }
const placement: V2['Placement'] = { id: id(8), groupId: session.groupId, version: 7,
  itemId: item.id, containerId: sourceBox.id, locationId: null, locationNote: null,
  quantity: { amount: '0.125001', unit: 'g' }, notes: null }
const match: V2['SearchMatch'] = { item, placement, container: sourceBox, effectiveLocationId: null }
const history: V2['PackingAddition'] = { id: id(10), kind: 'transfer', itemId: item.id,
  itemName: item.name, quantity: placement.quantity, occurredAt: '2026-12-10T00:00:00Z', undoneAt: null }
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), {
  status, headers: { 'Content-Type': 'application/json' },
})
const envelope = (data: unknown) => json({ data, meta: { requestId: 'fixture' } })
const page = (data: unknown[]) => json({ data, meta: { requestId: 'fixture', page: 1, pageSize: 16, totalCount: data.length } })

function fixture(stock = match, uncertain = false) {
  const writes: { url: string; key: string | null; version: string | null; body: unknown }[] = []
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const url = new URL(req.url)
    if (req.method === 'POST') {
      writes.push({ url: url.pathname, key: req.headers.get('Idempotency-Key'),
        version: req.headers.get('If-Match'), body: await req.json() })
      if (uncertain && writes.length === 1) throw new TypeError('connection dropped')
      return envelope(placement)
    }
    if (url.pathname.endsWith('/labels/resolve')) return envelope({ kind: 'container', container: sourceBox })
    if (url.pathname.endsWith('/catalogue-items/by-barcode')) return page([item])
    if (url.pathname.endsWith('/catalogue-items')) return page([item])
    if (url.pathname.endsWith('/stock') || url.pathname.endsWith('/placements')) return page([stock])
    if (url.pathname.endsWith('/additions')) return page([history])
    throw new Error('Unexpected path ' + url.pathname)
  })
  const wrapper = mount(LocalQuickPack, { props: { box, sessionId: id(9), locations: [], finishing: false, packingError: '',
    inventory: createCandidateV2Api(fetcher).forSession(session) }, global: { stubs: { LocalCameraScanner: true } } })
  const scan = async (code: string) => {
    await wrapper.get('[aria-label="Scan item or box code"]').trigger('click')
    await wrapper.get('#selector-code').setValue(code)
    await wrapper.get('form:has(#selector-code)').trigger('submit')
    await flushPromises()
  }
  return { wrapper, fetcher, writes, scan }
}

describe('candidate measured packing uses existing controls and receipt flow', () => {
  it('normalizes an explicit metric entry and retries the exact same request', async () => {
    const f = fixture(match, true)
    await flushPromises()
    await f.scan('000123')
    expect(f.wrapper.get('#movement-quantity').attributes('inputmode')).toBe('decimal')
    await f.wrapper.get('#movement-quantity').setValue('250.125')
    await f.wrapper.get('[aria-label="Entry unit"]').findAll('button').find(b => b.text() === 'kg')!.trigger('click')
    expect((f.wrapper.get('#movement-quantity').element as HTMLInputElement).value).toBe('0.250125')
    await f.wrapper.get('.quick-pack-stock-form').trigger('submit')
    await flushPromises()
    expect(f.writes).toHaveLength(1)
    expect(f.writes[0]!.body).toEqual({ itemId: item.id, quantity: { amount: '250.125000', unit: 'g' },
      notes: null, packingSessionId: id(9) })
    expect(f.writes[0]!.url).toContain('/api/boxtrack/v2/')
    await f.wrapper.findAll('button').find(b => b.text() === 'Retry same request')!.trigger('click')
    await flushPromises()
    expect(f.writes[1]).toEqual(f.writes[0])
    expect(f.wrapper.text()).toContain('250.125 g')
    f.wrapper.unmount()
  })
  it('selects a fractional source below one canonical unit, rejects excess, and retains source version', async () => {
    const f = fixture()
    await flushPromises()
    await f.wrapper.findAll('button').find(b => b.text() === 'Move existing stock')!.trigger('click')
    await f.scan(labelCode('container', sourceBox))
    await f.wrapper.get('[role="listbox"][aria-label="Choose where to move from"]').get('[role="option"]').trigger('click')
    expect((f.wrapper.get('#movement-quantity').element as HTMLInputElement).value).toBe('0.125001')
    expect(f.wrapper.text()).toContain('0.125001 g available')
    await f.wrapper.get('#movement-quantity').setValue('0.125002')
    await f.wrapper.get('.quick-pack-stock-form').trigger('submit')
    await flushPromises()
    expect(f.writes).toHaveLength(0)
    await f.wrapper.get('#movement-quantity').setValue('0.000001')
    await f.wrapper.get('.quick-pack-stock-form').trigger('submit')
    await flushPromises()
    expect(f.writes[0]!.version).toBe('"7"')
    expect(f.writes[0]!.body).toEqual({ quantity: { amount: '0.000001', unit: 'g' },
      containerId: box.id, packingSessionId: id(9) })
    expect(f.wrapper.text()).toContain('0.125001 g')
    await f.wrapper.get('[aria-label="Undo 0.125001 g · Flour"]').trigger('click')
    await f.wrapper.findAll('button').find(b => b.text() === 'Confirm undo')!.trigger('click')
    await flushPromises()
    expect(f.writes[1]!.url).toContain('/packing-additions/' + history.id + '/undo')
    expect(f.writes[1]!.body).toEqual({ packingSessionId: id(9) })
    f.wrapper.unmount()
  })
  it('rejects mismatched source measurement basis before selection', async () => {
    const f = fixture({ ...match, placement: { ...placement, quantity: { amount: '0.125001', unit: 'mL' } } })
    await flushPromises()
    await f.wrapper.findAll('button').find(b => b.text() === 'Move existing stock')!.trigger('click')
    await f.scan(labelCode('container', sourceBox))
    expect(f.wrapper.text()).toContain('Recorded stock could not be loaded')
    expect(f.wrapper.find('[role="option"]').exists()).toBe(false)
    expect(f.writes).toHaveLength(0)
    f.wrapper.unmount()
  })
  it('creates a definition only with explicit immutable basis and unchanged barcode', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(envelope(item))
    const wrapper = mount(LocalPackingItemCreate, { props: { initialName: item.name,
      initialUpc: item.upc!, lockUpc: true, inventory: createCandidateV2Api(fetcher).forSession(session) } })
    expect(wrapper.get('[aria-label="Inventory measurement"]').get('[aria-pressed="true"]').text()).toBe('Count')
    await wrapper.get('[aria-label="Inventory measurement"]').findAll('button').find(b => b.text() === 'Mass')!.trigger('click')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const req = fetcher.mock.calls[0]![0] as Request
    expect(new URL(req.url).pathname).toContain('/api/boxtrack/v2/')
    expect(await req.json()).toEqual({ name: item.name, upc: item.upc, category: null, quantityUnit: 'g' })
    expect(wrapper.emitted('created')).toEqual([[item]])
    expect(fetcher).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})
