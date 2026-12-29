import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createLocalApi, type LocalInventory as V1, type LocalSession } from '../localApi'
import { createCandidateV2Api, type LocalInventory as V2 } from '../generated/candidate-local-api'
import LocalItemInformation from './LocalItemInformation.vue'
import LocalSegmentDetails from './LocalSegmentDetails.vue'
import LocalStockGroupUnits from './LocalStockGroupUnits.vue'
import { useToastStore } from '../stores/toasts'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const item: V1['CatalogueItem'] = { id: id(3), groupId: session.groupId, name: 'USB-C cable', version: 1 }
const definition = (n: number, label: string, kind: V1['DetailKind'], extra: Partial<V1['TypeDetailRecord']> = {}): V1['TypeDetailRecord'] =>
  ({ id: id(n), key: 'detail_' + n, label, kind, unit: null, options: null, version: 1, splitsDisplay: false, position: n, archived: false, ...extra })
const defs = [
  definition(80, 'Length', 'number', { unit: "'", splitsDisplay: true }),
  definition(81, 'Colour', 'choice_single', { splitsDisplay: true, options: [{ key: 'white', label: 'White' }, { key: 'black', label: 'Black' }] }),
  definition(82, 'Braided', 'yes_no', { splitsDisplay: true }),
  definition(83, 'Condition', 'short_text'),
  definition(84, 'Notes', 'long_text'),
  definition(85, 'Accessories', 'choice_multi', { options: [{ key: 'strap', label: 'Strap' }, { key: 'case', label: 'Case' }] }),
  definition(86, 'Checked', 'date'),
  definition(87, 'Old detail', 'short_text', { archived: true }),
]
const detail = (n: number, value: V1['SegmentDetail']['value'], display: string): V1['SegmentDetail'] => {
  const def = defs[n]!
  return { definitionId: def.id, key: def.key, label: def.label, kind: def.kind, unit: def.unit,
    splitsDisplay: def.splitsDisplay, archived: def.archived, display, value }
}
function json(data: unknown, status = 200, meta: unknown = { requestId: 'fixture' }) {
  return new Response(JSON.stringify({ data, meta }), { status, headers: { 'Content-Type': 'application/json' } })
}
function fixture(quantities = [3, 1]) {
  const rows: V1['SearchMatch'][] = quantities.map((quantity, i) => ({
    item, placement: { id: id(100 + i), groupId: item.groupId, itemId: item.id, version: 4, quantity,
      containerId: null, locationId: null, locationNote: null, notes: null },
    effectiveLocationId: null, container: null, purpose: i === 0 ? 'sale' : 'household',
    details: [detail(0, '3', "3'"), detail(1, 'white', 'White'), detail(2, true, 'Yes'), detail(7, 'Legacy', 'Legacy')],
    purchasedOn: null, purchaseStore: i === 0 ? 'Shop' : 'Other shop',
  }))
  const group: V1['DisplayGroup'] = { key: 'a'.repeat(64), label: "USB-C cable (3', White, Braided)",
    quantity: quantities.reduce((a, b) => a+b, 0), byPurpose: { sale: quantities[0]!, household: quantities.slice(1).reduce((a,b) => a+b,0), unassigned: 0 } }
  const members = rows.map(row => ({ placementId: row.placement.id, quantity: row.placement.quantity, purpose: row.purpose ?? null }))
  for (const row of rows) row.displayGroup = group
  const writes: { id: string; body: unknown; version: string | null; key: string | null }[] = []
  let refuse = 0
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request, url = new URL(req.url), path = url.pathname
    const segment = rows.find(row => path.includes('/placements/' + row.placement.id))
    const page = (data: unknown[], total = data.length) => json(data, 200, { requestId: 'fixture', page: Number(url.searchParams.get('page') ?? 1),
      pageSize: Number(url.searchParams.get('pageSize') ?? 24), totalCount: total })
    if (req.method !== 'GET') {
      const body = await req.json()
      writes.push({ id: segment?.placement.id ?? path.split('/').at(-2)!, body, version: req.headers.get('If-Match'), key: req.headers.get('Idempotency-Key') })
      if (refuse) return json({}, refuse)
      if (path.endsWith('/undo')) return json({ changeId: writes.at(-1)!.id, source: { placementId: rows[0]!.placement.id, version: 6, quantity: 3 } })
      const original = segment!.placement.quantity
      const quantity = typeof body.quantity === 'number' ? body.quantity : original
      return json({ changeId: id(300 + writes.length), source: { placementId: segment!.placement.id, version: 5,
        quantity: quantity < original ? original - quantity : original },
        created: quantity < original ? { placementId: id(500 + writes.length), version: 1, quantity } : null })
    }
    if (path.endsWith('/catalogue-items/' + item.id)) return json({ item, recordedQuantity: group.quantity, placementCount: rows.length, description: null, notes: null })
    if (path.endsWith('/catalogue-items/' + item.id + '/details')) return page(defs)
    if (path.endsWith('/placements')) return page(rows)
    const stock = (row: V1['SearchMatch']) => ({ placementId: row.placement.id, itemId: item.id, version: row.placement.version,
      quantity: row.placement.quantity, purpose: row.purpose, lot: null, assetId: null })
    if (path.endsWith('/stock')) return page(rows.filter(row => !url.searchParams.has('purpose') || row.purpose === url.searchParams.get('purpose')).map(match => ({ match, details: stock(match) })))
    if (segment) {
      if (path.endsWith('/group-members')) {
        const start = (Number(url.searchParams.get('page')) - 1) * 50
        return page(members.slice(start, start + 50).map(member => ({ ...member, version: 4 })), members.length)
      }
      if (path.endsWith('/stock-details')) return json(stock(segment))
      if (path.endsWith('/asset')) return json({ placementId: segment.placement.id, version: 4, quantity: 1, asset: null })
      if (path.endsWith('/warranty-policy')) return json({ placementId: segment.placement.id, version: 4, assetId: null, purchase: null, policy: null, estimatedExtendedExpiry: null })
      return json({ ...segment, displayGroup: { ...group, members: members.slice(0, 50), memberCount: members.length, membersTruncated: members.length > 50 } })
    }
    throw Error('Unexpected request ' + path)
  })
  return { inventory: createLocalApi(fetcher).forSession(session), rows, writes, fetcher, members, refuse: (status: number) => { refuse = status } }
}
afterEach(() => { vi.unstubAllGlobals() })

describe('stock rows and details', () => {
  it('uses the server label and purpose counts even when filtered, expands actual units, preserves the existing filter', async () => {
    const f = fixture()
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false, stockFilters: { purpose: 'sale' } },
      global: { stubs: { LocalMediaGallery: true } }, attachTo: document.body })
    await flushPromises()
    const row = wrapper.get('.item-stock-row')
    expect(wrapper.findAll('.item-stock-row')).toHaveLength(1)
    expect(row.text()).toContain("USB-C cable (3', White, Braided)")
    expect(row.text()).toContain('×4')
    expect(row.findAll('.item-use-pill').map(p => p.text())).toEqual(['For sale · 3', 'Household · 1'])
    expect(f.fetcher.mock.calls.some(([req]) => (req as Request).url.endsWith('/stock-details'))).toBe(false)
    await row.get('[aria-label^="Show units,"]').trigger('click')
    await flushPromises()
    expect(row.findAll('.stock-unit-list li').map(n => n.text())).toHaveLength(4)
    expect(row.get('.stock-unit-list').text()).toContain('Unit 3')
    const button = row.get('[aria-label="Edit details, ' + f.rows[0]!.displayGroup!.label + ', unit 2"]')
    ;(button.element as HTMLElement).focus()
    await button.trigger('click')
    await flushPromises()
    const dialog = wrapper.get('dialog')
    expect(dialog.text()).toContain('Unit 2')
    expect(dialog.find('#apply-detail-count').exists()).toBe(false)
    await dialog.get('#segment-purchaseStore').setValue('New shop')
    await dialog.get('form').trigger('submit')
    await flushPromises()
    expect(f.writes[0]).toMatchObject({ id: f.rows[0]!.placement.id, body: { purchaseStore: 'New shop', quantity: 1 }, version: '"4"', key: expect.any(String) })
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(useToastStore().current?.message).toBe('Details saved')
    await useToastStore().runAction(useToastStore().current!.id)
    await flushPromises()
    expect(useToastStore().current?.message).toBe('Details restored')
    wrapper.unmount()
  })

  it('uses the first 50 exact members then requests the next anchored member page', async () => {
    const f = fixture(Array.from({ length: 52 }, () => 1))
    const wrapper = mount(LocalStockGroupUnits, { props: { row: f.rows[0]!, inventory: f.inventory } })
    await wrapper.get('[aria-label^="Show units,"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('li')).toHaveLength(50)
    await wrapper.get('[aria-label^="Show more,"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('li')).toHaveLength(52)
    expect(wrapper.find('[aria-label^="Show more,"]').exists()).toBe(false)
    expect(f.fetcher.mock.calls.some(([req]) => (req as Request).url.includes('/group-members?page=2&pageSize=50'))).toBe(true)
    wrapper.unmount()
  })

  for (const all of [true, false]) it('edits ' + (all ? 'all segments' : 'some counted units') + ' and clears archived values without sending untouched mixed fields', async () => {
    const f = fixture()
    const wrapper = mount(LocalSegmentDetails, { props: { row: f.rows[0]!, inventory: f.inventory } })
    await flushPromises()
    expect(wrapper.get('#apply-detail-count').element).toMatchObject({ value: '4' })
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('Old detail · Archived')
    expect(wrapper.text()).toContain('Legacy')
    expect(wrapper.text()).toContain('Mixed values')
    await wrapper.get('[aria-label="Clear, Old detail"]').trigger('click')
    if (!all) await wrapper.get('#apply-detail-count').setValue('2')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(f.writes).toHaveLength(all ? 2 : 1)
    expect(f.writes[0]!.body).toEqual({ details: [{ definitionId: defs[7]!.id, value: null }], ...(all ? {} : { quantity: 2 }) })
    expect(wrapper.emitted('completed')?.[0]?.[1]).toBe('Details saved')
    wrapper.unmount()
  })

  it('edits each detail kind using its exact wire value and omits untouched built-ins', async () => {
    const f = fixture([3])
    const wrapper = mount(LocalSegmentDetails, { props: { row: f.rows[0]!, inventory: f.inventory } })
    await flushPromises()
    await wrapper.get('#segment-' + defs[0]!.id).setValue('3.250000')
    await wrapper.get('[aria-label="Colour"]').findAll('button').find(button => button.text() === 'Black')!.trigger('click')
    await wrapper.get('[aria-label="Braided"]').findAll('button').find(button => button.text() === 'No')!.trigger('click')
    await wrapper.get('#segment-' + defs[3]!.id).setValue('Good')
    await wrapper.get('#segment-' + defs[4]!.id).setValue('One\nTwo')
    await wrapper.get('[aria-label="Accessories"]').findAll('input')[1]!.setValue(true)
    await wrapper.get('#segment-' + defs[6]!.id).setValue('2026-12-01')
    await wrapper.get('#segment-purchasedOn').setValue('2022-01-01')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(f.writes[0]!.body).toEqual({ purchasedOn: '2022-01-01', details: [
      { definitionId: defs[0]!.id, value: '3.25' }, { definitionId: defs[1]!.id, value: 'black' },
      { definitionId: defs[2]!.id, value: false }, { definitionId: defs[3]!.id, value: 'Good' },
      { definitionId: defs[4]!.id, value: 'One\nTwo' }, { definitionId: defs[5]!.id, value: ['case'] },
      { definitionId: defs[6]!.id, value: '2026-12-01' },
    ] })
    wrapper.unmount()
  })

  it('reloads on conflicts, rejects no-op saves and restores focus on cancellation', async () => {
    const f = fixture([3])
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false },
      global: { stubs: { LocalMediaGallery: true } }, attachTo: document.body })
    await flushPromises()
    const button = wrapper.get('[aria-label^="Edit details, USB-C cable"]')
    ;(button.element as HTMLElement).focus()
    await button.trigger('click')
    await flushPromises()
    await wrapper.get('dialog').findAll('button').find(b => b.text() === 'Cancel')!.trigger('click')
    await flushPromises()
    expect(document.activeElement).toBe(button.element)
    await button.trigger('click')
    await flushPromises()
    await wrapper.get('#segment-purchaseStore').setValue('Shop')
    expect(wrapper.get('dialog button[type="submit"]').attributes('disabled')).toBeDefined()
    await wrapper.get('#segment-purchaseStore').setValue('New shop')
    f.refuse(412)
    await wrapper.get('dialog form').trigger('submit')
    await flushPromises()
    expect(useToastStore().current?.message).toBe('Changed elsewhere. Reloaded.')
    expect(f.writes).toHaveLength(1)
    wrapper.unmount()
  })

  it('offers Undo only in the toast and reports a refusal', async () => {
    const f = fixture([3])
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false },
      global: { stubs: { LocalMediaGallery: true } } })
    await flushPromises()
    await wrapper.get('[aria-label^="Edit details, USB-C cable"]').trigger('click')
    await flushPromises()
    await wrapper.get('#segment-purchaseStore').setValue('New shop')
    await wrapper.get('dialog form').trigger('submit')
    await flushPromises()
    expect(wrapper.findAll('button').some(b => b.text() === 'Undo')).toBe(false)
    expect(useToastStore().current?.action?.label).toBe('Undo')
    f.refuse(409)
    await useToastStore().runAction(useToastStore().current!.id)
    expect(useToastStore().current?.message).toBe("Can't undo. Changed since.")
    wrapper.unmount()
  })

  it('edits measured stock as a whole without converting its exact quantity', async () => {
    const item2: V2['CatalogueItem'] = { ...item, upc: null, category: null, quantityUnit: 'g' }
    const quantity = { unit: 'g' as const, amount: '10.000001' }
    const zero = { unit: 'g' as const, amount: '0.000000' }
    const segment: V2['SearchMatch'] = { item: item2, placement: { ...fixture([3]).rows[0]!.placement, containerId: null, locationId: null, notes: null, locationNote: null, quantity },
      purpose: null, container: null, effectiveLocationId: null, details: [],
      displayGroup: { key: 'b'.repeat(64), label: 'Flour', quantity, byPurpose: { household: zero, sale: zero, unassigned: quantity } } }
    const writes: unknown[] = []
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
      const req = request as Request, url = new URL(req.url)
      if (req.method === 'PATCH') { writes.push(await req.json()); return json({ changeId: id(900), source: { placementId: segment.placement.id, version: 5, quantity }, created: null }) }
      if (url.pathname.includes('/catalogue-items/')) return json([], 200, { page: 1, pageSize: 200, totalCount: 0 })
      if (url.pathname.endsWith('/stock-details')) return json({ placementId: segment.placement.id, itemId: item.id, version: 4, quantity, purpose: null, assetId: null, lot: null })
      return json({ ...segment, displayGroup: { ...segment.displayGroup, members: [{ placementId: segment.placement.id, quantity, purpose: null }], memberCount: 1, membersTruncated: false } })
    })
    const wrapper = mount(LocalSegmentDetails, { props: { row: segment, inventory: createCandidateV2Api(fetcher).forSession(session) } })
    await flushPromises()
    expect(wrapper.text()).toContain('Whole row')
    expect(wrapper.find('#apply-detail-count').exists()).toBe(false)
    await wrapper.get('#segment-purchaseStore').setValue('Market')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(writes).toEqual([{ purchaseStore: 'Market' }])
    wrapper.unmount()
  })
})
