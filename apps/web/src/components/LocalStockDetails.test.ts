import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalStockDetails from './LocalStockDetails.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const initial: LocalInventory['StockDetailsState'] = { placementId: id(3), itemId: id(4), version: 1, quantity: 10,
  assetId: null, lot: null, purpose: null }
const lot: LocalInventory['StockLot'] = { id: id(5), version: 1, batchCode: 'JAM-001', producedOn: '2026-12-01', expiresOn: '2027-06-01' }
const json = (data: unknown, status = 200) => new Response(JSON.stringify(status === 200 ? { data, meta: { requestId: 'fixture' } } : data),
  { status, headers: { 'Content-Type': 'application/json' } })

describe('batch and intended use', () => {
  it('records calendar dates without adding quantity', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(initial)).mockResolvedValueOnce(json({ ...initial, version: 2, lot }))
    const wrapper = mount(LocalStockDetails, { props: { placementId: initial.placementId, itemId: initial.itemId, itemName: 'Jam', inventory: createLocalApi(fetcher).forSession(session) } })
    await flushPromises()
    const form = wrapper.get('form[aria-label="Batch details"]')
    await form.get('#stock-batch-code').setValue('JAM-001')
    await form.get('#stock-produced').setValue('2026-12-01')
    await form.get('#stock-expiry').setValue('2027-06-01')
    expect(fetcher).toHaveBeenCalledTimes(1)
    await form.trigger('submit')
    await flushPromises()
    const request = fetcher.mock.calls[1]![0] as Request
    expect(request.headers.get('If-Match')).toBe('"1"')
    expect(await request.json()).toEqual({ action: 'createLot', batchCode: 'JAM-001', producedOn: '2026-12-01', expiresOn: '2027-06-01' })
    expect(wrapper.emitted('saved')).toEqual([[initial.placementId]])
    wrapper.unmount()
  })
  it('allocates one of ten units only on explicit save and returns exact split identity', async () => {
    const source = { ...initial, version: 3, lot, purpose: 'sale' as const }
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(source)).mockResolvedValueOnce(json({ ...source, placementId: id(6), quantity: 1, version: 1, purpose: 'household' }))
    const wrapper = mount(LocalStockDetails, { props: { placementId: initial.placementId, itemId: initial.itemId, itemName: 'Jam', inventory: createLocalApi(fetcher).forSession(session) } })
    await flushPromises()
    const form = wrapper.get('form[aria-label="Intended use"]')
    await form.findAll('button').find(button => button.text() === 'Household use')!.trigger('click')
    await form.get('#stock-allocate-quantity').setValue('1')
    expect(fetcher).toHaveBeenCalledTimes(1)
    await form.trigger('submit')
    await flushPromises()
    const request = fetcher.mock.calls[1]![0] as Request
    expect(request.headers.get('If-Match')).toBe('"3"')
    expect(await request.json()).toEqual({ action: 'allocate', quantity: 1, purpose: 'household' })
    expect(wrapper.emitted('saved')).toEqual([[id(6)]])
    wrapper.unmount()
  })
  it('blocks repeat after stale stock and requires review', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(initial)).mockResolvedValueOnce(json({ code: 'VERSION_MISMATCH' }, 412))
    const wrapper = mount(LocalStockDetails, { props: { placementId: initial.placementId, itemId: initial.itemId, itemName: 'Jam', inventory: createLocalApi(fetcher).forSession(session) } })
    await flushPromises()
    const form = wrapper.get('form[aria-label="Intended use"]')
    await form.findAll('button').find(button => button.text() === 'For sale')!.trigger('click')
    await form.trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Review current stock')
    await form.trigger('submit')
    expect(fetcher).toHaveBeenCalledTimes(2)
    await wrapper.findAll('button').find(button => button.text() === 'Review current stock')!.trigger('click')
    expect(wrapper.emitted('review')).toHaveLength(1)
    wrapper.unmount()
  })
})
