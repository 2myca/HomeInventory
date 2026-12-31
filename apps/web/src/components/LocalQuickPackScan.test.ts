import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalPackingCapture from './LocalPackingCapture.vue'
import LocalCameraScanner from './LocalCameraScanner.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'
import { labelCode } from '../labelCode'

// Phase 3a-1: scanning moved from the old quick-pack form into the quick
// capture sheet. Same safety rules: exact GET-only lookups, never an
// implicit selection, a scanned box lists only its actual stock.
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
function fixture(barcodeMatches = [item], stockPages: LocalInventory['SearchMatch'][][] = [[match]], exactStock: LocalInventory['SearchMatch'][] = [match], lookup?: LocalInventory['BarcodeLookup']) {
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const url = new URL(req.url)
    const page = (data: unknown[]) => json({ data, meta: { requestId: 'fixture', page: 1, pageSize: 16, totalCount: data.length } })
    const envelope = (data: unknown) => json({ data, meta: { requestId: 'fixture' } })
    if (url.pathname.endsWith('/lookup') && lookup) return envelope(lookup)
    if (url.pathname.endsWith('/labels/resolve')) return envelope({ kind: 'container', container: url.searchParams.get('code') === labelCode('container', box) ? box : sourceBox })
    if (url.pathname.endsWith('/catalogue-items/by-barcode')) return page(url.searchParams.get('q') === '000123' ? barcodeMatches : [])
    if (url.pathname.endsWith('/catalogue-items')) return page([item, unrelated])
    if (url.pathname.endsWith('/containers/' + sourceBox.id + '/stock')) {
      const number = Number(url.searchParams.get('page') || 1)
      return json({ data: stockPages[number - 1] ?? [], meta: { requestId: 'fixture', page: number, pageSize: 16, totalCount: (stockPages.length - 1) * 16 + (stockPages.at(-1)?.length ?? 0) } })
    }
    if (url.pathname.endsWith('/catalogue-items/' + item.id + '/placements')) return page(exactStock)
    if (url.pathname.match(/\/catalogue-items\/[^/]+\/placements$/)) return page([])
    if (url.pathname.endsWith('/transfer') && req.method === 'POST') return envelope({ remaining: placement, destination: placement })
    throw new Error('Unexpected request: ' + url.pathname)
  })
  const wrapper = mount(LocalPackingCapture, { props: { box, sessionId: id(9), sessionLocked: false, locations: [], areaId: null, start: 'scan', photoFile: null,
    inventory: createLocalApi(fetcher).forSession(session) }, global: { stubs: { LocalCameraScanner: true } } })
  const requests = () => fetcher.mock.calls.map(([request]) => request as Request)
  const enter = async (code: string) => {
    await wrapper.get('#selector-code').setValue(code)
    await wrapper.get('form:has(#selector-code)').trigger('submit')
    await flushPromises()
  }
  const scan = async (code: string) => {
    await wrapper.get('[aria-label="Scan barcode or box label"]').trigger('click')
    await enter(code)
  }
  const submit = () => wrapper.get('.comb-capture-form button[type=submit]')
  const stockOptions = () => wrapper.findAll('[role="option"]').filter(option => option.text().includes('Moves it from there'))
  return { wrapper, requests, scan, enter, submit, stockOptions, fetcher }
}

describe('packing scan selection', () => {
  it('uses an exact numeric lookup, shows its stock and type rows, and selects nothing without a tap', async () => {
    const f = fixture()
    await flushPromises()
    await f.enter('000123')
    expect(f.wrapper.get('[aria-label="Barcode filter"]').text()).toContain('000123')
    expect(f.wrapper.findAll('[role="option"]').map(option => option.find('span').text())).toEqual(['Cable ×5 · Box 17 · Source · Location not recorded', 'Cable · add another'])
    expect(f.submit().attributes('disabled')).toBeDefined()
    expect(f.requests().some(req => new URL(req.url).pathname.endsWith('/catalogue-items/by-barcode') &&
      new URL(req.url).searchParams.get('q') === '000123')).toBe(true)
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
  it('preselects exactly one matching type only when it has no stock, without saving', async () => {
    const f = fixture([item], [[]], [])
    await flushPromises()
    await f.enter('000123')
    expect(f.wrapper.get('.comb-capture-choice').text()).toContain('Cable · add another')
    expect(f.submit().attributes('disabled')).toBeUndefined()
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
  it('keeps duplicate exact matches selectable and offers creation with the barcode only once a name is typed', async () => {
    const f = fixture([item, duplicate])
    await flushPromises()
    await f.enter('000123')
    expect(f.wrapper.findAll('[role=option]').filter(option => option.text().includes('add another'))).toHaveLength(2)
    expect(f.submit().attributes('disabled')).toBeDefined()
    await f.wrapper.findAll('[role=option]').find(option => option.text().includes('Other cable · add another'))!.trigger('click')
    expect(f.wrapper.get('.comb-capture-choice').text()).toContain('Other cable · add another')
    await f.scan('000999')
    expect(f.wrapper.find('.comb-capture-choice').exists()).toBe(false)
    expect(f.wrapper.findAll('[role=option]').some(option => option.text().startsWith('+ New item'))).toBe(false)
    expect(f.wrapper.text()).toContain('Type a name')
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
  it('scopes a scanned source box to actual stock, never selects a unit implicitly', async () => {
    const f = fixture()
    await flushPromises()
    await f.enter(labelCode('container', box))
    expect(f.wrapper.text()).toContain("That's the box you're packing")
    await f.enter(labelCode('container', sourceBox))
    expect(f.wrapper.get('[aria-label="Stock box filter"]').text()).toContain('Box 17')
    expect(f.wrapper.get('#capture-what').attributes('role')).toBe('combobox')
    expect(f.stockOptions()).toHaveLength(1)
    expect(f.wrapper.text()).toContain('Cable ×5 · Box 17')
    expect(f.submit().attributes('disabled')).toBeDefined()
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    await f.stockOptions()[0]!.trigger('click')
    expect(f.submit().attributes('disabled')).toBeUndefined()
    await f.wrapper.findAll('button').find(button => button.text() === 'Clear box filter')!.trigger('click')
    await flushPromises()
    expect(f.wrapper.find('[aria-label="Stock box filter"]').exists()).toBe(false)
    expect(f.submit().attributes('disabled')).toBeDefined()
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
  it('searches scoped source pages beyond the first batch and selects the exact placement version', async () => {
    const target = { ...match, item: { ...item, name: 'Tent peg', upc: '000987' },
      placement: { ...placement, id: id(19), version: 11, quantity: 2 } }
    const f = fixture([item], [[match], [match], [match], [match], [target]])
    await flushPromises()
    await f.enter(labelCode('container', sourceBox))
    await f.wrapper.get('#capture-what').setValue('Tent peg')
    await f.wrapper.get('#capture-what').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(f.stockOptions()).toHaveLength(0)
    expect(f.wrapper.text()).toContain('No matching stock on these box pages.')
    expect(f.wrapper.text()).toContain('Box pages 1–4 of 5')
    await f.wrapper.get('[aria-label="Box stock pages"]').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(f.stockOptions()[0]!.text()).toContain('Tent peg')
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    await f.wrapper.get('#capture-what').trigger('keydown', { key: 'ArrowDown' })
    await f.wrapper.get('#capture-what').trigger('keydown', { key: 'Enter' })
    expect(f.wrapper.get('.comb-capture-choice').text()).toContain('Tent peg')
    await f.wrapper.get('#capture-quantity').setValue('2')
    await f.wrapper.get('.comb-capture-form').trigger('submit')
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
    await f.enter(labelCode('container', sourceBox))
    await f.scan('000987')
    expect(f.wrapper.get('[aria-label="Stock box filter"]').text()).toContain('Box 17')
    expect(f.wrapper.get('[aria-label="Barcode filter"]').text()).toContain('000987')
    expect(f.stockOptions()).toHaveLength(1)
    expect(f.submit().attributes('disabled')).toBeDefined()
    expect(f.requests().some(req => new URL(req.url).pathname.endsWith('/catalogue-items/by-barcode'))).toBe(false)
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })

  it('rejects foreign stock and invalidates the selected placement on search edit', async () => {
    const f = fixture()
    await flushPromises()
    await f.enter(labelCode('container', sourceBox))
    await f.stockOptions()[0]!.trigger('click')
    expect(f.submit().attributes('disabled')).toBeUndefined()
    f.fetcher.mockResolvedValueOnce(json({ data: [{ ...match, placement: { ...placement, groupId: id(99) } }], meta: { requestId: 'fixture', page: 1, pageSize: 16, totalCount: 1 } }))
    await f.wrapper.get('#capture-what').setValue('Cable')
    await f.wrapper.get('#capture-what').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(f.wrapper.text()).toContain('Recorded stock could not be loaded.')
    expect(f.submit().attributes('disabled')).toBeDefined()
    await f.wrapper.get('.comb-capture-form').trigger('submit')
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })

  it('routes decoded QR values through the same authorized selection', async () => {
    const f = fixture()
    await flushPromises()
    f.wrapper.getComponent(LocalCameraScanner).vm.$emit('code', labelCode('container', sourceBox))
    await flushPromises()
    expect(f.wrapper.get('[aria-label="Stock box filter"]').text()).toContain('Box 17')
    expect(f.requests().every(req => req.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
})

it('shows an online suggestion for an unknown barcode, edits its name without saving, and calls lookup once', async () => {
  const f = fixture([], [], [], {
    code: '0036000291452', source: 'openfoodfacts', cached: false,
    household: { types: [], typeCount: 0, stock: [], stockCount: 0 }, global: [],
    suggestion: { name: 'Sample oats', brand: 'Sample brand', quantity: '400 g' },
    attribution: { text: 'Open Food Facts', url: 'https://world.openfoodfacts.org/product/0036000291452', licenseUrl: 'https://opendatacommons.org/licenses/odbl/' },
    attempts: [{ provider: 'openfoodfacts', outcome: 'hit' }],
  })
  await flushPromises()
  await f.enter('036000291452')
  expect(f.wrapper.get('.barcode-suggestion').text()).toContain('Sample oats · Sample brand · 400 g')
  await f.wrapper.get('.barcode-suggestion button').trigger('click')
  expect((f.wrapper.get('#capture-new-name').element as HTMLInputElement).value).toContain('Sample oats')
  await f.wrapper.get('#capture-new-name').setValue('Edited name')
  expect(f.wrapper.get('.comb-capture-choice').text()).toContain('Edited name')
  expect(f.requests().filter(req => req.url.endsWith('/lookup'))).toHaveLength(1)
  expect(f.requests().every(req => req.method === 'GET')).toBe(true)
  f.wrapper.unmount()
})

it('returns all household equivalents without auto-selecting one', async () => {
  const types = [item, duplicate].map(row => ({ ...row, upc: '0036000291452', barcodes: ['0036000291452'] }))
  const f = fixture([], [], [], {
    code: '0036000291452', source: 'household', cached: false,
    household: { types, typeCount: 2, stock: [], stockCount: 0 }, global: [], suggestion: null, attribution: null,
    attempts: [{ provider: 'household', outcome: 'hit' }],
  })
  await flushPromises()
  await f.enter('036000291452')
  expect(f.wrapper.findAll('[role=option]').filter(option => option.text().includes('add another'))).toHaveLength(2)
  expect(f.submit().attributes('disabled')).toBeDefined()
  expect(f.wrapper.find('.barcode-suggestion').exists()).toBe(false)
  f.wrapper.unmount()
})
