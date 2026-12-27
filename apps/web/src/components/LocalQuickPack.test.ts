import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import LocalQuickPack from './LocalQuickPack.vue'
import LocalPackingCapture from './LocalPackingCapture.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'
import { usePackingStore } from '../stores/packing'
import { useToastStore } from '../stores/toasts'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const garage: LocalInventory['Location'] = { id: id(33), groupId: session.groupId, version: 1, name: 'Garage', parentId: null }
const box: LocalInventory['Container'] = {
  id: id(3), groupId: session.groupId, number: 43, version: 1, label: 'Linen', description: null,
  locationId: garage.id, moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null,
  storedFor: null, qrStatus: null, contentsStatus: null,
}
const otherBox = { ...box, id: id(4), number: 44, label: 'Other' }
const thirdBox = { ...box, id: id(7), number: 45, label: 'Third' }
function sessionBox(record = box, closed = false): LocalInventory['PackingSessionBox'] { return { box: record, openedAt: null, state: closed ? 'closed' : 'packing', packingBy: [{ accountId: session.accountId, displayName: 'Alex' }], closed: closed ? { at: '2026-12-23T00:00:00Z', byName: 'Alex' } : null, itemKinds: 1, countedUnits: 6 } }
const lantern: LocalInventory['CatalogueItem'] = { id: id(5), groupId: session.groupId, version: 1, name: 'Lantern', upc: null, category: null }
const blanket: LocalInventory['CatalogueItem'] = { id: id(6), groupId: session.groupId, version: 1, name: 'Wool blanket', upc: null, category: null }
const packed = (n: number, item: LocalInventory['CatalogueItem'], quantity: number): LocalInventory['SearchMatch'] => ({
  item, container: box, effectiveLocationId: garage.id,
  placement: { id: id(n), groupId: session.groupId, version: 1, itemId: item.id, containerId: box.id, locationId: null, locationNote: null, quantity, notes: null },
})
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
const envelope = (data: unknown) => json({ data, meta: { requestId: 'fixture' } })
const page = (data: unknown[]) => json({ data, meta: { requestId: 'fixture', page: 1, pageSize: 10, totalCount: data.length } })

function fixture() {
  const state = {
    session: { sessionId: id(9), activeBoxId: box.id, area: null, boxes: [sessionBox()] } as LocalInventory['PackingSession'],
    contents: [packed(40, lantern, 5), packed(41, lantern, 1)],
    additions: [] as LocalInventory['PackingAddition'][],
    undoStatus: 200,
    galleryVersion: 1,
    uploadStatus: 200,
  }
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const url = new URL(req.url)
    if (url.pathname.endsWith('/packing-session')) return envelope(state.session)
    if (url.pathname.endsWith('/packing-session/area')) {
      const body = await req.clone().json()
      state.session = { ...state.session, area: body.locationId ? garage : null }
      return envelope(state.session)
    }
    if (url.pathname.endsWith('/packing-session/active') || url.pathname.endsWith('/packing-session/boxes')) {
      const body = await req.clone().json()
      if (!state.session.boxes.some(entry => entry.box.id === body.containerId)) {
        const record = [box, otherBox, thirdBox].find(entry => entry.id === body.containerId)!
        state.session = { ...state.session, boxes: [...state.session.boxes, sessionBox(record)] }
      }
      state.session = { ...state.session, activeBoxId: body.containerId }
      return envelope(state.session)
    }
    if (url.pathname.endsWith('/packing-session/finish')) {
      state.session = { sessionId: null, area: null, activeBoxId: null, boxes: [] }
      return envelope(state.session)
    }
    if (url.pathname.endsWith('/close')) {
      const target = url.pathname.split('/').at(-2)
      const boxes = state.session.boxes.filter(entry => entry.box.id !== target)
      state.session = { ...state.session, boxes, activeBoxId: boxes[0]?.box.id ?? null, sessionId: boxes.length ? id(9) : null }
      return envelope(state.session)
    }
    if (url.pathname.endsWith('/packing-states')) return envelope(state.session.boxes.map(({ box: record, openedAt: _, ...entry }) => ({ ...entry, containerId: record.id })))
    if (url.pathname.endsWith('/packing-state')) return envelope({ ...sessionBox(otherBox), containerId: otherBox.id })
    if (url.pathname.endsWith('/containers/' + box.id)) return envelope(box)
    if (url.pathname.endsWith('/containers/' + box.id + '/stock')) {
      const etag = '"' + state.contents.map(row => row.placement.id + ':' + row.placement.quantity).join(',') + '"'
      if (req.headers.get('If-None-Match') === etag) return new Response(null, { status: 304, headers: { ETag: etag } })
      return new Response(JSON.stringify({ data: state.contents, meta: { requestId: 'fixture', page: 1, pageSize: 200, totalCount: state.contents.length } }), { headers: { 'Content-Type': 'application/json', ETag: etag } })
    }
    if (url.pathname.endsWith('/stock')) return page([])
    if (url.pathname.endsWith('/containers')) return page([box, otherBox, thirdBox])
    if (url.pathname.endsWith('/transfer')) {
      const body = await req.clone().json()
      state.additions.unshift({ id: id(71), kind: 'transfer_out', containerId: box.id, itemCategory: null, itemId: lantern.id,
        itemName: lantern.name, quantity: body.quantity, occurredAt: '2026-12-23T00:00:00Z', undoneAt: null })
      return envelope({ remaining: null, destination: state.contents[0]!.placement })
    }
    if (url.pathname.endsWith('/additions')) return page(state.additions)
    if (url.pathname.endsWith('/undo')) {
      if (state.undoStatus !== 200) return json({ code: 'CONFLICT', message: 'Changed' }, state.undoStatus)
      return envelope({ additionId: id(70), undoneAt: '2026-12-20T00:00:00Z' })
    }
    if (url.pathname.includes('/media-links/item/')) {
      if (req.method === 'PATCH') {
        if (state.uploadStatus !== 200) return json({ code: 'UNAVAILABLE', message: 'Down' }, state.uploadStatus)
        state.galleryVersion++
        return envelope({ version: state.galleryVersion, mediaId: id(80) })
      }
      return json({ data: { version: state.galleryVersion, photos: [] }, meta: { requestId: 'fixture', page: 1, pageSize: 1, totalCount: 0 } })
    }
    if (url.pathname.endsWith('/catalogue-items')) return page([lantern, blanket])
    throw new Error('Unexpected request: ' + req.method + ' ' + url.pathname)
  })
  const wrapper = mount(LocalQuickPack, { props: { box, sessionId: id(9), locations: [garage], finishing: false, packingError: '',
    accountId: session.accountId, inventory: createLocalApi(fetcher).forSession(session) }, global: { stubs: { LocalCameraScanner: true } } })
  usePackingStore().session = state.session
  const requests = () => fetcher.mock.calls.map(([request]) => request as Request)
  const stockReads = () => requests().filter(request => new URL(request.url).pathname.endsWith('/stock')).length
  // Simulate a confirmed save from the quick capture sheet; its own tests cover the writes.
  const save = async (saved: { item: LocalInventory['CatalogueItem']; amount: number; kind?: 'acquire' | 'transfer'; photo?: string | null; created?: boolean; wasClosed?: boolean }) => {
    await wrapper.findAll('button').find(button => button.text().includes('Add item'))!.trigger('click')
    await flushPromises()
    state.contents = [...state.contents, packed(42, saved.item, saved.amount)]
    state.additions = [{ id: id(70), kind: saved.kind ?? 'acquire', itemId: saved.item.id, itemName: saved.item.name, quantity: saved.amount, occurredAt: '2026-12-20T00:00:00Z', undoneAt: null }, ...state.additions]
    wrapper.getComponent(LocalPackingCapture).vm.$emit('saved', { kind: saved.kind ?? 'acquire', item: saved.item, amount: saved.amount, photo: saved.photo ?? null, created: !!saved.created, boxId: box.id, wasClosed: !!saved.wasClosed })
    await flushPromises()
  }
  return { wrapper, state, requests, stockReads, save, toast: useToastStore() }
}

describe('packing screen', () => {
  beforeEach(() => localStorage.clear())
  it('disables Retry for an expired persisted request until a successful review', async () => {
    const key = 'comb.packing.session.v1:' + [session.accountId, session.groupId, id(9)].join(':')
    localStorage.setItem(key, JSON.stringify({ pending: { kind: 'undo', pathIds: [id(70)],
      body: { packingSessionId: id(9) }, ifMatch: null, idempotencyKey: id(80), label: 'Undid item',
      startedAt: Date.now() - 24 * 60 * 60 * 1000 } }))
    const f = fixture()
    await flushPromises()
    expect(f.wrapper.text()).toContain("An earlier save couldn't be confirmed")
    expect(f.wrapper.text()).toContain('The safe retry window ended')
    const retry = f.wrapper.get('[aria-label="Packing actions"]').findAll('button').find(button => button.text() === 'Retry')!
    expect(retry.attributes('disabled')).toBeDefined()
    expect(f.requests().every(request => request.method === 'GET')).toBe(true)
    await f.wrapper.get('[aria-label="Packing actions"]').findAll('button').find(button => button.text() === 'Review')!.trigger('click')
    await flushPromises()
    expect(usePackingStore().pending).toBeNull()
    expect(f.wrapper.get('[aria-label="Packing actions"]').text()).toContain('Add item')
    f.wrapper.unmount()
  })

  it('moves one selected source to another box with its own version and receipt key', async () => {
    const f = fixture()
    await flushPromises()
    await f.wrapper.get('[aria-label="More actions for Lantern"]').trigger('click')
    await f.wrapper.findAll('[role="menuitem"]').find(button => button.text() === 'Move to another box')!.trigger('click')
    await flushPromises()
    await f.wrapper.get('input[name="pack-source"]').setValue(true)
    await f.wrapper.get('#pack-row-destination').trigger('focus')
    const options = f.wrapper.findAll('[role="option"]')
    expect(options.map(row => row.text())).toEqual(['Box 44 · Other', 'Box 45 · Third'])
    await options[0]!.trigger('click')
    await f.wrapper.findAll('button').find(button => button.text() === 'Move')!.trigger('click')
    await flushPromises()
    const request = f.requests().find(row => row.method === 'POST' && new URL(row.url).pathname.endsWith('/transfer'))!
    expect(request.url).toContain('/placements/' + id(40) + '/transfer')
    expect(request.headers.get('If-Match')).toBe('"1"')
    expect(request.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await request.json()).toEqual({ quantity: 1, containerId: id(4), packingSessionId: id(9) })
    expect(f.toast.current?.message).toContain('Box 44')
    expect(f.toast.current?.action?.label).toBe('Undo')
    f.wrapper.unmount()
  })

  it.each([true, false])('sets stock aside with packing area already set = %s', async hasArea => {
    const f = fixture()
    await flushPromises()
    const store = usePackingStore()
    if (hasArea) { f.state.session = { ...f.state.session, area: garage }; store.session = f.state.session }
    await flushPromises()
    await f.wrapper.get('[aria-label="More actions for Lantern"]').trigger('click')
    await f.wrapper.findAll('[role="menuitem"]').find(button => button.text().startsWith('Set aside'))!.trigger('click')
    await flushPromises()
    await f.wrapper.get('input[name="pack-source"]').setValue(true)
    if (!hasArea) {
      await f.wrapper.get('#pack-row-destination').trigger('focus')
      await f.wrapper.get('[role="option"]').trigger('click')
      await f.wrapper.get('input[type="checkbox"]').setValue(true)
    }
    await f.wrapper.findAll('button').find(button => button.text() === 'Set aside')!.trigger('click')
    await flushPromises()
    const request = f.requests().find(row => row.method === 'POST' && new URL(row.url).pathname.endsWith('/transfer'))!
    expect(request.headers.get('Idempotency-Key')).toBeTruthy()
    expect(request.headers.get('If-Match')).toBe('"1"')
    expect(await request.json()).toEqual({ quantity: 1, locationId: garage.id, packingSessionId: id(9) })
    expect(store.areaId).toBe(garage.id)
    expect(f.toast.current?.action?.label).toBe('Undo')
    f.wrapper.unmount()
  })

  it('opens the existing item details route through the parent', async () => {
    const f = fixture()
    await flushPromises()
    await f.wrapper.get('[aria-label="More actions for Lantern"]').trigger('click')
    await f.wrapper.findAll('[role="menuitem"]').find(button => button.text() === 'Details')!.trigger('click')
    await flushPromises()
    expect(f.wrapper.emitted('details')).toEqual([[lantern.id, undefined]])
    f.wrapper.unmount()
  })

  it('shows the active box with contents grouped per item and the thumb-zone actions', async () => {
    const f = fixture()
    await flushPromises()
    expect(f.wrapper.get('.comb-pack-box h2').text()).toBe('Linen')
    expect(f.wrapper.get('.comb-pack-box .box-number-large').text()).toBe('43')
    expect(f.wrapper.get('.comb-pack-box').text()).toContain('6 items · 1 kind')
    expect(f.wrapper.get('.comb-pack-box').text()).toContain('Garage')
    const panel = f.wrapper.get('[role="tabpanel"]')
    expect(panel.attributes('aria-labelledby')).toBe(f.wrapper.get('[role="tab"][aria-selected="true"]').attributes('id'))
    expect(f.wrapper.get('.comb-pack-header').findAll('button').map(button => button.text()).slice(-2)).toEqual(['Pause', 'Finish packing'])
    const rows = f.wrapper.findAll('.comb-pack-row')
    expect(rows).toHaveLength(1)
    expect(rows[0]!.text()).toContain('Lantern')
    expect(rows[0]!.get('.comb-pack-row-qty').text()).toBe('×6')
    const bar = f.wrapper.get('[aria-label="Packing actions"]').findAll('button')
    expect(bar.map(button => button.text())).toEqual(['Add item', 'Scan', 'Done with this box'])
    expect(bar.map(button => button.classes()[0])).toEqual(['comb-pack-action', 'local-scan-action', 'local-primary'])
    f.wrapper.unmount()
  })

  it('shows an Undo toast after a save and undoes it with the guarded endpoint and its own key', async () => {
    const f = fixture()
    await flushPromises()
    await f.save({ item: blanket, amount: 1, created: true })
    expect(f.toast.current?.message).toBe('Wool blanket → Box 43')
    expect(f.toast.current?.action?.label).toBe('Undo')
    expect(f.wrapper.findAll('.comb-pack-row').map(row => row.find('.comb-pack-row-name').text())).toEqual(['Lantern', 'Wool blanket'])
    expect(f.wrapper.get('.comb-pack-row-new').text()).toContain('New · add details')
    await f.toast.runAction(f.toast.current!.id)
    await flushPromises()
    const undo = f.requests().find(request => request.method === 'POST' && new URL(request.url).pathname.endsWith('/undo'))!
    expect(new URL(undo.url).pathname).toContain('/packing-additions/' + id(70) + '/undo')
    expect(undo.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await undo.json()).toEqual({ packingSessionId: id(9) })
    expect(f.toast.current?.message).toBe('Undid 1 × Wool blanket.')
    f.wrapper.unmount()
  })

  it('says "Changed by someone else" when undo is refused because the stock changed, then refreshes', async () => {
    const f = fixture()
    await flushPromises()
    await f.save({ item: blanket, amount: 2 })
    expect(f.toast.current?.message).toBe('2 × Wool blanket → Box 43')
    f.state.undoStatus = 409
    const before = f.stockReads()
    await f.toast.runAction(f.toast.current!.id)
    await flushPromises()
    expect(f.toast.current?.message).toBe("Changed by someone else. Can't undo.")
    expect(f.stockReads()).toBeGreaterThan(before)
    expect(f.wrapper.find('[role="alert"].alert').exists()).toBe(false)
    expect(f.wrapper.get('[aria-label="Packing actions"]').text()).toContain('Add item')
    f.wrapper.unmount()
  })

  it('keeps the saved item when the photo upload fails and offers Retry photo', async () => {
    const f = fixture()
    await flushPromises()
    f.state.uploadStatus = 503
    await f.save({ item: blanket, amount: 1, photo: '/9j/2Q==' })
    f.toast.dismiss(f.toast.current!.id)
    expect(f.toast.current?.message).toBe('Saved without photo')
    expect(f.toast.current?.action?.label).toBe('Retry photo')
    expect(f.wrapper.findAll('.comb-pack-row').some(row => row.text().includes('Wool blanket'))).toBe(true)
    f.state.uploadStatus = 200
    await f.toast.runAction(f.toast.current!.id)
    await flushPromises()
    const uploads = f.requests().filter(request => request.method === 'PATCH')
    expect(uploads).toHaveLength(2)
    expect(uploads[1]!.headers.get('If-Match')).toBe('"1"')
    expect(await uploads[1]!.json()).toEqual({ action: 'upload', title: 'Wool blanket', image: '/9j/2Q==', visibility: 'household' })
    f.wrapper.unmount()
  })

  it.each([true, false])('only informs that a prior Closed box reopened (Closed=%s)', async wasClosed => {
    const f = fixture()
    await flushPromises()
    await f.save({ item: blanket, amount: 1, wasClosed })
    expect(f.toast.current?.action?.label).toBe('Undo')
    f.toast.dismiss(f.toast.current!.id)
    if (wasClosed) expect(f.toast.current?.message).toBe('Box 43 reopened')
    else expect(f.toast.current).toBeUndefined()
    f.wrapper.unmount()
  })

  it('keeps displayed stock on 304 and sends ETag only on the stock poll', async () => {
    const f = fixture()
    await flushPromises()
    window.dispatchEvent(new Event('focus'))
    await flushPromises()
    const reads = f.requests().filter(request => request.url.endsWith('/stock?page=1&pageSize=200') || new URL(request.url).pathname.endsWith('/stock'))
    expect(reads.length).toBeGreaterThan(1)
    expect(reads.at(-1)?.headers.get('If-None-Match')).toBeTruthy()
    expect(f.requests().filter(request => new URL(request.url).pathname.endsWith('/packing-states')).at(-1)?.headers.get('If-None-Match')).toBeNull()
    expect(f.wrapper.get('.comb-pack-row-qty').text()).toBe('×6')
    expect(f.wrapper.find('.comb-pack-updated').exists()).toBe(false)
    expect(f.wrapper.find('[role="alert"]').exists()).toBe(false)
    f.wrapper.unmount()
  })

  it('marks rows changed by someone else as Updated on refresh', async () => {
    const f = fixture()
    await flushPromises()
    expect(f.wrapper.find('.comb-pack-updated').exists()).toBe(false)
    f.state.contents = [packed(40, lantern, 4)]
    window.dispatchEvent(new Event('focus'))
    await flushPromises()
    expect(f.wrapper.get('.comb-pack-updated').text()).toBe('Updated')
    expect(f.wrapper.get('.comb-pack-row-qty').text()).toBe('×4')
    f.wrapper.unmount()
  })

  it('stores the optional packing area without changing the box location', async () => {
    const f = fixture()
    await flushPromises()
    await f.wrapper.get('.comb-pack-area').trigger('click')
    await f.wrapper.get('#pack-area').trigger('focus')
    await f.wrapper.get('[role="listbox"][aria-label="Area"] [role="option"]').trigger('click')
    await flushPromises()
    expect(f.wrapper.get('.comb-pack-area').text()).toContain('Packing from Garage')
    const write = f.requests().find(request => request.method === 'POST')!
    expect(new URL(write.url).pathname).toContain('/packing-session/area')
    expect(await write.json()).toEqual({ expectedSessionId: id(9), locationId: garage.id })
    expect(write.headers.get('Idempotency-Key')).toBeNull()
    f.wrapper.unmount()
  })

  it('opens another box from +, uses the overflow sheet, and switches active in-place', async () => {
    const width = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(440)
    const f = fixture()
    try {
      await flushPromises()
      await f.wrapper.get('[aria-label="Open a box"]').trigger('click')
      await flushPromises()
      await f.wrapper.get('#open-packing-box').trigger('focus')
      await f.wrapper.findAll('[role="option"]').find(row => row.text().includes('Other'))!.trigger('click')
      await flushPromises()
      expect(f.wrapper.get('.comb-pack-box h2').text()).toBe('Other')
      await f.wrapper.get('[aria-label="Open a box"]').trigger('click')
      await flushPromises()
      await f.wrapper.get('#open-packing-box').trigger('focus')
      await f.wrapper.findAll('[role="option"]').find(row => row.text().includes('Third'))!.trigger('click')
      await flushPromises()
      expect(f.wrapper.get('[role="tab"][aria-selected="true"]').attributes('aria-label')).toContain('Box 45')
      expect(f.wrapper.get('.comb-pack-tab-more').text()).toBe('+2 more')
      await f.wrapper.get('.comb-pack-tab-more').trigger('click')
      expect(f.wrapper.get('dialog[open]').findAll('.comb-box-chip')).toHaveLength(3)
      await f.wrapper.get('dialog[open]').findAll('.comb-box-chip')[0]!.trigger('click')
      await flushPromises()
      expect(f.wrapper.get('.comb-pack-box h2').text()).toBe('Linen')
      expect(f.wrapper.find('dialog[open]').exists()).toBe(false)
      expect(f.wrapper.get('[role="tabpanel"]').attributes('aria-labelledby')).toBe(f.wrapper.get('[role="tab"][aria-selected="true"]').attributes('id'))
    } finally { f.wrapper.unmount(); width.mockRestore() }
  })
  it('renders Closed and the packing person independently and offers manual Reopen', async () => {
    const f = fixture()
    f.state.session = { ...f.state.session, boxes: [sessionBox(box, true)] }
    usePackingStore().session = f.state.session
    await flushPromises()
    const tab = f.wrapper.get('[role="tab"]')
    expect(tab.find('.comb-pack-tab-lock').exists()).toBe(true)
    expect(tab.attributes('aria-label')).toContain('Closed')
    expect(tab.find('.comb-pack-tab-presence').exists()).toBe(false)
    expect(f.wrapper.find('[aria-label="More box actions"]').exists()).toBe(true)
    f.wrapper.unmount()
  })
})
