import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import LocalPackingCapture from './LocalPackingCapture.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'
import { photoDecodeError } from '../imageUpload'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const box: LocalInventory['Container'] = {
  id: id(3), groupId: session.groupId, number: 43, version: 1, label: 'Linen', description: null,
  locationId: id(33), moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null,
  storedFor: null, qrStatus: null, contentsStatus: null,
}
const house: LocalInventory['Location'] = { id: id(30), groupId: session.groupId, version: 1, name: 'House', parentId: null }
const hall: LocalInventory['Location'] = { id: id(31), groupId: session.groupId, version: 1, name: 'Hall closet', parentId: house.id }
const garage: LocalInventory['Location'] = { id: id(33), groupId: session.groupId, version: 1, name: 'Garage', parentId: null }
const locations = [house, hall, garage]
const blanket: LocalInventory['CatalogueItem'] = { id: id(5), groupId: session.groupId, version: 1, name: 'Wool blanket', upc: null, category: null }
const stockAt = (n: number, quantity: number, where: { location?: string; container?: LocalInventory['Container'] }, version = 7): LocalInventory['SearchMatch'] => ({
  item: blanket, container: where.container ?? null, effectiveLocationId: where.container ? where.container.locationId : where.location ?? null,
  placement: { id: id(n), groupId: session.groupId, version, itemId: blanket.id, containerId: where.container?.id ?? null,
    locationId: where.container ? null : where.location ?? null, locationNote: null, quantity, notes: null },
})
const hallStock = stockAt(40, 4, { location: hall.id })
const garageStock = stockAt(41, 2, { location: garage.id })
const activeStock = stockAt(42, 3, { container: box })
const emptyStock = stockAt(43, 0, { location: hall.id })
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
const envelope = (data: unknown, status = 200) => json({ data, meta: { requestId: 'fixture' } }, status)
const page = (data: unknown[]) => json({ data, meta: { requestId: 'fixture', page: 1, pageSize: 16, totalCount: data.length } })

function fixture(options: { loseCreate?: boolean; areaId?: string | null } = {}) {
  let createLost = !!options.loseCreate
  const created: LocalInventory['CatalogueItem'] = { id: id(50), groupId: session.groupId, version: 1, name: 'Linen throw', upc: null, category: null }
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const url = new URL(req.url)
    if (req.method === 'POST' && url.pathname.endsWith('/catalogue-items')) {
      if (createLost) { createLost = false; throw new TypeError('connection dropped') }
      return envelope(created, 201)
    }
    if (req.method === 'POST' && url.pathname.endsWith('/placements')) return envelope({ ...activeStock.placement, id: id(60) }, 201)
    if (req.method === 'POST' && url.pathname.endsWith('/transfer')) return envelope({ remaining: hallStock.placement, destination: activeStock.placement })
    if (url.pathname.endsWith('/catalogue-items')) return page([blanket])
    if (url.pathname.endsWith('/search')) return page([garageStock, hallStock, activeStock, emptyStock])
    throw new Error('Unexpected request: ' + req.method + ' ' + url.pathname)
  })
  const wrapper = mount(LocalPackingCapture, {
    props: { box, sessionId: id(9), sessionLocked: false, inventory: createLocalApi(fetcher).forSession(session), locations,
      areaId: options.areaId ?? null, start: 'add', photoFile: null },
    global: { stubs: { LocalCameraScanner: true } },
  })
  const requests = () => fetcher.mock.calls.map(([request]) => request as Request)
  const writes = () => requests().filter(request => request.method === 'POST')
  const skip = async () => {
    await wrapper.findAll('button').find(button => button.text() === 'Skip photo')!.trigger('click')
    await flushPromises()
  }
  const find = async (text: string) => {
    await wrapper.get('#capture-what').setValue(text)
    await wrapper.get('#capture-what').trigger('keydown', { key: 'Enter' })
    await flushPromises()
  }
  const options_ = () => wrapper.findAll('[role="option"]')
  const pick = async (label: string) => {
    await options_().find(option => option.text().includes(label))!.trigger('click')
  }
  const save = async () => {
    await wrapper.get('.comb-capture-form').trigger('submit')
    await flushPromises()
  }
  return { wrapper, fetcher, requests, writes, skip, find, options: options_, pick, save }
}

function photoBrowser(decode: 'ok' | 'fail' = 'ok') {
  const bitmap = { width: 4032, height: 3024, close: vi.fn() }
  vi.stubGlobal('createImageBitmap', decode === 'ok' ? vi.fn(async () => bitmap) : vi.fn(async () => { throw new Error('decode') }))
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
    { fillStyle: '', fillRect: vi.fn(), drawImage: vi.fn() } as unknown as ReturnType<HTMLCanvasElement['getContext']>)
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(callback => {
    const bytes = new Uint8Array([255, 216, 255, 217])
    const blob = new Blob([bytes], { type: 'image/jpeg' })
    Object.defineProperty(blob, 'arrayBuffer', { value: async () => bytes.buffer })
    callback(blob)
  })
}

describe('quick capture: the tapped row decides the write', () => {
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

  it('opens camera-first; Skip photo is one tap; nothing is selected implicitly', async () => {
    const f = fixture()
    await flushPromises()
    expect(f.wrapper.get('#capture-camera').attributes('capture')).toBe('environment')
    expect(f.wrapper.get('#capture-camera').attributes('accept')).toBe('image/*')
    expect(f.wrapper.find('#capture-what').exists()).toBe(false)
    await f.skip()
    await f.find('blanket')
    expect(f.wrapper.find('.comb-capture-choice').exists()).toBe(false)
    expect(f.wrapper.get('.comb-capture-form button[type=submit]').attributes('disabled')).toBeDefined()
    expect(f.writes()).toHaveLength(0)
    f.wrapper.unmount()
  })

  it('lists stock rows (excluding the active box and zero stock), the type row, then "+ New item" last', async () => {
    const f = fixture()
    await flushPromises()
    await f.skip()
    await f.find('blanket')
    expect(f.options().map(option => option.find('span').text())).toEqual([
      'Wool blanket · Garage (2)', 'Wool blanket · House / Hall closet (4)', 'Wool blanket · add another', '+ New item: blanket'])
    f.wrapper.unmount()
  })

  it('orders area stock first without changing the rows', async () => {
    const f = fixture({ areaId: house.id })
    await flushPromises()
    await f.skip()
    await f.find('blanket')
    expect(f.options().map(option => option.find('span').text())).toEqual([
      'Wool blanket · House / Hall closet (4)', 'Wool blanket · Garage (2)', 'Wool blanket · add another', '+ New item: blanket'])
    f.wrapper.unmount()
  })

  it('suggests an inbound same-category box but saves explicitly into a different tapped box', async () => {
    const f = fixture()
    const other = { ...box, id: id(4), number: 44, label: 'Other' }
    const state = { openedAt: null, packingBy: [], closed: null, itemKinds: 0, countedUnits: 0, state: 'packing' as const }
    await f.wrapper.setProps({ openBoxes: [{ box, ...state }, { box: other, ...state }], history: [
      { id: id(71), kind: 'transfer_out', containerId: box.id, itemCategory: null, itemId: blanket.id, itemName: blanket.name, quantity: 1, occurredAt: '2026-12-23T00:00:00Z', undoneAt: null },
      { id: id(70), kind: 'acquire', containerId: other.id, itemCategory: null, itemId: blanket.id, itemName: blanket.name, quantity: 1, occurredAt: '2026-12-22T00:00:00Z', undoneAt: null },
    ] })
    await f.skip()
    await f.find('blanket')
    await f.pick('add another')
    const chips = f.wrapper.get('[aria-label="Into box"]')
    expect(chips.get('[aria-pressed="true"]').text()).toContain('Box 44')
    await chips.findAll('button')[0]!.trigger('click')
    await f.save()
    expect(new URL(f.writes()[0]!.url).pathname).toContain('/containers/' + box.id + '/placements')
    expect(await f.writes()[0]!.json()).toEqual({ itemId: blanket.id, quantity: 1, notes: null, packingSessionId: id(9) })
    f.wrapper.unmount()
  })

  it('stock row → versioned partial transfer of the chosen quantity, capped at that placement', async () => {
    const f = fixture()
    await flushPromises()
    await f.skip()
    await f.find('blanket')
    await f.pick('Hall closet (4)')
    for (let n = 0; n < 6; n++) await f.wrapper.get('[aria-label="Increase quantity"]').trigger('click')
    expect((f.wrapper.get('#capture-quantity').element as HTMLInputElement).value).toBe('4')
    expect(f.wrapper.get('[aria-label="Increase quantity"]').attributes('disabled')).toBeDefined()
    await f.wrapper.get('#capture-quantity').setValue('5')
    await f.save()
    expect(f.writes()).toHaveLength(0)
    expect(f.wrapper.text()).toContain('within the available amount')
    await f.wrapper.get('#capture-quantity').setValue('2')
    await f.save()
    const write = f.writes()[0]!
    expect(new URL(write.url).pathname.endsWith('/placements/' + hallStock.placement.id + '/transfer')).toBe(true)
    expect(write.headers.get('If-Match')).toBe('"7"')
    expect(write.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await write.json()).toEqual({ quantity: 2, containerId: box.id, packingSessionId: id(9) })
    expect(f.wrapper.emitted('saved')).toEqual([[{ kind: 'transfer', item: blanket, amount: 2, photo: null, created: false, boxId: box.id, wasClosed: false }]])
    f.wrapper.unmount()
  })

  it('type row → acquisition of a new unit into the active box, with optional notes', async () => {
    const f = fixture()
    await flushPromises()
    await f.skip()
    await f.find('blanket')
    await f.pick('add another')
    await f.wrapper.get('#capture-notes').setValue('Blue, queen')
    await f.save()
    const write = f.writes()[0]!
    expect(new URL(write.url).pathname.endsWith('/containers/' + box.id + '/placements')).toBe(true)
    expect(await write.json()).toEqual({ itemId: blanket.id, quantity: 1, notes: 'Blue, queen', packingSessionId: id(9) })
    expect(f.wrapper.emitted('saved')?.[0]?.[0]).toMatchObject({ kind: 'acquire', amount: 1, created: false })
    f.wrapper.unmount()
  })

  it('new item → catalogue create (same-key retry when uncertain), then acquisition with its own key', async () => {
    const f = fixture({ loseCreate: true })
    await flushPromises()
    await f.skip()
    await f.find('Linen throw')
    await f.pick('+ New item: Linen throw')
    await f.save()
    expect(f.wrapper.text()).toContain('outcome could not be confirmed')
    expect(f.wrapper.get('.comb-capture-form fieldset').attributes('disabled')).toBeDefined()
    await f.wrapper.findAll('button').find(button => button.text() === 'Retry same request')!.trigger('click')
    await flushPromises()
    const [first, second, pack] = f.writes()
    expect(new URL(first!.url).pathname.endsWith('/catalogue-items')).toBe(true)
    expect(second!.headers.get('Idempotency-Key')).toBe(first!.headers.get('Idempotency-Key'))
    const createBody = await first!.json()
    expect(await second!.json()).toEqual(createBody)
    expect(createBody).toEqual({ name: 'Linen throw', upc: null, category: null })
    expect(new URL(pack!.url).pathname.endsWith('/containers/' + box.id + '/placements')).toBe(true)
    expect(pack!.headers.get('Idempotency-Key')).not.toBe(first!.headers.get('Idempotency-Key'))
    expect(await pack!.json()).toEqual({ itemId: id(50), quantity: 1, notes: null, packingSessionId: id(9) })
    expect(f.wrapper.emitted('created')).toHaveLength(1)
    expect(f.wrapper.emitted('saved')?.[0]?.[0]).toMatchObject({ kind: 'acquire', created: true })
    expect(f.writes()).toHaveLength(3)
    f.wrapper.unmount()
  })

  it('resizes the photo on the device and returns it with the saved item', async () => {
    photoBrowser('ok')
    const f = fixture()
    await flushPromises()
    const input = f.wrapper.get('#capture-camera')
    Object.defineProperty(input.element, 'files', { configurable: true, value: [new File(['jpeg'], 'camera.jpg', { type: 'image/jpeg' })] })
    await input.trigger('change')
    await flushPromises()
    expect(f.wrapper.get('.comb-capture-thumb').attributes('src')).toBe('data:image/jpeg;base64,/9j/2Q==')
    await f.find('blanket')
    await f.pick('add another')
    await f.save()
    expect(f.wrapper.emitted('saved')?.[0]?.[0]).toMatchObject({ photo: '/9j/2Q==' })
    f.wrapper.unmount()
  })

  it('says so when a photo cannot be decoded (HEIC) and continues without one', async () => {
    photoBrowser('fail')
    const f = fixture()
    await flushPromises()
    await f.wrapper.setProps({ photoFile: new File(['heic'], 'library.heic', { type: 'image/heic' }) })
    await flushPromises()
    expect(f.wrapper.text()).toContain(photoDecodeError)
    expect(f.wrapper.find('#capture-what').exists()).toBe(true)
    await f.find('blanket')
    await f.pick('add another')
    await f.save()
    expect(f.wrapper.emitted('saved')?.[0]?.[0]).toMatchObject({ photo: null })
    f.wrapper.unmount()
  })

  it('writes nothing when the packing session is locked', async () => {
    const f = fixture()
    await flushPromises()
    await f.skip()
    await f.find('blanket')
    await f.pick('add another')
    await f.wrapper.setProps({ sessionLocked: true })
    await f.save()
    expect(f.writes()).toHaveLength(0)
    f.wrapper.unmount()
  })
})
