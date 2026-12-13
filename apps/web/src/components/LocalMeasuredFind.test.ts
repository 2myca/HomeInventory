import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, describe, expect, it, vi } from 'vitest'
import LocalInventoryView from './LocalInventoryView.vue'
import { createCandidateV2Api, type LocalInventory as V2 } from '../generated/candidate-local-api'
import type { LocalSession } from '../localApi'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const room: V2['Location'] = { id: id(3), groupId: session.groupId, version: 1, name: 'Pantry shelf', parentId: null }
const box: V2['Container'] = { id: id(4), groupId: session.groupId, number: 42, version: 1, label: 'Baking supplies',
  description: null, locationId: room.id, moveStatus: null, containerType: null, size: null, bodyColor: null,
  lidColor: null, storedFor: null, qrStatus: 'labelled', contentsStatus: 'itemized' }
const item: V2['CatalogueItem'] = { id: id(5), groupId: session.groupId, version: 1, name: 'Flour', upc: '000123', category: 'Pantry', quantityUnit: 'g' }
const placement: V2['Placement'] = { id: id(6), groupId: session.groupId, itemId: item.id, version: 7,
  containerId: box.id, locationId: null, notes: null, locationNote: null, quantity: { amount: '750.000001', unit: 'g' } }
const match: V2['SearchMatch'] = { item, placement, container: box, effectiveLocationId: room.id }
const base = '/api/boxtrack/v2/groups/' + session.groupId
const json = (data: unknown) => new Response(JSON.stringify(data), { headers: { 'Content-Type': 'application/json' } })
const envelope = (data: unknown) => json({ data, meta: { requestId: 'fixture' } })
function fixture(stock: unknown = match) {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const url = new URL(req.url)
    const path = url.pathname
    const page = (data: unknown[]) => json({ data, meta: { requestId: 'fixture', page: Number(url.searchParams.get('page') ?? 1),
      pageSize: Number(url.searchParams.get('pageSize') ?? 24), totalCount: data.length } })
    if (!path.startsWith(base)) throw new Error('Unexpected contract: ' + path)
    if (path === base + '/packing-continuation') return envelope({ box: null, sessionId: null })
    if (path === base + '/workspace-preferences') return envelope({ showUpcoming: true, disabledWorkspaces: [] })
    if (path === base + '/recent-views') return envelope({ boxes: [box], locations: [room], items: [item] })
    if (path === base + '/find-artwork') return envelope([])
    if (path === base + '/production-recipes') return page([])
    if (path === base + '/locations') return page([room])
    if (path === base + '/catalogue-items') return page([item])
    if (path === base + '/containers') return page([box])
    if (path === base + '/search' || path === base + '/stock/by-barcode') return page([stock])
    if (path === base + '/catalogue-items/by-barcode') return page([item])
    if (path === base + '/containers/' + box.id) return envelope(box)
    if (path === base + '/containers/' + box.id + '/placements') return page([placement])
    if (path === base + '/containers/' + box.id + '/confirmation') return envelope({ confirmation: null })
    if (path === base + '/containers/' + box.id + '/activity') return page([])
    if (path === base + '/labels/resolve') return envelope({ kind: 'container', container: box })
    throw new Error('Unexpected request ' + path)
  })
  const inventory = createCandidateV2Api(fetcher).forSession(session)
  return { fetcher, inventory }
}
function open(f: ReturnType<typeof fixture>, hash = '#/find') {
  window.history.replaceState(null, '', hash)
  return mount(LocalInventoryView, { props: { inventory: f.inventory, groupId: session.groupId },
    global: { plugins: [createPinia()], stubs: { LocalMediaGallery: true, LocalLabelPreview: true } } })
}
afterEach(() => window.history.replaceState(null, '', '#/find'))

describe('candidate Universal Find and box workspace', () => {
  it('renders exact measured search results and opens the same box with canonical contents', async () => {
    const f = fixture()
    const wrapper = open(f)
    await flushPromises()
    expect(wrapper.get('[aria-label="Find dashboard"]').text()).toContain(item.name)
    await wrapper.get('#modern-search').setValue('Flour')
    await wrapper.get('form[role="search"]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[aria-label="Item results"]').text()).toContain('750.000001 g')
    expect(wrapper.get('[aria-label="Item results"]').text()).toContain('Move items')
    await wrapper.get('[aria-label="Item results"]').findAll('button').find(b => b.text() === 'Open box')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('[aria-label="Selected box details"]').text()).toContain('750.000001 g')
    expect(window.location.hash).toBe('#/groups/' + session.groupId + '/boxes/' + box.id)
    expect(f.fetcher.mock.calls.every(([req]) => (req as Request).url.includes('/api/boxtrack/v2/'))).toBe(true)
    expect(f.fetcher.mock.calls.every(([req]) => (req as Request).method === 'GET' || (req as Request).url.endsWith('/recent-views'))).toBe(true)
    wrapper.unmount()
  })

  it('opens exact barcode results on reload and never coerces the leading zeros', async () => {
    const f = fixture()
    const wrapper = open(f, '#/groups/' + session.groupId + '/find/barcode/' + item.upc)
    await flushPromises()
    expect(wrapper.get('[aria-label="Item results"]').text()).toContain('750.000001 g')
    expect(wrapper.get('[aria-label="Exact barcode product matches"]').text()).toContain(item.name)
    expect(f.fetcher.mock.calls.some(([req]) => {
      const url = new URL((req as Request).url)
      return url.pathname.endsWith('/stock/by-barcode') && url.searchParams.get('q') === item.upc
    })).toBe(true)
    wrapper.unmount()
  })

  it('rejects mismatched stock basis instead of displaying a misleading quantity', async () => {
    const f = fixture({ ...match, placement: { ...placement, quantity: { amount: '750.000001', unit: 'mL' } } })
    const wrapper = open(f)
    await flushPromises()
    await wrapper.get('#modern-search').setValue('Flour')
    await wrapper.get('form[role="search"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[aria-label="Item results"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Inventory could not be loaded')
    wrapper.unmount()
  })

  it('opens candidate production direct routes without v1 fallback or writes', async () => {
    const f = fixture()
    const wrapper = open(f, '#/groups/' + session.groupId + '/production/recipes')
    await flushPromises()
    expect(wrapper.get('[aria-label="Production"]').text()).toContain('No matching recipes.')
    expect(f.fetcher.mock.calls.some(([req]) => new URL((req as Request).url).pathname.endsWith('/production-recipes'))).toBe(true)
    expect(f.fetcher.mock.calls.every(([req]) => (req as Request).method === 'GET' && (req as Request).url.includes('/api/boxtrack/v2/'))).toBe(true)
    wrapper.unmount()
  })
})
