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
    contents: [packed(40, lantern, 5), packed(41, lantern, 1)],
    additions: [] as LocalInventory['PackingAddition'][],
    undoStatus: 200,
    galleryVersion: 1,
    uploadStatus: 200,
  }
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const url = new URL(req.url)
    if (url.pathname.endsWith('/containers/' + box.id + '/stock')) return json({ data: state.contents, meta: { requestId: 'fixture', page: 1, pageSize: 200, totalCount: state.contents.length } })
    if (url.pathname.endsWith('/containers')) return page([box, { ...box, id: id(4), number: 44, label: 'Other' }])
    if (url.pathname.endsWith('/transfer')) return envelope({ remaining: null, destination: state.contents[0]!.placement })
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
  const requests = () => fetcher.mock.calls.map(([request]) => request as Request)
  const stockReads = () => requests().filter(request => new URL(request.url).pathname.endsWith('/stock')).length
  // Simulate a confirmed save from the quick capture sheet; its own tests cover the writes.
  const save = async (saved: { item: LocalInventory['CatalogueItem']; amount: number; kind?: 'acquire' | 'transfer'; photo?: string | null; created?: boolean }) => {
    await wrapper.findAll('button').find(button => button.text().includes('Add item'))!.trigger('click')
    await flushPromises()
    state.contents = [...state.contents, packed(42, saved.item, saved.amount)]
    state.additions = [{ id: id(70), kind: saved.kind ?? 'acquire', itemId: saved.item.id, itemName: saved.item.name, quantity: saved.amount, occurredAt: '2026-12-20T00:00:00Z', undoneAt: null }, ...state.additions]
    wrapper.getComponent(LocalPackingCapture).vm.$emit('saved', { kind: saved.kind ?? 'acquire', item: saved.item, amount: saved.amount, photo: saved.photo ?? null, created: !!saved.created })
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
    expect(options.map(row => row.text())).toEqual(['Box 44 · Other'])
    await options[0]!.trigger('click')
    await f.wrapper.findAll('button').find(button => button.text() === 'Move')!.trigger('click')
    await flushPromises()
    const request = f.requests().find(row => row.method === 'POST')!
    expect(request.url).toContain('/placements/' + id(40) + '/transfer')
    expect(request.headers.get('If-Match')).toBe('"1"')
    expect(request.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await request.json()).toEqual({ quantity: 1, containerId: id(4) })
    expect(f.toast.current?.message).toContain('Box 44')
    expect(f.toast.current?.action).toBeUndefined()
    f.wrapper.unmount()
  })

  it.each([true, false])('sets stock aside with packing area already set = %s', async hasArea => {
    const f = fixture()
    await flushPromises()
    const store = usePackingStore()
    if (hasArea) store.setArea(garage.id)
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
    const request = f.requests().find(row => row.method === 'POST')!
    expect(request.headers.get('Idempotency-Key')).toBeTruthy()
    expect(request.headers.get('If-Match')).toBe('"1"')
    expect(await request.json()).toEqual({ quantity: 1, locationId: garage.id })
    expect(store.areaId).toBe(garage.id)
    expect(f.toast.current?.action).toBeUndefined()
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
    expect(f.wrapper.get('h2').text()).toBe('Packing Box 43')
    expect(f.wrapper.text()).toContain('Linen · Garage')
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
    expect(f.wrapper.get('.comb-pack-area').text()).toContain('Packing from Garage')
    expect(f.requests().every(request => request.method === 'GET')).toBe(true)
    f.wrapper.unmount()
  })
})
