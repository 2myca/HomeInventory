import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import LocalQuickPack from './LocalQuickPack.vue'
import packBee from '../assets/brand/characters/comb-bee-pack.webp'
import celebrateBee from '../assets/brand/characters/comb-bee-celebrate.webp'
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
    closeStatus: 200,
    closeGate: null as Promise<void> | null,
    reopenStatus: 200,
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
      state.session = { ...state.session, activeBoxId: body.containerId, sessionId: state.session.sessionId ?? id(10) }
      return envelope(state.session)
    }
    if (url.pathname.endsWith('/packing-session/finish')) {
      state.session = { sessionId: null, area: null, activeBoxId: null, boxes: [] }
      return envelope(state.session)
    }
    if (url.pathname.endsWith('/reopen')) {
      if (state.reopenStatus !== 200) return json({ code: 'VALIDATION' }, state.reopenStatus)
      return envelope(state.session)
    }
    if (url.pathname.endsWith('/close')) {
      if (state.closeGate) await state.closeGate
      if (state.closeStatus !== 200) return json({ code: 'VALIDATION' }, state.closeStatus)
      const target = url.pathname.split('/').at(-2)
      const boxes = state.session.boxes.filter(entry => entry.box.id !== target)
      state.session = { ...state.session, boxes, activeBoxId: boxes[0]?.box.id ?? null, sessionId: boxes.length ? id(9) : null }
      return envelope(state.session)
    }
    if (url.pathname.endsWith('/packing-states')) return envelope(state.session.boxes.map(({ box: record, openedAt: _, ...entry }) => ({ ...entry, containerId: record.id })))
    if (url.pathname.endsWith('/packing-state')) return envelope({ ...sessionBox(otherBox), containerId: otherBox.id })
    if (url.pathname.endsWith('/containers/' + box.id)) return envelope(box)
    if (url.pathname.endsWith('/containers/' + box.id + '/stock')) {
      const pageNumber = Number(url.searchParams.get('page') ?? 1)
      const pageSize = Number(url.searchParams.get('pageSize') ?? 200)
      const rows = state.contents.slice((pageNumber - 1) * pageSize, pageNumber * pageSize)
      const etag = '"' + rows.map(row => row.placement.id + ':' + row.placement.quantity).join(',') + ':' + state.contents.length + '"'
      if (req.headers.get('If-None-Match') === etag) return new Response(null, { status: 304, headers: { ETag: etag } })
      return new Response(JSON.stringify({ data: rows, meta: { requestId: 'fixture', page: pageNumber, pageSize, totalCount: state.contents.length } }), { headers: { 'Content-Type': 'application/json', ETag: etag } })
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
  const sessionPosts = () => requests().filter(request => request.method === 'POST' && new URL(request.url).pathname.includes('/packing-session/'))
  const finish = async () => {
    await wrapper.findAll('button').find(button => button.text() === 'Done with this box')!.trigger('click')
    await flushPromises()
    return wrapper.get('dialog[open]')
  }
  const setBoxes = (boxes: LocalInventory['PackingSessionBox'][]) => {
    state.session = { ...state.session, boxes }; usePackingStore().session = state.session
  }
  return { wrapper, state, requests, stockReads, save, sessionPosts, finish, setBoxes, toast: useToastStore() }
}

describe('packing screen', () => {
  beforeEach(() => localStorage.clear())
  it('keeps an empty box open and offers no switch or print without another box', async () => {
    const f = fixture()
    try {
      f.state.contents = []
      await flushPromises()
      const sheet = await f.finish()
      expect(sheet.get('h2').text()).toBe('Box 43 is still empty')
      expect(sheet.get('.comb-done-empty-art img').attributes()).toMatchObject({ src: packBee, alt: '', width: '110', height: '110' })
      expect(sheet.find('.comb-done-confetti').exists()).toBe(false)
      expect(sheet.attributes('aria-labelledby')).toBe(sheet.get('h2').attributes('id'))
      expect(sheet.text()).toContain('Nothing has been packed in it yet. Keep it open and come back, or switch boxes.')
      expect(sheet.text()).not.toContain('Switch to Box')
      expect(sheet.text()).not.toContain('Print label')
      expect(f.sessionPosts()).toHaveLength(0)
      await sheet.findAll('button').find(button => button.text() === 'Keep packing Box 43')!.trigger('click')
      expect(f.wrapper.find('dialog[open]').exists()).toBe(false)
      expect(usePackingStore().activeBox?.id).toBe(box.id)
      expect(f.sessionPosts()).toHaveLength(0)
      expect(f.wrapper.emitted('summaryAction')).toBeUndefined()
    } finally { f.wrapper.unmount() }
  })

  it.each([true, false])('switches from an empty box, preferring a non-Closed box when available (%s)', async hasOpen => {
    const f = fixture()
    try {
      f.state.contents = []
      f.setBoxes([sessionBox(), sessionBox(otherBox, true), ...(hasOpen ? [sessionBox(thirdBox)] : [])])
      await flushPromises()
      const sheet = await f.finish()
      const next = hasOpen ? thirdBox : otherBox
      await sheet.findAll('button').find(button => button.text() === 'Switch to Box ' + next.number)!.trigger('click')
      await flushPromises()
      expect(f.wrapper.find('dialog[open]').exists()).toBe(false)
      const [request] = f.sessionPosts()
      expect(f.sessionPosts()).toHaveLength(1)
      expect(request?.url).toContain('/packing-session/active')
      expect(await request?.json()).toEqual({ expectedSessionId: id(9), containerId: next.id })
      expect(usePackingStore().activeBox?.id).toBe(next.id)
      expect(usePackingStore().session?.boxes.some(row => row.box.id === box.id)).toBe(true)
    } finally { f.wrapper.unmount() }
  })

  it.each([true, false])('closes an empty box only on explicit confirmation, without a summary (another=%s)', async another => {
    const f = fixture()
    try {
      f.state.contents = []
      if (another) f.setBoxes([sessionBox(), sessionBox(otherBox)])
      await flushPromises()
      const sheet = await f.finish()
      expect(f.sessionPosts()).toHaveLength(0)
      let release!: () => void
      f.state.closeGate = new Promise<void>(resolve => { release = resolve })
      await sheet.findAll('button').find(button => button.text() === 'Close it anyway')!.trigger('click')
      expect(sheet.attributes('data-close-blocked')).toBe('true')
      await sheet.trigger('cancel')
      expect(f.wrapper.find('dialog[open]').exists()).toBe(true)
      release()
      await flushPromises()
      expect(f.wrapper.find('dialog[open]').exists()).toBe(false)
      expect(f.sessionPosts()).toHaveLength(1)
      const request = f.sessionPosts()[0]!
      expect(request.url).toContain('/boxes/' + box.id + '/close')
      expect(await request.json()).toEqual({ expectedSessionId: id(9) })
      expect(request.headers.get('Idempotency-Key')).toBeNull()
      expect(request.headers.get('If-Match')).toBeNull()
      expect(usePackingStore().activeBox?.id ?? null).toBe(another ? otherBox.id : null)
      expect(f.wrapper.emitted('summaryAction')).toEqual(another ? undefined : [['done', box]])
    } finally { f.wrapper.unmount() }
  })

  it('keeps the empty confirmation visible when close is not confirmed', async () => {
    const f = fixture()
    try {
      f.state.contents = []
      f.state.closeStatus = 400
      await flushPromises()
      const sheet = await f.finish()
      await sheet.findAll('button').find(button => button.text() === 'Close it anyway')!.trigger('click')
      await flushPromises()
      expect(sheet.get('[role="alert"]').text()).toBe("Couldn't confirm. Try again")
      expect(f.sessionPosts()).toHaveLength(1)
      expect(usePackingStore().activeBox?.id).toBe(box.id)
      expect(f.wrapper.emitted('summaryAction')).toBeUndefined()
    } finally { f.wrapper.unmount() }
  })

  it.each([false, true])('shows packed counts and names from the pre-close snapshot (truncated=%s)', async truncated => {
    const f = fixture()
    try {
      const types = [lantern, blanket, { ...lantern, id: id(81), name: 'Tape' }, { ...lantern, id: id(82), name: 'Cable' }]
      f.state.contents = Array.from({ length: truncated ? 1001 : 4 }, (_, n) => packed(100 + n, types[n % 4]!, 1))
      f.state.additions = [
        ...(['acquire', 'transfer', 'transfer_out', 'acquire'] as const).map((kind, n) => ({
          id: id(70 + n), itemId: lantern.id, itemName: lantern.name, containerId: box.id,
          itemCategory: null, kind, quantity: 1, occurredAt: '2026-12-23T00:00:00Z', undoneAt: n === 3 ? '2026-12-24T00:00:00Z' : null,
        })),
      ]
      f.setBoxes([sessionBox(), sessionBox(otherBox)])
      await flushPromises()
      const sheet = await f.finish()
      expect(sheet.get('h2').text()).toBe('Box 43 is packed!')
      expect(sheet.get('.comb-done-packed-art img').attributes()).toMatchObject({ src: celebrateBee, alt: '', width: '120', height: '120' })
      expect(sheet.get('.comb-done-confetti').attributes('aria-hidden')).toBe('true')
      expect(sheet.text()).toContain('Closed · Linen · Garage')
      expect(sheet.findAll('dt').map(node => node.text())).toEqual(['kinds', 'packed', 'new today'])
      expect(sheet.findAll('dd').map(node => node.text())).toEqual([truncated ? '4+' : '4', '2', '1'])
      expect(sheet.get('.comb-done-names').text()).toBe('Cable, Lantern, Tape +1 more')
      expect(f.sessionPosts()).toHaveLength(1)
      expect(f.sessionPosts()[0]?.url).toContain('/boxes/' + box.id + '/close')
      expect(sheet.text()).toContain('Next: Box 44')
      expect(sheet.text()).not.toContain('Pack another box')
      await sheet.findAll('button').find(button => button.text() === 'Next: Box 44')!.trigger('click')
      expect(f.wrapper.find('dialog[open]').exists()).toBe(false)
      expect(usePackingStore().activeBox?.id).toBe(otherBox.id)
      expect(f.wrapper.emitted('summaryAction')).toBeUndefined()
    } finally { f.wrapper.unmount() }
  })

  it('does not claim a truncated zero-kind read proves that the box is empty', async () => {
    const f = fixture()
    try {
      f.state.contents = Array.from({ length: 1001 }, (_, n) => packed(100 + n, lantern, n === 1000 ? 1 : 0))
      await flushPromises()
      const sheet = await f.finish()
      expect(sheet.get('h2').text()).toBe('Box 43 is packed!')
      expect(sheet.findAll('dd').map(node => node.text())).toEqual(['0+', '0', '0'])
      expect(f.sessionPosts()).toHaveLength(1)
      expect(f.sessionPosts()[0]?.url).toContain('/boxes/' + box.id + '/close')
    } finally { f.wrapper.unmount() }
  })

  it.each([true, false])('reopens then opens the removed box through the existing selection path (another=%s)', async another => {
    const f = fixture()
    try {
      if (another) f.setBoxes([sessionBox(), sessionBox(otherBox)])
      await flushPromises()
      const sheet = await f.finish()
      await sheet.findAll('button').find(button => button.text() === 'Reopen')!.trigger('click')
      await flushPromises()
      const posts = f.sessionPosts()
      expect(posts.map(request => new URL(request.url).pathname.split('/packing-session')[1])).toEqual(['/boxes/' + box.id + '/close', '/boxes/' + box.id + '/reopen', '/boxes'])
      expect(await posts[1]!.json()).toEqual({ expectedSessionId: another ? id(9) : null })
      expect(await posts[2]!.json()).toEqual({ expectedSessionId: another ? id(9) : null, containerId: box.id })
      expect(f.wrapper.find('dialog[open]').exists()).toBe(false)
      expect(usePackingStore().activeBox?.id).toBe(box.id)
      expect(f.toast.current?.message).toBe('Box 43 reopened')
    } finally { f.wrapper.unmount() }
  })

  it('does not select or dismiss when Reopen is not confirmed', async () => {
    const f = fixture()
    try {
      f.state.reopenStatus = 400
      await flushPromises()
      const sheet = await f.finish()
      await sheet.findAll('button').find(button => button.text() === 'Reopen')!.trigger('click')
      await flushPromises()
      expect(sheet.get('[role="alert"]').text()).toBe("Couldn't confirm. Try again")
      expect(f.sessionPosts()).toHaveLength(2)
      expect(usePackingStore().activeBox).toBeNull()
      expect(f.toast.current).toBeUndefined()
    } finally { f.wrapper.unmount() }
  })

  it.each(['Close dialog', 'Escape'])('keeps the existing done path when dismissing a packed last box using %s', async dismiss => {
    const f = fixture()
    try {
      await flushPromises()
      const sheet = await f.finish()
      expect(sheet.text()).toContain('Pack another box')
      expect(sheet.text()).not.toContain('Next: Box')
      if (dismiss === 'Escape') await sheet.trigger('cancel')
      else await sheet.get('[aria-label="Close dialog"]').trigger('click')
      expect(f.wrapper.emitted('summaryAction')).toEqual([['done', box]])
    } finally { f.wrapper.unmount() }
  })

  it('does not label the panel with a missing tab even when other boxes exist', async () => {
    const f = fixture()
    try {
      f.setBoxes([sessionBox(otherBox)])
      await flushPromises()
      const panel = f.wrapper.get('.comb-pack-panel')
      expect(panel.attributes('role')).toBeUndefined()
      expect(panel.attributes('id')).toBeUndefined()
      expect(panel.attributes('aria-labelledby')).toBeUndefined()
    } finally { f.wrapper.unmount() }
  })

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
    expect(f.toast.current?.message).toBe('Wool blanket ×1 → Box 43')
    expect(f.toast.current?.action?.label).toBe('Undo')
    expect(f.wrapper.findAll('.comb-pack-row').map(row => row.find('.comb-pack-row-name').text())).toEqual(['Lantern', 'Wool blanket'])
    expect(f.wrapper.get('.comb-pack-row-new').text()).toContain('New · add details')
    await f.toast.runAction(f.toast.current!.id)
    await flushPromises()
    const undo = f.requests().find(request => request.method === 'POST' && new URL(request.url).pathname.endsWith('/undo'))!
    expect(new URL(undo.url).pathname).toContain('/packing-additions/' + id(70) + '/undo')
    expect(undo.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await undo.json()).toEqual({ packingSessionId: id(9) })
    expect(f.toast.current?.message).toBe('Undid Wool blanket ×1.')
    f.wrapper.unmount()
  })

  it('says "Changed by someone else" when undo is refused because the stock changed, then refreshes', async () => {
    const f = fixture()
    await flushPromises()
    await f.save({ item: blanket, amount: 2 })
    expect(f.toast.current?.message).toBe('Wool blanket ×2 → Box 43')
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

