import { mount, flushPromises } from '@vue/test-utils'
import { computed, nextTick, ref } from 'vue'
import { moduleStates, moduleStatesKey, workspaces } from '../workspaces'
import LocalStockView from './LocalStockView.vue'
import { afterEach, describe, expect, it, vi } from 'vitest'
import LocalItemInformation from './LocalItemInformation.vue'
import ItemStockFilters from './ItemStockFilters.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'
import type { ItemStockFilters as Filters } from '../localRoutes'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const item: LocalInventory['CatalogueItem'] = { id: id(3), groupId: session.groupId, name: 'Thread', version: 1, upc: null, category: null }
const box: LocalInventory['Container'] = { id: id(4), groupId: session.groupId, version: 1, number: 14, label: 'Crafts', description: null, locationId: null, moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null, storedFor: null, qrStatus: 'unlabelled', contentsStatus: 'unknown' }
const rows = (['sale', 'household', null, null] as const).map((purpose, index) => {
  const placement: LocalInventory['Placement'] = {
    id: id(10 + index), groupId: session.groupId, itemId: item.id, version: 1,
    containerId: index < 2 ? box.id : null, locationId: null, locationNote: null, notes: null, quantity: index === 3 ? 0 : 2,
  }
  const match: LocalInventory['SearchMatch'] = { item, placement, container: index < 2 ? box : null, effectiveLocationId: null, purpose }
  const details: LocalInventory['StockDetailsState'] = { placementId: placement.id, itemId: item.id, version: 1,
    quantity: placement.quantity, purpose, assetId: null,
    lot: index === 0 ? { id: id(50), version: 1, batchCode: 'A12', producedOn: null, expiresOn: '2027-03-01' } : null }
  return { match, details }
})
const json = (data: unknown, meta: unknown = { requestId: 'fixture' }) => new Response(JSON.stringify({ data, meta }), {
  headers: { 'Content-Type': 'application/json' },
})
function fixture(stockResponse = (data: typeof rows, _params: URLSearchParams) => data) {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const url = new URL((request as Request).url)
    const p = url.searchParams
    const page = (data: unknown[]) => json(data, { requestId: 'fixture', page: Number(p.get('page') ?? 1), pageSize: Number(p.get('pageSize') ?? 24), totalCount: data.length })
    if (url.pathname.endsWith('/placements')) return page(rows.map(row => row.match))
    if (url.pathname.endsWith('/catalogue-items/' + item.id)) return json({ item, recordedQuantity: 6, placementCount: 4, description: null, notes: null })
    if (url.pathname.endsWith('/stock')) {
      const filtered = rows.filter(({ match, details }) => details.quantity > 0 &&
        (!p.has('purpose') || (details.purpose ?? 'unassigned') === p.get('purpose')) &&
        (!p.has('expiry') || !details.lot?.expiresOn) &&
        (!p.has('expiresBy') || (details.lot?.expiresOn && details.lot.expiresOn <= p.get('expiresBy')!)) &&
        (!p.has('q') || details.lot?.batchCode === p.get('q')) &&
        (!p.has('containerId') || match.container?.id === p.get('containerId')))
      return page(stockResponse(filtered, p))
    }
    throw Error('Unexpected request ' + url.pathname)
  })
  return { inventory: createLocalApi(fetcher).forSession(session), fetcher }
}
afterEach(() => { vi.unstubAllGlobals() })

describe('item stock filters', () => {
  it('hides disabled module markers on item and stock rows without hiding any stock; Shown is personal only', async () => {
    const f = fixture()
    const off = ref(false)
    const modules = computed(() => moduleStates({ showUpcoming: true, disabledWorkspaces: ['make-sell'] },
      workspaces, module => !off.value || module.id !== 'make-sell'))
    const global = { stubs: { LocalMediaGallery: true }, provide: { [moduleStatesKey as symbol]: modules } }
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false }, global })
    const stock = mount(LocalStockView, { props: { inventory: f.inventory, locations: [], route: { kind: 'stock-view', groupId: session.groupId, view: 'all' } }, global })
    try {
      await flushPromises()
      expect(wrapper.findAll('.item-use-pill').map(pill => pill.text())).toEqual(['For sale', 'Household'])
      expect(stock.findAll('.stock-view-row')[0]!.text()).toContain('For sale')
      expect(wrapper.find('.module-teaser').exists()).toBe(false)
      off.value = true
      await nextTick()
      expect(wrapper.findAll('.item-use-pill').map(pill => pill.text())).toEqual(['Household'])
      expect(wrapper.findAll('.item-stock-row')).toHaveLength(4)
      expect(stock.findAll('.stock-view-row')).toHaveLength(3)
      expect(stock.findAll('.stock-view-row')[0]!.text()).not.toContain('For sale')
      expect(stock.findAll('.stock-view-row')[1]!.text()).toContain('Household use')
      expect(wrapper.get('.module-teaser').attributes('aria-label')).toBe('Make & Sell is off. Learn how to enable it')
    } finally { wrapper.unmount(); stock.unmount() }
  })

  it('keeps the unfiltered placement read (including used-up rows), applies each stock filter and shows use, pills, totals and empty state', async () => {
    const f = fixture()
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false },
      global: { stubs: { LocalMediaGallery: true } }, attachTo: document.body })
    const stock = () => wrapper.get('[aria-label="Item stock locations"]')
    const requests = () => f.fetcher.mock.calls.map(([request]) => new URL((request as Request).url))
    const urls = () => requests().filter(url => url.pathname.endsWith('/stock'))
    const detailReads = () => requests().filter(url => url.pathname.endsWith('/stock-details'))
    const apply = async (filters: Filters) => { await wrapper.setProps({ stockFilters: filters }); await flushPromises() }
    await flushPromises()
    expect(urls()).toHaveLength(0)
    expect(stock().findAll('.item-stock-row')).toHaveLength(4)
    expect(stock().findAll('.item-use-pill').map(pill => pill.text())).toEqual(['For sale', 'Household'])
    expect(stock().findAll('.item-stock-row').map(row => row.find('.item-use-pill').exists())).toEqual([true, true, false, false])
    expect(detailReads()).toHaveLength(0)
    await apply({ purpose: 'sale' })
    expect(stock().text()).toContain('1 of 3')
    expect(stock().text()).toContain('Current stock only')
    expect(stock().findAll('.item-use-pill').map(pill => pill.text())).toEqual(['For sale'])
    await apply({ purpose: 'household' })
    expect(stock().findAll('.item-use-pill').map(pill => pill.text())).toEqual(['Household'])
    await apply({ purpose: 'unassigned' })
    expect(stock().findAll('.item-stock-row')).toHaveLength(1)
    expect(stock().find('.item-use-pill').exists()).toBe(false)
    await apply({ expiry: 'unknown' })
    expect(stock().text()).toContain('2 of 3')
    await apply({ expiresBy: '2027-03-01', q: 'A12', containerId: box.id })
    expect(stock().text()).toContain('1 of 3')
    const query = urls().at(-1)!.searchParams
    expect(query.get('itemId')).toBe(item.id)
    expect(query.get('expiresBy')).toBe('2027-03-01')
    expect(query.get('q')).toBe('A12')
    expect(query.get('containerId')).toBe(box.id)
    expect(stock().find('[aria-label="Remove filter: Box: 14"]').exists()).toBe(true)
    await stock().get('[aria-label="Remove filter: Search: A12"]').trigger('click')
    expect(wrapper.emitted('stockFilters')?.at(-1)).toEqual([{ expiresBy: '2027-03-01', containerId: box.id }])
    await stock().findAll('button').find(b => b.text() === 'Clear all')!.trigger('click')
    expect(wrapper.emitted('stockFilters')?.at(-1)).toEqual([{}])
    await apply({ q: 'missing' })
    expect(stock().text()).toContain('0 of 3')
    expect(stock().text()).toContain('No stock matches')
    expect(stock().get('[aria-live="polite"]').text()).toBe('0 of 3')
    await stock().findAll('button').find(b => b.text() === 'Clear filters')!.trigger('click')
    expect(wrapper.emitted('stockFilters')?.at(-1)).toEqual([{}])
    expect(urls().filter(url => !['purpose', 'expiresBy', 'expiry', 'q', 'containerId'].some(key => url.searchParams.has(key)))).toHaveLength(1)
    await apply({})
    expect(stock().findAll('.item-stock-row')).toHaveLength(4)
    expect(stock().findAll('.item-use-pill').map(pill => pill.text())).toEqual(['For sale', 'Household'])
    expect(detailReads()).toHaveLength(0)
    wrapper.unmount()
  })

  for (const read of ['filtered', 'total'] as const) {
    it('rejects a purpose mismatch in the ' + read + ' stock read even when details agree with the filter', async () => {
      const f = fixture((data, params) => {
        const isTotal = params.get('pageSize') === '1'
        if (isTotal !== (read === 'total')) return data
        return data.map(row => ({ ...row, match: { ...row.match, purpose: row.details.purpose === 'sale' ? null : 'sale' } }))
      })
      const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [],
        locationWarning: false, stockFilters: { purpose: 'sale' } }, global: { stubs: { LocalMediaGallery: true } } })
      await flushPromises()
      const stock = wrapper.get('[aria-label="Item stock locations"]')
      if (read === 'filtered') {
        expect(stock.get('[role="alert"]').text()).toContain('Stock locations could not be loaded.')
        expect(stock.find('.item-stock-row').exists()).toBe(false)
      } else {
        expect(stock.text()).toContain('Total unavailable')
        expect(stock.get('[aria-live="polite"]').text()).toContain('1')
        expect(stock.findAll('.item-use-pill').map(pill => pill.text())).toEqual(['For sale'])
      }
      wrapper.unmount()
    })
  }

  for (const phone of [false, true]) {
    it('opens the ' + (phone ? 'phone sheet' : 'desktop popover') + ', applies controls immediately and restores focus', async () => {
      vi.stubGlobal('matchMedia', () => ({ matches: phone, addEventListener: vi.fn(), removeEventListener: vi.fn() }))
      const wrapper = mount(ItemStockFilters, { props: { filters: {}, boxes: [box], boxesLoading: false, boxesError: false }, attachTo: document.body })
      const trigger = wrapper.get('.item-filter-trigger')
      if (!phone) vi.spyOn(wrapper.get('.item-filter-anchor').element, 'getBoundingClientRect').mockReturnValue(new DOMRect(100, 650, 90, 44))
      await trigger.trigger('click')
      await flushPromises()
      expect(trigger.attributes('aria-expanded')).toBe('true')
      expect(wrapper.find(phone ? 'dialog[open]' : '.item-filter-popover[role="dialog"]').exists()).toBe(true)
      if (!phone) expect(wrapper.find('.item-filter-popover.item-filter-above').exists()).toBe(true)
      const field = (label: string) => {
        const labelId = wrapper.findAll('label').find(l => l.text() === label)!.attributes('for')
        return wrapper.get('[id="' + labelId + '"]')
      }
      await field('Use').setValue('sale')
      expect(wrapper.emitted('change')?.at(-1)).toEqual([{ purpose: 'sale' }])
      await wrapper.setProps({ filters: { purpose: 'sale' } })
      await field('Expiry').setValue('before')
      expect(wrapper.emitted('change')?.at(-1)?.[0]).toMatchObject({ purpose: 'sale', expiresBy: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/) })
      await wrapper.setProps({ filters: { purpose: 'sale', expiresBy: '2027-03-01' } })
      await field('Expires by').setValue('2027-04-01')
      expect(wrapper.emitted('change')?.at(-1)).toEqual([{ purpose: 'sale', expiresBy: '2027-04-01' }])
      await field('Expiry').setValue('unknown')
      expect(wrapper.emitted('change')?.at(-1)).toEqual([{ purpose: 'sale', expiry: 'unknown' }])
      await field('Search batch or box').setValue('A12')
      expect(wrapper.emitted('change')?.at(-1)).toMatchObject([{ q: 'A12' }])
      await field('Box').setValue(box.id)
      expect(wrapper.emitted('change')?.at(-1)).toMatchObject([{ containerId: box.id }])
      await wrapper.findAll('button').find(b => b.text() === 'Done')!.trigger('click')
      await flushPromises()
      expect(trigger.attributes('aria-expanded')).toBe('false')
      expect(document.activeElement).toBe(trigger.element)
      await trigger.trigger('click')
      await flushPromises()
      if (phone) await wrapper.get('dialog[open]').trigger('cancel')
      else document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
      await flushPromises()
      expect(trigger.attributes('aria-expanded')).toBe('false')
      expect(document.activeElement).toBe(trigger.element)
      if (!phone) {
        await trigger.trigger('click')
        document.body.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true }))
        await flushPromises()
        expect(trigger.attributes('aria-expanded')).toBe('false')
        expect(document.activeElement).toBe(trigger.element)
      }
      wrapper.unmount()
    })
  }
})
