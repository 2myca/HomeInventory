import { flushPromises, mount, type DOMWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createLocalApi, type LocalInventory as V1, type LocalSession } from '../localApi'
import { createCandidateV2Api, type LocalInventory as V2 } from '../generated/candidate-local-api'
import LocalItemInformation from './LocalItemInformation.vue'
import LocalSegmentDetails from './LocalSegmentDetails.vue'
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
  const writes: { id: string; path: string; body: unknown; version: string | null; key: string | null }[] = []
  const serials = new Map<string, string>()
  let refuse = 0
  let reason: string | undefined
  let readRefusal = false
  let unknown = false
  const groupData: V1['GroupDetails'] = {
    placementId: rows[0]!.placement.id, itemId: item.id, token: 'b'.repeat(64),
    memberCount: rows.length, quantity: group.quantity, byPurpose: group.byPurpose,
    details: defs.map(def => {
      const recorded = rows[0]!.details?.find(d => d.definitionId === def.id)
      return { definition: def, mixed: false, value: recorded?.value ?? null, display: recorded?.display ?? null }
    }),
    purchasedOn: { mixed: false, value: null },
    purchaseStore: { mixed: rows.length > 1, value: rows.length > 1 ? null : 'Shop' },
    records: null, recordCounts: { serialNumber: 0, modelNumber: 0, batchCode: 1, expiresOn: 0, purchase: 0, warranty: 0 },
  }
  const problem = (status: number, reason?: string) => new Response(JSON.stringify({ reason }), { status, headers: { 'Content-Type': 'application/json' } })
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request, url = new URL(req.url), path = url.pathname
    const segment = rows.find(row => path.includes('/placements/' + row.placement.id))
    const page = (data: unknown[], total = data.length) => json(data, 200, { requestId: 'fixture', page: Number(url.searchParams.get('page') ?? 1),
      pageSize: Number(url.searchParams.get('pageSize') ?? 24), totalCount: total })
    if (req.method !== 'GET') {
      const body = await req.json()
      writes.push({ path, id: segment?.placement.id ?? path.split('/').at(-2)!, body, version: req.headers.get('If-Match'), key: req.headers.get('Idempotency-Key') })
      if (unknown) throw new TypeError('Network failure')
      if (refuse) return problem(refuse, reason)
      if (path.endsWith('/undo')) return json({ changeId: writes.at(-1)!.id, source: { placementId: rows[0]!.placement.id, version: 6, quantity: 3 } })
      if (path.endsWith('/group-details')) {
        let left = body.quantity ?? group.quantity
        const changes = rows.flatMap(row => {
          if (left <= 0) return []
          const original = row.placement.quantity
          const units = Math.min(left, original)
          left -= units
          return [{ source: { placementId: row.placement.id, version: 5, quantity: units < original ? original - units : original },
            created: units < original ? { placementId: id(500), version: 1, quantity: units } : null }]
        })
        return json({ changeId: id(300 + writes.length), changes })
      }
      const original = segment!.placement.quantity
      const quantity = typeof body.quantity === 'number' ? body.quantity : original
      return json({ changeId: id(300 + writes.length), source: { placementId: segment!.placement.id, version: 5,
        quantity: quantity < original ? original - quantity : original },
        created: quantity < original ? { placementId: id(500 + writes.length), version: 1, quantity } : null })
    }
    if (path.endsWith('/stores')) return json(url.searchParams.get('q') ? [] : [
      { name: 'Fictional Market', useCount: 4 }, { name: 'Sample Goods', useCount: 2 },
    ])
    if (path.endsWith('/catalogue-items/' + item.id)) return json({ item, recordedQuantity: group.quantity, placementCount: rows.length, description: null, notes: null })
    if (path.endsWith('/catalogue-items/' + item.id + '/details')) return page(defs)
    if (path.endsWith('/placements')) {
      const size = Number(url.searchParams.get('pageSize') ?? 24)
      const start = (Number(url.searchParams.get('page') ?? 1) - 1) * size
      return page(rows.slice(start, start + size), rows.length)
    }
    const stock = (row: V1['SearchMatch']) => ({ placementId: row.placement.id, itemId: item.id, version: row.placement.version,
      quantity: row.placement.quantity, purpose: row.purpose, lot: null, assetId: null })
    if (path.endsWith('/stock')) return page(rows.filter(row => !url.searchParams.has('purpose') || row.purpose === url.searchParams.get('purpose')).map(match => ({ match, details: stock(match) })))
    if (segment) {
      if (path.endsWith('/group-details')) return readRefusal ? problem(409, 'group_limit') : json(groupData)
      if (path.endsWith('/group-members')) {
        const start = (Number(url.searchParams.get('page')) - 1) * 50
        return page(members.slice(start, start + 50).map(member => ({ ...member, version: 4 })), members.length)
      }
      if (path.endsWith('/stock-details')) return json(stock(segment))
      if (path.endsWith('/asset')) return json({ placementId: segment.placement.id, version: 4, quantity: 1,
        asset: serials.has(segment.placement.id) ? { id: id(900), serialNumber: serials.get(segment.placement.id), modelNumber: null } : null })
      if (path.endsWith('/warranty-policy')) return json({ placementId: segment.placement.id, version: 4, assetId: null, purchase: null, policy: null, estimatedExtendedExpiry: null })
      return json({ ...segment, displayGroup: { ...group, members: members.slice(0, 50), memberCount: members.length, membersTruncated: members.length > 50 } })
    }
    throw Error('Unexpected request ' + path)
  })
  return { inventory: createLocalApi(fetcher).forSession(session), rows, writes, fetcher, members, groupData, serials,
    refuse: (status: number, code?: string) => { refuse = status; reason = code },
    refuseRead: () => { readRefusal = true }, loseResponse: () => { unknown = true } }
}
async function selectMenu(row: Pick<DOMWrapper<Element>, 'get' | 'findAll'>, name: string) {
  await row.get('button[aria-haspopup="menu"]').trigger('click')
  await flushPromises()
  await row.findAll('[role="menuitem"]').find(item => item.text() === name)!.trigger('click')
  await flushPromises()
}
afterEach(() => { vi.unstubAllGlobals() })

describe('stock rows and details', () => {
  for (const segmentOnly of [false, true]) for (const chooseExisting of [false, true])
    it('saves free text or a suggestion in the existing detail write (segment: ' + segmentOnly + ', suggestion: ' + chooseExisting + ')', async () => {
      const f = fixture()
      const wrapper = mount(LocalSegmentDetails, { attachTo: document.body, props: { row: f.rows[0]!, inventory: f.inventory, segmentOnly } })
      try {
        await flushPromises()
        const store = wrapper.get<HTMLInputElement>('#segment-purchaseStore')
        // A segment can have an existing store. Clear the text first to browse the most used names.
        await store.setValue('')
        store.element.focus()
        await flushPromises()
        expect(wrapper.findAll('.suggest-field-list [role="option"]').map(option => option.text())).toEqual(['Fictional Market', 'Sample Goods'])
        const read = f.fetcher.mock.calls.map(([req]) => new URL((req as Request).url)).find(url => url.pathname.endsWith('/stores'))!
        expect(read.pathname).toContain('/groups/' + session.groupId + '/stores')
        expect(Object.fromEntries(read.searchParams)).toEqual({ q: '', limit: '8' })
        if (chooseExisting) {
          await wrapper.get('.suggest-field-list [role="option"]').trigger('click')
          expect(store.element.value).toBe('Fictional Market')
        } else {
          await store.setValue('  New Market  ')
          await vi.waitFor(() => expect(wrapper.get('.suggest-field-list [role="option"]').text()).toBe('Use "New Market"'))
          await store.trigger('blur')
        }
        expect(f.writes).toHaveLength(0)
        await wrapper.get('form').trigger('submit')
        await flushPromises()
        expect(f.writes).toHaveLength(1)
        expect(f.writes[0]).toMatchObject({
          path: expect.stringMatching(segmentOnly ? /\/details$/ : /\/group-details$/),
          body: { purchaseStore: chooseExisting ? 'Fictional Market' : 'New Market' },
          version: segmentOnly ? '"4"' : '"' + f.groupData.token + '"',
          key: expect.any(String),
        })
      } finally { wrapper.unmount() }
    })

  it('uses the server label and purpose counts even when filtered, expands actual units, preserves the existing filter', async () => {
    const f = fixture()
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false, stockFilters: { purpose: 'sale' } },
      global: { stubs: { LocalMediaGallery: true } }, attachTo: document.body })
    await flushPromises()
    const row = wrapper.get('.item-stock-row')
    expect(wrapper.findAll('.item-stock-row')).toHaveLength(1)
    expect(row.text()).toContain("USB-C cable")
    expect(row.text()).toContain("3', White, Braided")
    expect(row.text()).toContain('×4')
    expect(row.findAll('.item-use-pill').map(p => p.text())).toEqual(['For sale · 3', 'Household · 1'])
    const groupMenu = row.get('button[aria-haspopup="menu"]')
    await groupMenu.trigger('click')
    expect(row.findAll('[role="menuitem"]').map(b => b.text())).toEqual(['View', 'Go to place', 'Move', 'Details', 'Intended use & batch'])
    expect(row.findAll('[role="menuitem"]')[1]!.attributes('disabled')).toBeDefined()
    await row.get('[role="menu"]').trigger('keydown', { key: 'Escape' })
    expect(f.fetcher.mock.calls.some(([req]) => (req as Request).url.endsWith('/stock-details'))).toBe(false)
    await row.get('button.stock-chevron').trigger('click')
    await flushPromises()
    expect(row.findAll('.stock-unit-list li').map(n => n.text())).toHaveLength(4)
    expect(row.get('.stock-unit-list').text()).toContain("3' · White · Braided")
    expect(row.get('button.stock-chevron').attributes('aria-expanded')).toBe('true')
    expect(row.findAll('.stock-place-line')).toHaveLength(5)
    const singleMember = row.findAll('.stock-unit-list li')[3]!
    await singleMember.get('button[aria-haspopup="menu"]').trigger('click')
    expect(singleMember.findAll('[role="menuitem"]').map(b => b.text())).toEqual(['View', 'Go to place', 'Move', 'Details', 'Intended use & batch', 'Serial & model', 'Purchase & warranty'])
    await singleMember.get('[role="menu"]').trigger('keydown', { key: 'Escape' })
    await selectMenu(row.findAll('.stock-unit-list li')[1]!, 'Details')
    const dialog = wrapper.get('dialog')
    expect(dialog.text()).toContain('Unit 2')
    expect(dialog.find('#apply-detail-count').exists()).toBe(false)
    await dialog.get('#segment-purchaseStore').setValue('New shop')
    await dialog.get('form').trigger('submit')
    await flushPromises()
    expect(f.fetcher.mock.calls.some(([req]) => (req as Request).url.endsWith('/group-details'))).toBe(false)
    expect(f.writes[0]).toMatchObject({ path: expect.stringMatching(/\/details$/), id: f.rows[0]!.placement.id, body: { purchaseStore: 'New shop', quantity: 1 }, version: '"4"', key: expect.any(String) })
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(useToastStore().current?.message).toBe('Details saved')
    await useToastStore().runAction(useToastStore().current!.id)
    await flushPromises()
    expect(useToastStore().current?.message).toBe('Details restored')
    wrapper.unmount()
  })

  it('names expanded items by serial, recorded purchase date, then a fallback ordinal', async () => {
    const f = fixture([1, 1, 1])
    for (const row of f.rows) { row.details = []; row.displayGroup!.label = item.name }
    f.serials.set(f.rows[0]!.placement.id, 'A1B2-77')
    f.rows[1]!.purchasedOn = '2026-12-28'
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false },
      global: { stubs: { LocalMediaGallery: true } } })
    await flushPromises()
    await wrapper.get('.stock-chevron').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.stock-unit-list .stock-primary').map(button => button.attributes('aria-label')))
      .toEqual(['View Serial A1B2-77 ×1', 'View 28 Dec 2026 ×1', 'View Item 3 ×1'])
    wrapper.unmount()
  })

  it('uses the first 50 exact members then requests the next anchored member page', async () => {
    const f = fixture(Array.from({ length: 52 }, () => 1))
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false }, global: { stubs: { LocalMediaGallery: true } } })
    await flushPromises()
    await wrapper.get('button.stock-chevron').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.stock-unit-list li')).toHaveLength(50)
    await wrapper.get('[aria-label^="Show more,"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.stock-unit-list li')).toHaveLength(52)
    expect(wrapper.find('[aria-label^="Show more,"]').exists()).toBe(false)
    expect(f.fetcher.mock.calls.some(([req]) => (req as Request).url.includes('/group-members?page=2&pageSize=50'))).toBe(true)
    wrapper.unmount()
  })

  it('keeps one menu on a single item, links a real place, and uses the exact stock route for View', async () => {
    const f = fixture([1])
    const placeId = id(70)
    f.rows[0]!.placement.locationId = placeId
    f.rows[0]!.effectiveLocationId = placeId
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false },
      global: { stubs: { LocalMediaGallery: true } } })
    await flushPromises()
    const row = wrapper.get('.item-stock-row')
    expect(row.find('.stock-chevron').exists()).toBe(false)
    expect(row.findAll('button[aria-haspopup="menu"]')).toHaveLength(1)
    expect(row.get('.stock-place-link').attributes('href')).toBe('#/groups/' + session.groupId + '/locations/' + placeId)
    expect(wrapper.get('[aria-live="polite"]').text()).toBe('1 item in 1 place')
    await row.get('button[aria-haspopup="menu"]').trigger('click')
    expect(row.findAll('[role="menuitem"]').map(b => b.text())).toEqual(['View', 'Go to place', 'Move', 'Details', 'Intended use & batch', 'Serial & model', 'Purchase & warranty'])
    expect(row.findAll('[role="menuitem"]')[1]!.attributes('disabled')).toBeUndefined()
    await row.get('[role="menuitem"]').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('stockSelection')).toEqual([[f.rows[0]!.placement.id]])
    wrapper.unmount()
  })

  it('shows the boxed group menu and the box link without per-unit actions', async () => {
    const f = fixture()
    const box: V1['Container'] = { id: id(70), groupId: item.groupId, version: 1, number: 14, label: 'Cables',
      description: null, locationId: null, moveStatus: null, containerType: null, size: null, bodyColor: null,
      lidColor: null, storedFor: null, qrStatus: 'unlabelled', contentsStatus: 'unknown' }
    for (const match of f.rows) { match.container = box; match.placement.containerId = box.id }
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false },
      global: { stubs: { LocalMediaGallery: true } } })
    await flushPromises()
    const row = wrapper.get('.item-stock-row')
    expect(row.get('.stock-box-link').attributes('href')).toBe('#/groups/' + session.groupId + '/boxes/' + box.id)
    expect(wrapper.get('[aria-live="polite"]').text()).toBe('4 items in 1 place')
    await row.get('button[aria-haspopup="menu"]').trigger('click')
    expect(row.findAll('[role="menuitem"]').map(b => b.text())).toEqual(['View', 'Go to box', 'Move', 'Details', 'Intended use & batch'])
    await row.findAll('[role="menuitem"]')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.emitted('box')).toEqual([[box.id]])
    wrapper.unmount()
  })

  it('opens the group for choosing an exact item rather than moving an arbitrary member', async () => {
    const f = fixture()
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false },
      global: { stubs: { LocalMediaGallery: true } } })
    await flushPromises()
    const row = wrapper.get('.item-stock-row')
    await selectMenu(row, 'Move')
    expect(row.get('.stock-chevron').attributes('aria-expanded')).toBe('true')
    expect(row.text()).toContain('Choose an item to move')
    expect(wrapper.emitted('stockAction')).toBeUndefined()
    expect(f.writes).toHaveLength(0)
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
    expect(wrapper.get('#segment-purchaseStore').attributes('placeholder')).toBe('Mixed')
    expect(wrapper.text()).toContain('On 1 of 2')
    expect(f.fetcher.mock.calls.map(([req]) => new URL((req as Request).url).pathname)).toEqual([
      expect.stringMatching(/\/group-details$/),
    ])
    await wrapper.get('[aria-label="Clear, Old detail"]').trigger('click')
    if (!all) await wrapper.get('#apply-detail-count').setValue('2')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(f.writes).toHaveLength(1)
    expect(f.writes[0]).toMatchObject({ path: expect.stringMatching(/\/group-details$/), version: '"' + f.groupData.token + '"', key: expect.any(String) })
    expect(f.writes[0]!.body).toEqual({ details: [{ definitionId: defs[7]!.id, value: null }], ...(all ? {} : { quantity: 2 }) })
    expect(wrapper.emitted('completed')?.[0]).toEqual([id(301), 'Details saved'])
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
    const row = wrapper.get('.item-stock-row')
    const button = row.get('button[aria-haspopup="menu"]')
    ;(button.element as HTMLElement).focus()
    await selectMenu(row, 'Details')
    await wrapper.get('dialog').findAll('button').find(b => b.text() === 'Cancel')!.trigger('click')
    await flushPromises()
    expect(document.activeElement).toBe(button.element)
    await selectMenu(row, 'Details')
    await wrapper.get('#segment-purchaseStore').setValue('Shop')
    expect(wrapper.get('dialog button[type="submit"]').attributes('disabled')).toBeDefined()
    await wrapper.get('#segment-purchaseStore').setValue('New shop')
    f.refuse(412)
    f.groupData.token = 'c'.repeat(64)
    f.groupData.purchaseStore = { mixed: false, value: 'External shop' }
    f.groupData.purchasedOn = { mixed: false, value: '2026-12-01' }
    await wrapper.get('dialog form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('dialog').text()).toContain('Changed elsewhere. Reloaded.')
    expect(document.activeElement?.textContent).toBe('Changed elsewhere. Reloaded.')
    expect(wrapper.get('#segment-purchaseStore').element).toMatchObject({ value: 'New shop' })
    expect(f.writes).toHaveLength(1)
    expect(wrapper.get('#segment-purchasedOn').element).toMatchObject({ value: '2026-12-01' })
    expect(f.fetcher.mock.calls.filter(([req]) => (req as Request).method === 'GET' && (req as Request).url.endsWith('/group-details'))).toHaveLength(3)
    f.refuse(0)
    await wrapper.get('dialog form').trigger('submit')
    await flushPromises()
    expect(f.writes[1]).toMatchObject({ version: '"' + f.groupData.token + '"', body: { purchaseStore: 'New shop' } })
    expect(f.writes[1]!.key).not.toBe(f.writes[0]!.key)
    wrapper.unmount()
  })

  for (const refused of [true, false]) it('offers one group Undo, ' + (refused ? 'refused' : 'allowed'), async () => {
    const f = fixture()
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false },
      global: { stubs: { LocalMediaGallery: true } } })
    await flushPromises()
    await selectMenu(wrapper.get('.item-stock-row'), 'Details')
    await flushPromises()
    await wrapper.get('#segment-purchaseStore').setValue('New shop')
    await wrapper.get('dialog form').trigger('submit')
    await flushPromises()
    expect(wrapper.findAll('button').some(b => b.text() === 'Undo')).toBe(false)
    expect(useToastStore().current?.action?.label).toBe('Undo')
    expect(f.writes).toHaveLength(1)
    if (refused) f.refuse(409)
    await useToastStore().runAction(useToastStore().current!.id)
    expect(useToastStore().current?.message).toBe(refused ? "Can't undo. Changed since." : 'Details restored')
    expect(f.writes).toHaveLength(2)
    expect(f.writes[1]).toMatchObject({ path: expect.stringMatching(new RegExp('/detail-changes/' + id(301) + '/undo$')), key: expect.any(String) })
    wrapper.unmount()
  })

  it('clears a mixed field for all without sending other mixed values', async () => {
    const f = fixture()
    f.groupData.purchasedOn = { mixed: true, value: null }
    f.groupData.details[3] = { definition: defs[3]!, mixed: true, value: null, display: null }
    const wrapper = mount(LocalSegmentDetails, { props: { row: f.rows[0]!, inventory: f.inventory } })
    await flushPromises()
    expect(wrapper.get('#segment-' + defs[3]!.id).attributes('placeholder')).toBe('Mixed')
    expect(wrapper.get('#segment-purchasedOn').attributes('placeholder')).toBe('Mixed')
    await wrapper.get('[aria-label="Clear, Store"]').trigger('click')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(f.writes.map(w => w.body)).toEqual([{ purchaseStore: null }])
    wrapper.unmount()
  })

  it('renders the single-unit values supplied by the group read', async () => {
    const f = fixture([1])
    f.groupData.records = { asset: null, lot: null, purchase: null, policy: null, estimatedExtendedExpiry: null }
    f.groupData.recordCounts.batchCode = 0
    const wrapper = mount(LocalSegmentDetails, { props: { row: f.rows[0]!, inventory: f.inventory } })
    await flushPromises()
    expect(wrapper.get('.segment-readonly').text()).toContain('Not recorded')
    expect(wrapper.get('.segment-readonly').text()).not.toContain('On 0 of 1')
    expect(f.fetcher).toHaveBeenCalledTimes(1)
    expect(wrapper.find('#apply-detail-count').exists()).toBe(false)
    wrapper.unmount()
  })

  it('reloads a group without resurrecting a removed field or losing a surviving edit', async () => {
    const f = fixture()
    const wrapper = mount(LocalSegmentDetails, { props: { row: f.rows[0]!, inventory: f.inventory } })
    await flushPromises()
    await wrapper.get('#segment-' + defs[3]!.id).setValue('Condition edit')
    await wrapper.get('#segment-purchaseStore').setValue('Store edit')
    await wrapper.get('#apply-detail-count').setValue('2')
    f.refuse(412)
    f.groupData.details = f.groupData.details.filter(detail => detail.definition.id !== defs[3]!.id)
    f.groupData.token = 'e'.repeat(64)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('#segment-' + defs[3]!.id).exists()).toBe(false)
    expect(wrapper.get('#segment-purchaseStore').element).toMatchObject({ value: 'Store edit' })
    expect(wrapper.get('#apply-detail-count').element).toMatchObject({ value: '2' })
    f.refuse(0)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(f.writes[1]).toMatchObject({ body: { purchaseStore: 'Store edit', quantity: 2 }, version: '"' + f.groupData.token + '"' })
    wrapper.unmount()
  })

  it('does not open a form at the group member limit', async () => {
    const f = fixture()
    f.refuseRead()
    const wrapper = mount(LocalSegmentDetails, { props: { row: f.rows[0]!, inventory: f.inventory } })
    await flushPromises()
    expect(wrapper.text()).toContain('Too many rows to edit together. Expand the group to edit units.')
    expect(wrapper.find('form').exists()).toBe(false)
    expect(f.fetcher).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  for (const [reason, message] of [
    ['no_change', 'Nothing to change.'],
    ['measured_whole_only', 'Measured stock can only be changed as a whole.'],
    ['detail_archived', 'An archived detail takes no new values.'],
  ]) it('reports ' + reason + ' without repeating the write', async () => {
    const f = fixture()
    const wrapper = mount(LocalSegmentDetails, { props: { row: f.rows[0]!, inventory: f.inventory } })
    await flushPromises()
    await wrapper.get('#segment-purchaseStore').setValue('New store')
    f.refuse(409, reason)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain(message)
    expect(f.writes).toHaveLength(1)
    expect(wrapper.emitted('completed')).toBeUndefined()
    wrapper.unmount()
  })

  it('refreshes the stock list after an unknown outcome without writing twice or offering Undo', async () => {
    const f = fixture()
    const wrapper = mount(LocalItemInformation, { props: { itemId: item.id, inventory: f.inventory, locations: [], locationWarning: false },
      global: { stubs: { LocalMediaGallery: true } } })
    await flushPromises()
    await selectMenu(wrapper.get('.item-stock-row'), 'Details')
    await flushPromises()
    await wrapper.get('#segment-purchaseStore').setValue('New shop')
    f.loseResponse()
    await wrapper.get('dialog form').trigger('submit')
    await flushPromises()
    expect(f.writes).toHaveLength(1)
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(useToastStore().current?.message).toBe('Save not confirmed. Reloaded.')
    expect(useToastStore().current?.action).toBeUndefined()
    expect(f.fetcher.mock.calls.filter(([req]) => (req as Request).url.includes('/placements?'))).toHaveLength(2)
    wrapper.unmount()
  })

  for (const counted of [false, true]) it(counted ? 'sends a canonical counted v2 partial quantity' : 'edits measured stock as a whole without converting its exact quantity', async () => {
    const item2: V2['CatalogueItem'] = { ...item, upc: null, category: null, quantityUnit: counted ? 'count' : 'g' }
    const quantity = counted ? { unit: 'count' as const, amount: '12' } : { unit: 'g' as const, amount: '10.000001' }
    const zero = counted ? { unit: 'count' as const, amount: '0' } : { unit: 'g' as const, amount: '0.000000' }
    const segment: V2['SearchMatch'] = { item: item2, placement: { ...fixture([3]).rows[0]!.placement, containerId: null, locationId: null, notes: null, locationNote: null, quantity },
      purpose: null, container: null, effectiveLocationId: null, details: [],
      displayGroup: { key: 'b'.repeat(64), label: 'Flour', quantity, byPurpose: { household: zero, sale: zero, unassigned: quantity } } }
    const writes: unknown[] = []
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
      const req = request as Request, url = new URL(req.url)
      if (req.method === 'PATCH') {
        writes.push(await req.json())
        expect(url.pathname).toMatch(/\/group-details$/)
        return json({ changeId: id(900), changes: [{ source: { placementId: segment.placement.id, version: 5,
          quantity: counted ? { unit: 'count', amount: '10' } : quantity },
          created: counted ? { placementId: id(901), version: 1, quantity: { unit: 'count', amount: '2' } } : null }] })
      }
      if (url.pathname.endsWith('/group-details')) {
        const data: V2['GroupDetails'] = { placementId: segment.placement.id, itemId: item.id, token: 'd'.repeat(64), memberCount: 1, quantity,
          byPurpose: { household: zero, sale: zero, unassigned: quantity }, details: [],
          purchasedOn: { mixed: false, value: null }, purchaseStore: { mixed: false, value: null }, records: null,
          recordCounts: { serialNumber: 0, modelNumber: 0, batchCode: 0, expiresOn: 0, purchase: 0, warranty: 0 } }
        return json(data)
      }
      if (url.pathname.includes('/catalogue-items/')) return json([], 200, { page: 1, pageSize: 200, totalCount: 0 })
      if (url.pathname.endsWith('/stock-details')) return json({ placementId: segment.placement.id, itemId: item.id, version: 4, quantity, purpose: null, assetId: null, lot: null })
      return json({ ...segment, displayGroup: { ...segment.displayGroup, members: [{ placementId: segment.placement.id, quantity, purpose: null }], memberCount: 1, membersTruncated: false } })
    })
    const wrapper = mount(LocalSegmentDetails, { props: { row: segment, inventory: createCandidateV2Api(fetcher).forSession(session) } })
    await flushPromises()
    if (counted) await wrapper.get('#apply-detail-count').setValue('02')
    else {
      expect(wrapper.text()).toContain('Whole row')
      expect(wrapper.find('#apply-detail-count').exists()).toBe(false)
    }
    await wrapper.get('#segment-purchaseStore').setValue('Market')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(writes).toEqual([{ purchaseStore: 'Market', ...(counted ? { quantity: { unit: 'count', amount: '2' } } : {}) }])
    wrapper.unmount()
  })
})
