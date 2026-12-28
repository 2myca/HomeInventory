import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalReferenceManager from './LocalReferenceManager.vue'
import LocalItemInformation from './LocalItemInformation.vue'
import LocalStockView from './LocalStockView.vue'
import LocalConsumeStock from './LocalConsumeStock.vue'
import { createCandidateV2Api, type LocalInventory as V2 } from '../generated/candidate-local-api'
import type { LocalSession } from '../localApi'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const item: V2['CatalogueItem'] = { id: id(3), groupId: session.groupId, version: 1,
  name: 'Flour', upc: '000123', category: 'Pantry', quantityUnit: 'g' }
const placement: V2['Placement'] = { id: id(4), groupId: session.groupId, itemId: item.id,
  version: 7, containerId: null, locationId: id(5), locationNote: null, notes: null,
  quantity: { amount: '1.000000', unit: 'g' } }
const match: V2['SearchMatch'] = { item, placement, container: null, effectiveLocationId: id(5), purpose: 'household' }
const details: V2['StockDetailsState'] = { placementId: placement.id, itemId: item.id,
  version: placement.version, quantity: { ...placement.quantity }, purpose: 'household', assetId: null, lot: null }
const info: V2['ItemInformation'] = { item, recordedQuantity: { amount: '9007199254740993.000001', unit: 'g' },
  placementCount: 10000, description: null, notes: null }
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { 'Content-Type': 'application/json' },
})
const envelope = (data: unknown) => json({ data, meta: { requestId: 'fixture' } })
const page = (data: unknown[]) => json({ data, meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: data.length } })

describe('candidate catalogue and stock views', () => {
  it('creates a definition with explicit basis and only edits metadata thereafter', async () => {
    const writes: { body: unknown; version: string | null; key: string | null }[] = []
    let current = item
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
      const req = request as Request
      if (req.method === 'GET') return page([current])
      const body = await req.json()
      writes.push({ body, version: req.headers.get('If-Match'), key: req.headers.get('Idempotency-Key') })
      current = req.method === 'POST' ? item : { ...item, name: 'Bread flour', version: 2 }
      return envelope(current)
    })
    const wrapper = mount(LocalReferenceManager, { props: { inventory: createCandidateV2Api(fetcher).forSession(session),
      kind: 'catalogue', locations: [], locationWarning: false, groupId: session.groupId } })
    await flushPromises()
    expect(wrapper.text()).toContain('Basis: g')
    await wrapper.findAll('button').find(b => b.text() === '+ Add catalogue item')!.trigger('click')
    await wrapper.get('#reference-name').setValue(item.name)
    await wrapper.get('#reference-upc').setValue(item.upc!)
    await wrapper.get('#reference-category').setValue(item.category!)
    await wrapper.get('[aria-label="Inventory measurement"]').findAll('button').find(b => b.text() === 'Mass')!.trigger('click')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(writes[0]!.body).toEqual({ name: item.name, upc: item.upc, category: item.category, quantityUnit: 'g' })
    expect(writes[0]!.key).toBeTruthy()
    await wrapper.findAll('button').find(b => b.text() === 'Edit')!.trigger('click')
    expect(wrapper.find('[aria-label="Inventory measurement"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Inventory measurement: g (fixed after creation)')
    await wrapper.get('#reference-name').setValue('Bread flour')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(writes[1]).toEqual({ body: { name: 'Bread flour' }, version: '"1"', key: null })
    wrapper.unmount()
  })

  it('shows exact wide total and measured stock without treating one gram as an individual asset', async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
      const path = new URL((request as Request).url).pathname
      if (path.endsWith('/stock-details')) return envelope(details)
      if (path.endsWith('/placements/' + placement.id)) return envelope(match)
      if (path.endsWith('/placements')) return page([match])
      if (path.endsWith('/catalogue-items/' + item.id)) return envelope(info)
      throw new Error('Unexpected request ' + path)
    })
    const wrapper = mount(LocalItemInformation, { props: { inventory: createCandidateV2Api(fetcher).forSession(session),
      itemId: item.id, groupId: session.groupId, locations: [], locationWarning: false },
      global: { stubs: { LocalMediaGallery: true } } })
    await flushPromises()
    expect(wrapper.get('h1').text()).toContain('9007199254740993.000001 g')
    expect(wrapper.get('.item-stock-row-quantity').text()).toBe('1 g')
    expect(wrapper.get('.item-use-pill').text()).toBe('Household')
    expect(fetcher.mock.calls.filter(([req]) => new URL((req as Request).url).pathname.endsWith('/stock-details'))).toHaveLength(0)
    await wrapper.get('[aria-label="View stock record"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('h1').text()).toContain('1 g recorded')
    expect(fetcher.mock.calls.filter(([req]) => new URL((req as Request).url).pathname.endsWith('/stock-details'))).toHaveLength(1)
    expect(wrapper.text()).toContain('Measured stock does not have individual serial or warranty records.')
    expect(wrapper.find('[aria-label="Details for this unit"]').exists()).toBe(false)
    expect(wrapper.findAll('button').some(b => b.text() === 'Consume stock')).toBe(true)
    expect(fetcher.mock.calls.every(([req]) => (req as Request).method === 'GET')).toBe(true)
    expect(fetcher.mock.calls.some(([req]) => /\/asset$|\/warranty-policy$/.test(new URL((req as Request).url).pathname))).toBe(false)
    wrapper.unmount()
  })

  it('validates stock list canonical amounts by value and rejects mismatched basis', async () => {
    const route = { kind: 'stock-view' as const, groupId: session.groupId, view: 'pantry' as const }
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(page([{ match, details }]))
      .mockResolvedValueOnce(page([{ match, details: { ...details, quantity: { amount: '1.000000', unit: 'mL' } } }]))
    const wrapper = mount(LocalStockView, { props: { route, inventory: createCandidateV2Api(fetcher).forSession(session), locations: [] } })
    await flushPromises()
    expect(wrapper.get('.stock-view-row-title').text()).toContain('1 g')
    await wrapper.findAll('button').find(b => b.text() === 'View stock record')!.trigger('click')
    expect(wrapper.emitted('open')).toEqual([[item.id, placement.id]])
    await wrapper.setProps({ route: { ...route, q: 'Flour' } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Stock could not be loaded')
    expect(wrapper.find('.stock-view-row').exists()).toBe(false)
    wrapper.unmount()
  })

  it('consumes an exact fractional amount with the original receipt and version on retry', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(envelope(details))
      .mockRejectedValueOnce(new TypeError('uncertain'))
      .mockResolvedValueOnce(envelope({ placementId: placement.id, itemId: item.id, version: 8,
        quantity: { amount: '0.999999', unit: 'g' } }))
    const wrapper = mount(LocalConsumeStock, { props: { placementId: placement.id, itemId: item.id, itemName: item.name,
      expectedBasis: 'g', inventory: createCandidateV2Api(fetcher).forSession(session) } })
    await flushPromises()
    await wrapper.get('#consume-quantity').setValue('0.000001')
    expect(wrapper.text()).toContain('Remaining after consumption: 0.999999 g')
    expect(fetcher).toHaveBeenCalledTimes(1)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const first = fetcher.mock.calls[1]![0] as Request
    expect(await first.json()).toEqual({ quantity: { amount: '0.000001', unit: 'g' } })
    expect(first.headers.get('If-Match')).toBe('"7"')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const retry = fetcher.mock.calls[2]![0] as Request
    expect(await retry.json()).toEqual({ quantity: { amount: '0.000001', unit: 'g' } })
    expect(retry.headers.get('Idempotency-Key')).toBe(first.headers.get('Idempotency-Key'))
    expect(wrapper.emitted('saved')).toHaveLength(1)
    wrapper.unmount()
  })
})
