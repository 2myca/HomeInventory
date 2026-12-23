import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalMovementForm from './LocalMovementForm.vue'
import LocalStockDetails from './LocalStockDetails.vue'
import { createCandidateV2Api, type LocalInventory as V2 } from '../generated/candidate-local-api'
import type { LocalSession } from '../localApi'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const location: V2['Location'] = { id: id(3), groupId: session.groupId, version: 1, name: 'Shelf', parentId: null }
const box: V2['Container'] = {
  id: id(4), groupId: session.groupId, number: 10, version: 1, label: 'Flour', description: null,
  locationId: location.id, moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null,
  storedFor: null, qrStatus: null, contentsStatus: null,
}
const item: V2['CatalogueItem'] = { id: id(5), groupId: session.groupId, version: 1,
  name: 'Flour', upc: '000123', category: null, quantityUnit: 'g' }
const placement: V2['Placement'] = { id: id(6), groupId: session.groupId, version: 7,
  itemId: item.id, containerId: box.id, locationId: null, locationNote: null, notes: null,
  quantity: { amount: '1000.125001', unit: 'g' } }
const lot: V2['StockLot'] = { id: id(7), version: 2, batchCode: 'FLOUR', producedOn: '2026-12-01', expiresOn: '2027-06-01' }
const state: V2['StockDetailsState'] = { placementId: placement.id, itemId: item.id, version: 7,
  quantity: placement.quantity, assetId: null, lot, purpose: 'sale' }
const envelope = (data: unknown) => new Response(JSON.stringify({ data, meta: { requestId: 'fixture' } }), {
  status: 200, headers: { 'Content-Type': 'application/json' },
})
function movement(fetcher: typeof fetch, action: { kind: 'transfer'; placement: V2['Placement']; itemName: string } | { kind: 'pack'; box: V2['Container'] }) {
  return mount(LocalMovementForm, { props: { inventory: createCandidateV2Api(fetcher).forSession(session),
    action, catalogue: [item], locations: [location], lookupWarning: false } })
}
function batch(fetcher: typeof fetch) {
  return mount(LocalStockDetails, { props: { inventory: createCandidateV2Api(fetcher).forSession(session),
    placementId: placement.id, itemId: item.id, itemName: item.name, expectedBasis: 'g' } })
}

describe('measured stock movement and allocation', () => {
  it('moves exact partial stock, verifies conservation and reuses original receipt', async () => {
    const destination: V2['Placement'] = { ...placement, id: id(8), version: 1,
      containerId: null, locationId: location.id, quantity: { amount: '250.125000', unit: 'g' } }
    const remaining: V2['Placement'] = { ...placement, version: 8, quantity: { amount: '750.000001', unit: 'g' } }
    const fetcher = vi.fn<typeof fetch>().mockRejectedValueOnce(new TypeError('connection lost'))
      .mockResolvedValueOnce(envelope({ destination, remaining }))
    const wrapper = movement(fetcher, { kind: 'transfer', placement, itemName: item.name })
    await wrapper.get('#movement-location').trigger('focus')
    await wrapper.get('[role="option"]').trigger('click')
    await wrapper.get('#movement-quantity').setValue('250.125')
    expect(wrapper.text()).toContain('Remaining at source: 750.000001 g')
    await wrapper.get('[aria-label="Entry unit"]').findAll('button').find(b => b.text() === 'kg')!.trigger('click')
    expect((wrapper.get('#movement-quantity').element as HTMLInputElement).value).toBe('0.250125')
    expect(fetcher).not.toHaveBeenCalled()
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const first = fetcher.mock.calls[0]![0] as Request
    expect(await first.json()).toEqual({ quantity: { amount: '250.125000', unit: 'g' }, locationId: location.id })
    expect(first.headers.get('If-Match')).toBe('"7"')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const retry = fetcher.mock.calls[1]![0] as Request
    expect(retry.headers.get('Idempotency-Key')).toBe(first.headers.get('Idempotency-Key'))
    expect(await retry.json()).toEqual({ quantity: { amount: '250.125000', unit: 'g' }, locationId: location.id })
    expect(wrapper.emitted('saved')).toHaveLength(1)
    wrapper.unmount()
  })

  it('requires explicit measured acquisition, using the selected definition basis', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(envelope({ containerId: box.id, state: 'open', packingBy: [], closed: null, itemKinds: 1, countedUnits: 0 }))
      .mockResolvedValueOnce(envelope({ ...placement,
      quantity: { amount: '0.000001', unit: 'g' } }))
    const wrapper = movement(fetcher, { kind: 'pack', box })
    await wrapper.get('#movement-item').trigger('focus')
    await wrapper.get('[role="option"]').trigger('click')
    await wrapper.get('#movement-quantity').setValue('0.000001')
    expect(fetcher).not.toHaveBeenCalled()
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(new URL((fetcher.mock.calls[0]![0] as Request).url).pathname.endsWith('/packing-state')).toBe(true)
    expect(await (fetcher.mock.calls[1]![0] as Request).json()).toEqual({
      itemId: item.id, quantity: { amount: '0.000001', unit: 'g' }, notes: null,
    })
    expect(wrapper.emitted('saved')).toHaveLength(1)
    wrapper.unmount()
  })

  it('allocates an exact portion without changing batch, verifies split identity and rejects overdraw', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(envelope(state))
      .mockResolvedValueOnce(envelope({ ...state, placementId: id(8), version: 1, purpose: 'household',
        quantity: { amount: '250.125000', unit: 'g' } }))
    const wrapper = batch(fetcher)
    await flushPromises()
    const form = wrapper.get('form[aria-label="Intended use"]')
    await form.findAll('button').find(b => b.text() === 'Household use')!.trigger('click')
    await form.get('#stock-allocate-quantity').setValue('1000.125002')
    await form.trigger('submit')
    await flushPromises()
    expect(fetcher).toHaveBeenCalledTimes(1)
    await form.get('#stock-allocate-quantity').setValue('250.125')
    expect(wrapper.text()).toContain('Remaining in original allocation: 750.000001 g')
    await form.trigger('submit')
    await flushPromises()
    const req = fetcher.mock.calls[1]![0] as Request
    expect(req.headers.get('If-Match')).toBe('"7"')
    expect(req.headers.get('Idempotency-Key')).toBeNull()
    expect(await req.json()).toEqual({ action: 'allocate', purpose: 'household', quantity: { amount: '250.125000', unit: 'g' } })
    expect(wrapper.emitted('saved')).toEqual([[id(8)]])
    wrapper.unmount()
  })

  it('edits batch dates with no quantity mutation and blocks uncertain version-only writes', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(envelope(state)).mockRejectedValueOnce(new TypeError('network'))
    const wrapper = batch(fetcher)
    await flushPromises()
    const form = wrapper.get('form[aria-label="Batch details"]')
    await form.get('#stock-expiry').setValue('2027-07-01')
    await form.trigger('submit')
    await flushPromises()
    const req = fetcher.mock.calls[1]![0] as Request
    expect(await req.json()).toEqual({ action: 'editLot', lotVersion: 2, batchCode: 'FLOUR', producedOn: '2026-12-01', expiresOn: '2027-07-01' })
    expect(wrapper.text()).toContain('Review current stock')
    await form.trigger('submit')
    expect(fetcher).toHaveBeenCalledTimes(2)
    expect(wrapper.emitted('saved')).toBeUndefined()
    wrapper.unmount()
  })
})
