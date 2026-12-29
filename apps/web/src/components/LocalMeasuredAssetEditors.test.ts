import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalIndividualAsset from './LocalIndividualAsset.vue'
import LocalAssetPurchase from './LocalAssetPurchase.vue'
import LocalItemInformation from './LocalItemInformation.vue'
import { createCandidateV2Api, type LocalInventory as V2 } from '../generated/candidate-local-api'
import type { LocalSession } from '../localApi'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const item: V2['CatalogueItem'] = { id: id(3), groupId: session.groupId, version: 1,
  name: 'Drill', upc: null, category: 'Tools', quantityUnit: 'count' }
const placement: V2['Placement'] = { id: id(4), groupId: session.groupId, itemId: item.id, version: 7,
  containerId: null, locationId: id(5), locationNote: null, notes: null, quantity: { amount: '3', unit: 'count' } }
const details: V2['StockDetailsState'] = { placementId: placement.id, itemId: item.id, version: 7,
  quantity: placement.quantity, assetId: null, lot: null, purpose: null }
const asset = { id: id(6), serialNumber: '0000123', modelNumber: null }
const assetState: V2['PlacementAssetState'] = { placementId: placement.id, quantity: placement.quantity, version: 7, asset: null }
const unit: V2['CanonicalQuantity'] = { amount: '1', unit: 'count' }
const purchase: V2['AssetPurchase'] = { id: id(7), purchaseDate: '2024-02-29', amount: '129.9900', currency: 'CAD',
  store: null, warrantyDuration: 24, warrantyUnit: 'months', estimatedManufacturerExpiry: '2026-02-28' }
const policy: V2['WarrantyPolicy'] = { id: id(8), groupId: session.groupId, name: 'Card extension', version: 2,
  mode: 'double', fixedDuration: null, fixedUnit: null, capDuration: 1, capUnit: 'years', capBasis: 'additional' }
const warranty: V2['PurchaseWarrantyState'] = { placementId: placement.id, version: 7, assetId: asset.id,
  purchase, policy: { id: policy.id, name: policy.name, mode: policy.mode, fixedDuration: policy.fixedDuration, fixedUnit: policy.fixedUnit,
    capDuration: policy.capDuration, capUnit: policy.capUnit, capBasis: policy.capBasis, version: 1, currentVersion: 2 }, estimatedExtendedExpiry: '2027-02-28' }
const json = (data: unknown) => new Response(JSON.stringify(data), { headers: { 'Content-Type': 'application/json' } })
const envelope = (data: unknown) => json({ data, meta: { requestId: 'fixture' } })
const page = (data: unknown[]) => json({ data, meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: data.length } })
const props = { placementId: placement.id, itemId: item.id, itemName: item.name }

describe('candidate individual asset and warranty editors', () => {
  it('identifies exactly one counted unit with the source version and selects the new placement', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(envelope(details))
      .mockResolvedValueOnce(envelope(assetState))
      .mockResolvedValueOnce(envelope({ placementId: id(9), version: 1, quantity: unit, asset }))
    const wrapper = mount(LocalIndividualAsset, { props: { ...props, expectedQuantity: placement.quantity,
      inventory: createCandidateV2Api(fetcher).forSession(session) } })
    await flushPromises()
    expect(wrapper.text()).toContain('2 will remain grouped at this location; the total stays 3')
    expect(fetcher).toHaveBeenCalledTimes(2)
    await wrapper.get('#asset-serial').setValue(asset.serialNumber)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const req = fetcher.mock.calls[2]![0] as Request
    expect(req.url).toContain('/api/boxtrack/v2/')
    expect(req.headers.get('If-Match')).toBe('"7"')
    expect(await req.json()).toEqual({ serialNumber: asset.serialNumber, modelNumber: null, identifyOne: true })
    expect(wrapper.emitted('saved')).toEqual([[id(9)]])
    wrapper.unmount()
  })

  it.each([{ amount: '1.000000', unit: 'g' }, { amount: '0', unit: 'count' }] as const)(
    'does not open or write individual fields for %j', async quantity => {
      const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(envelope({ ...details, quantity }))
        .mockResolvedValueOnce(envelope({ ...details, quantity }))
      const inventory = createCandidateV2Api(fetcher).forSession(session)
      const editor = mount(LocalIndividualAsset, { props: { ...props, inventory, expectedQuantity: quantity } })
      const purchaseEditor = mount(LocalAssetPurchase, { props: { ...props, inventory } })
      await flushPromises()
      expect(editor.find('form').exists()).toBe(false)
      expect(purchaseEditor.find('form').exists()).toBe(false)
      expect(fetcher).toHaveBeenCalledTimes(2)
      expect(fetcher.mock.calls.every(([req]) => (req as Request).url.endsWith('/stock-details'))).toBe(true)
      editor.unmount()
      purchaseEditor.unmount()
    })

  it('requires non-lot stock and rejects an unexpected measured split response without retry', async () => {
    const lotFetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(envelope({ ...details, lot: { id: id(10) } }))
    const lotEditor = mount(LocalIndividualAsset, { props: { ...props, expectedQuantity: placement.quantity,
      inventory: createCandidateV2Api(lotFetcher).forSession(session) } })
    await flushPromises()
    expect(lotEditor.find('form').exists()).toBe(false)
    expect(lotFetcher).toHaveBeenCalledTimes(1)
    lotEditor.unmount()
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(envelope(details))
      .mockResolvedValueOnce(envelope(assetState))
      .mockResolvedValueOnce(envelope({ placementId: id(9), version: 1, quantity: { amount: '1.000000', unit: 'g' }, asset }))
    const editor = mount(LocalIndividualAsset, { props: { ...props, expectedQuantity: placement.quantity,
      inventory: createCandidateV2Api(fetcher).forSession(session) } })
    await flushPromises()
    await editor.get('form').trigger('submit')
    await flushPromises()
    expect(editor.emitted('saved')).toBeUndefined()
    expect(editor.text()).toContain('Review current stock')
    await editor.get('form').trigger('submit')
    expect(fetcher).toHaveBeenCalledTimes(3)
    editor.unmount()
  })

  it('saves exact purchase facts and preserves frozen warranty terms with the v2 transport', async () => {
    const requests: Request[] = []
    let version = 7
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
      const req = request as Request
      requests.push(req)
      const path = new URL(req.url).pathname
      if (path.endsWith('/stock-details')) return envelope({ ...details, quantity: unit, assetId: asset.id })
      if (path.endsWith('/household-settings')) return envelope({ version: 1, defaultCurrency: 'CAD' })
      if (path.endsWith('/warranty-policies')) return page([policy])
      if (path.endsWith('/purchase') && req.method === 'PATCH') {
        version++
        return envelope({ placementId: placement.id, assetId: asset.id, version, purchase: { ...purchase, store: 'Hardware' } })
      }
      if (path.endsWith('/warranty-policy')) return envelope({ ...warranty, version,
        purchase: { ...purchase, store: version === 7 ? null : 'Hardware' } })
      throw new Error('Unexpected request ' + path)
    })
    const wrapper = mount(LocalAssetPurchase, { props: { ...props, inventory: createCandidateV2Api(fetcher).forSession(session) } })
    await flushPromises()
    await wrapper.findAll('[role="tab"]').find(tab => tab.text() === 'Warranty')!.trigger('click')
    await flushPromises()
    const extension = wrapper.get('[aria-label="Extended warranty"]')
    expect(extension.text()).toContain('Saved version 1')
    expect(extension.text()).toContain('Current policy version: 2')
    expect(extension.get('time').attributes('datetime')).toBe('2027-02-28')
    await wrapper.findAll('[role="tab"]').find(tab => tab.text() === 'Purchase')!.trigger('click')
    await wrapper.get('#purchase-store').setValue('Hardware')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const writes = requests.filter(req => req.method === 'PATCH')
    expect(writes).toHaveLength(1)
    expect(writes[0]!.url).toContain('/api/boxtrack/v2/')
    expect(writes[0]!.headers.get('If-Match')).toBe('"7"')
    expect(await writes[0]!.json()).toEqual({ purchaseDate: '2024-02-29', amount: '129.9900', currency: 'CAD',
      store: 'Hardware', warrantyDuration: 24, warrantyUnit: 'months' })
    await wrapper.findAll('[role="tab"]').find(tab => tab.text() === 'Warranty')!.trigger('click')
    await flushPromises()
    expect(extension.text()).toContain('Saved version 1')
    expect(extension.text()).toContain('Current policy version: 2')
    expect(extension.get('time').attributes('datetime')).toBe('2027-02-28')
    expect(requests.filter(req => req.method === 'PATCH')).toHaveLength(1)
    expect(requests.some(req => req.url.includes('/api/boxtrack/v2/') && new URL(req.url).pathname.endsWith('/warranty-policies'))).toBe(true)
    wrapper.unmount()
  })

  it('opens a direct counted asset action without a write, and refuses a measured direct action', async () => {
    for (const counted of [true, false]) {
      const currentItem: V2['CatalogueItem'] = { ...item, quantityUnit: counted ? 'count' : 'g' }
      const currentPlacement: V2['Placement'] = { ...placement, quantity: counted ? placement.quantity : { amount: '1.000000', unit: 'g' } }
      const match: V2['SearchMatch'] = { item: currentItem, placement: currentPlacement, container: null, effectiveLocationId: id(5) }
      const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
        const path = new URL((request as Request).url).pathname
        if (path.endsWith('/stock-details')) return envelope({ ...details, quantity: currentPlacement.quantity })
        if (path.endsWith('/asset')) return envelope(assetState)
        if (path.endsWith('/placements/' + placement.id)) return envelope(match)
        if (path.endsWith('/placements')) return page([match])
        if (path.endsWith('/catalogue-items/' + item.id)) return envelope({ item: currentItem, recordedQuantity: currentPlacement.quantity,
          placementCount: 1, description: null, notes: null })
        throw new Error('Unexpected request ' + path)
      })
      const wrapper = mount(LocalItemInformation, { props: { inventory: createCandidateV2Api(fetcher).forSession(session),
        itemId: item.id, groupId: session.groupId, locations: [], locationWarning: false, initialStockId: placement.id, initialStockAction: 'asset' },
        global: { stubs: { LocalMediaGallery: true } } })
      await flushPromises()
      expect(wrapper.find('[aria-label="Individual asset details"]').exists()).toBe(counted)
      expect(fetcher.mock.calls.every(([req]) => (req as Request).method === 'GET')).toBe(true)
      expect(fetcher.mock.calls.some(([req]) => (req as Request).url.endsWith('/asset'))).toBe(counted)
      wrapper.unmount()
    }
  })
})
