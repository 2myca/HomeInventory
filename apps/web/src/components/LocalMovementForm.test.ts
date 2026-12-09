import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalMovementForm from './LocalMovementForm.vue'
import LocalCameraScanner from './LocalCameraScanner.vue'
import { labelCode } from '../labelCode'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'

const session: LocalSession = {
  accountId: '018f0000-0000-7000-8000-000000000001', groupId: '018f0000-0000-7000-8000-000000000002',
  username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200,
}
const garage: LocalInventory['Location'] = { id: '018f0000-0000-7000-8000-000000000003',
  groupId: session.groupId, version: 1, name: 'Garage', parentId: null }
const shelf: LocalInventory['Location'] = { ...garage, id: '018f0000-0000-7000-8000-000000000004', name: 'Shelf', parentId: garage.id }
const box: LocalInventory['Container'] = {
  id: '018f0000-0000-7000-8000-000000000005', groupId: session.groupId, number: 10,
  version: 3, label: 'Camping', description: null, locationId: garage.id, moveStatus: null,
  containerType: null, size: null, bodyColor: null, lidColor: null, storedFor: null, qrStatus: null, contentsStatus: null,
}
const otherBox = { ...box, id: '018f0000-0000-7000-8000-000000000006', number: 11, label: 'Tools' }
const item: LocalInventory['CatalogueItem'] = { id: '018f0000-0000-7000-8000-000000000007',
  groupId: session.groupId, version: 1, name: 'Lantern', upc: '00123', category: 'Camping' }
const placement: LocalInventory['Placement'] = {
  id: '018f0000-0000-7000-8000-000000000008', groupId: session.groupId, version: 7,
  itemId: item.id, quantity: 5, containerId: box.id, locationId: null, locationNote: null, notes: null,
}
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
const envelope = (data: unknown) => ({ data, meta: { requestId: 'fixture' } })
function fixture() {
  const fetcher = vi.fn<typeof fetch>()
  const props = { inventory: createLocalApi(fetcher).forSession(session), locations: [garage, shelf],
    catalogue: [item], lookupWarning: false }
  const requests = () => fetcher.mock.calls.map(([request]) => request as Request)
  return { fetcher, props, requests }
}

describe('local movement forms with generated transport', () => {
  it('records newly counted stock, retaining the original payload and key after a lost response', async () => {
    const f = fixture()
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, action: { kind: 'pack', box } } })
    await wrapper.get('#movement-item-filter').setValue('00123')
    await wrapper.get('#movement-item').setValue(item.id)
    await wrapper.get('#movement-quantity').setValue('0')
    await wrapper.get('form').trigger('submit')
    expect(f.fetcher).not.toHaveBeenCalled()
    await wrapper.get('#movement-quantity').setValue('3')
    f.fetcher.mockRejectedValueOnce(new TypeError('response lost'))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('outcome could not be confirmed')
    expect(wrapper.get('fieldset').attributes('disabled')).toBeDefined()
    f.fetcher.mockResolvedValueOnce(json(envelope({ ...placement, quantity: 3 }), 201))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const [first, second] = f.requests()
    expect(f.requests()).toHaveLength(2)
    expect(new URL(first.url).pathname.endsWith('/containers/' + box.id + '/placements')).toBe(true)
    expect(first.headers.get('If-Match')).toBeNull()
    expect(first.headers.get('Idempotency-Key')).toBeTruthy()
    expect(second.headers.get('Idempotency-Key')).toBe(first.headers.get('Idempotency-Key'))
    expect(await first.json()).toEqual({ itemId: item.id, quantity: 3, notes: null })
    expect(await second.json()).toEqual({ itemId: item.id, quantity: 3, notes: null })
    expect(wrapper.emitted('saved')).toHaveLength(1)
    wrapper.unmount()
  })

  it('partially unpacks existing stock using its original placement version and one destination', async () => {
    const f = fixture()
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, action: { kind: 'transfer', placement, itemName: item.name } } })
    await wrapper.get('#movement-location').trigger('focus')
    await wrapper.findAll('[role="option"]').find(option => option.text().includes('Shelf'))!.trigger('click')
    await wrapper.get('#movement-quantity').setValue('6')
    await wrapper.get('form').trigger('submit')
    expect(f.fetcher).not.toHaveBeenCalled()
    await wrapper.get('#movement-quantity').setValue('2')
    f.fetcher.mockResolvedValueOnce(json(envelope({ remaining: { ...placement, quantity: 3, version: 8 },
      destination: { ...placement, quantity: 2, containerId: null, locationId: shelf.id } })))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const [request] = f.requests()
    expect(new URL(request.url).pathname.endsWith('/placements/' + placement.id + '/transfer')).toBe(true)
    expect(request.headers.get('If-Match')).toBe('"7"')
    expect(request.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await request.json()).toEqual({ quantity: 2, locationId: shelf.id })
    expect(wrapper.emitted('saved')).toHaveLength(1)
    wrapper.unmount()
  })

  it('selects an existing destination box for loose stock and preserves the transfer path', async () => {
    const f = fixture()
    f.fetcher.mockResolvedValueOnce(json({ data: [otherBox], meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: 1 } }))
    const loose = { ...placement, containerId: null, locationId: shelf.id }
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, action: { kind: 'transfer', placement: loose, itemName: item.name } } })
    await flushPromises()
    expect(wrapper.find('#movement-box-query').exists()).toBe(false)
    await wrapper.get('#movement-box').trigger('focus')
    await wrapper.get('[role="option"]').trigger('click')
    await wrapper.get('#movement-quantity').setValue('5')
    f.fetcher.mockResolvedValueOnce(json(envelope({ remaining: null, destination: { ...loose, containerId: otherBox.id } })))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const request = f.requests()[1]
    expect(new URL(request.url).pathname.endsWith('/placements/' + placement.id + '/transfer')).toBe(true)
    expect(await request.json()).toEqual({ quantity: 5, containerId: otherBox.id })
    expect(wrapper.emitted('saved')).toHaveLength(1)
    wrapper.unmount()
  })

  it('searches destination boxes in one field, clears selection and uses the exact new ID', async () => {
    const f = fixture()
    const loose = { ...placement, containerId: null, locationId: shelf.id }
    const page = (data: LocalInventory['Container'][]) => json({ data, meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: data.length } })
    f.fetcher.mockResolvedValueOnce(page([box, otherBox]))
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, action: { kind: 'transfer', placement: loose, itemName: item.name } } })
    await flushPromises()
    await wrapper.get('#movement-box').trigger('focus')
    await wrapper.findAll('[role="option"]')[0]!.trigger('click')
    await wrapper.get('#movement-quantity').setValue('2')
    f.fetcher.mockResolvedValueOnce(page([otherBox]))
    await wrapper.get('#movement-box').setValue('Tools')
    await wrapper.get('#movement-box').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(new URL(f.requests()[1].url).searchParams.get('q')).toBe('Tools')
    await wrapper.get('form').trigger('submit')
    expect(f.requests()).toHaveLength(2)
    await wrapper.get('#movement-box').trigger('keydown', { key: 'ArrowDown' })
    await wrapper.get('#movement-box').trigger('keydown', { key: 'Enter' })
    expect((wrapper.get('#movement-box').element as HTMLInputElement).value).toContain('Box 11')
    f.fetcher.mockResolvedValueOnce(json(envelope({ remaining: { ...loose, quantity: 3 }, destination: { ...loose, quantity: 2, containerId: otherBox.id } })))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(await f.requests()[2].json()).toEqual({ quantity: 2, containerId: otherBox.id })
    expect(f.requests()[2].headers.get('If-Match')).toBe('"7"')
    wrapper.unmount()
  })

  it('rejects source and mismatched box QR results and selects an exact destination without moving stock', async () => {
    const f = fixture()
    f.fetcher.mockResolvedValueOnce(json({ data: [box, otherBox], meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: 2 } }))
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, action: { kind: 'transfer', placement, itemName: item.name } }, global: { stubs: { LocalCameraScanner: true } } })
    await wrapper.get('[aria-label="Destination type"]').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[role="option"]')).toHaveLength(1)
    await wrapper.get('[aria-label="Scan item or box code"]').trigger('click')
    f.fetcher.mockResolvedValueOnce(json(envelope({ kind: 'container', container: box })))
    wrapper.getComponent(LocalCameraScanner).vm.$emit('code', labelCode('container', box))
    await flushPromises()
    expect(wrapper.text()).toContain('Choose a different destination box')
    f.fetcher.mockResolvedValueOnce(json(envelope({ kind: 'container', container: box })))
    await wrapper.get('#selector-code').setValue(labelCode('container', otherBox))
    await wrapper.get('form:has(#selector-code)').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Choose a different destination box')
    f.fetcher.mockResolvedValueOnce(json(envelope({ kind: 'container', container: otherBox })))
    await wrapper.get('form:has(#selector-code)').trigger('submit')
    await flushPromises()
    expect(wrapper.find('#selector-code').exists()).toBe(false)
    expect((wrapper.get('#movement-box').element as HTMLInputElement).value).toContain('Box 11')
    expect(f.requests().every(request => request.method === 'GET')).toBe(true)
    wrapper.unmount()
  })

  it('creates a destination box explicitly and retains the quantity until an explicit move', async () => {
    const f = fixture()
    const loose = { ...placement, containerId: null, locationId: shelf.id }
    const empty = () => json({ data: [], meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: 0 } })
    f.fetcher.mockResolvedValueOnce(empty())
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, action: { kind: 'transfer', placement: loose, itemName: item.name } } })
    await flushPromises()
    await wrapper.get('#movement-quantity').setValue('3')
    f.fetcher.mockResolvedValueOnce(empty())
    await wrapper.get('#movement-box').setValue('New tools')
    await wrapper.get('#movement-box').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text().startsWith('+ New box'))!.trigger('click')
    expect((wrapper.get('#box-label').element as HTMLInputElement).value).toBe('New tools')
    expect(f.requests().every(request => request.method === 'GET')).toBe(true)
    await wrapper.get('[aria-label="Create box"]').findAll('button').find(button => button.text() === 'Cancel')!.trigger('click')
    expect((wrapper.get('#movement-quantity').element as HTMLInputElement).value).toBe('3')
    await wrapper.get('#movement-box').trigger('focus')
    await wrapper.findAll('button').find(button => button.text().startsWith('+ New box'))!.trigger('click')
    const created = { ...otherBox, label: 'New tools' }
    f.fetcher.mockResolvedValueOnce(json(envelope(created), 201))
    await wrapper.get('[aria-label="Create box"] form').trigger('submit')
    await flushPromises()
    expect((wrapper.get('#movement-box').element as HTMLInputElement).value).toContain('New tools')
    expect((wrapper.get('#movement-quantity').element as HTMLInputElement).value).toBe('3')
    const writes = f.requests().filter(request => request.method !== 'GET')
    expect(writes).toHaveLength(1)
    expect(new URL(writes[0].url).pathname.endsWith('/containers')).toBe(true)
    expect(writes[0].headers.get('Idempotency-Key')).toBeTruthy()
    f.fetcher.mockResolvedValueOnce(json(envelope({ remaining: { ...loose, quantity: 2 }, destination: { ...loose, quantity: 3, containerId: created.id } })))
    await wrapper.get('.local-movement-form > form').trigger('submit')
    await flushPromises()
    expect(await f.requests().at(-1)!.json()).toEqual({ quantity: 3, containerId: created.id })
    wrapper.unmount()
  })

  it('finds a destination outside the cached location list and rejects a typed but unselected destination', async () => {
    const f = fixture()
    const remote = { ...garage, id: '018f0000-0000-7000-8000-000000000011', name: 'Workshop' }
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, lookupWarning: true, action: { kind: 'relocate', box } } })
    await wrapper.get('#movement-location').trigger('focus')
    await wrapper.get('[role="option"]').trigger('click')
    f.fetcher.mockResolvedValueOnce(json({ data: [remote], meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: 1 } }))
    await wrapper.get('#movement-location').setValue('Workshop')
    await wrapper.get('#movement-location').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(new URL(f.requests()[0].url).searchParams.get('q')).toBe('Workshop')
    await wrapper.get('form').trigger('submit')
    expect(f.requests()).toHaveLength(1)
    await wrapper.get('[role="option"]').trigger('click')
    f.fetcher.mockResolvedValueOnce(json(envelope({ ...box, locationId: remote.id, version: 4 })))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(await f.requests()[1].json()).toEqual({ locationId: remote.id })
    expect(f.requests()[1].headers.get('If-Match')).toBe('"3"')
    wrapper.unmount()
  })

  it('scans a location without relocating and excludes the original location', async () => {
    const f = fixture()
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, action: { kind: 'relocate', box } }, global: { stubs: { LocalCameraScanner: true } } })
    await wrapper.get('[aria-label="Scan item or box code"]').trigger('click')
    expect(wrapper.getComponent(LocalCameraScanner).props('productCodes')).toBe(false)
    f.fetcher.mockResolvedValueOnce(json(envelope({ kind: 'location', location: garage })))
    wrapper.getComponent(LocalCameraScanner).vm.$emit('code', labelCode('location', garage))
    await flushPromises()
    expect(wrapper.text()).toContain('Choose a different destination location')
    f.fetcher.mockResolvedValueOnce(json(envelope({ kind: 'location', location: shelf })))
    await wrapper.get('#selector-code').setValue(labelCode('location', shelf))
    await wrapper.get('form:has(#selector-code)').trigger('submit')
    await flushPromises()
    expect(wrapper.find('#selector-code').exists()).toBe(false)
    expect((wrapper.get('#movement-location').element as HTMLInputElement).value).toBe('Garage / Shelf')
    expect(f.requests().every(request => request.method === 'GET')).toBe(true)
    wrapper.unmount()
  })

  it('requires explicit review for a stale whole-box move without retrying against a newer version', async () => {
    const f = fixture()
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, action: { kind: 'relocate', box } } })
    expect(wrapper.find('#movement-quantity').exists()).toBe(false)
    expect(wrapper.findAll('[role="option"]').map(option => option.text())).toEqual(['Garage / Shelf'])
    await wrapper.get('#movement-location').trigger('focus')
    await wrapper.findAll('[role="option"]').find(option => option.text().includes('Shelf'))!.trigger('click')
    f.fetcher.mockResolvedValueOnce(json({ code: 'VERSION_MISMATCH', message: 'Stale' }, 412))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const [request] = f.requests()
    expect(new URL(request.url).pathname.endsWith('/containers/' + box.id + '/relocate')).toBe(true)
    expect(request.headers.get('If-Match')).toBe('"3"')
    expect(await request.json()).toEqual({ locationId: shelf.id })
    expect(wrapper.find('button[type="submit"]').exists()).toBe(false)
    expect(wrapper.get('dialog[open] [aria-label="Close dialog"]').attributes('disabled')).toBeDefined()
    await wrapper.get('dialog[open]').trigger('cancel')
    expect(wrapper.emitted('cancel')).toBeUndefined()
    expect(wrapper.emitted('review')).toBeUndefined()
    const review = wrapper.get('.local-movement-form > form > .local-form-actions button.small-action')
    expect(review.text()).toBe('Review current inventory')
    expect(review.attributes('disabled')).toBeUndefined()
    await review.trigger('click')
    expect(wrapper.emitted('review')).toHaveLength(1)
    expect(wrapper.emitted('cancel')).toBeUndefined()
    expect(wrapper.emitted('saved')).toBeUndefined()
    expect(f.fetcher).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('emits expiry instead of claiming a save on 401', async () => {
    const f = fixture()
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, action: { kind: 'relocate', box } } })
    await wrapper.get('#movement-location').trigger('focus')
    await wrapper.findAll('[role="option"]').find(option => option.text().includes('Shelf'))!.trigger('click')
    f.fetcher.mockResolvedValueOnce(json({ code: 'UNAUTHORIZED', message: 'Sign in' }, 401))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('expired')).toHaveLength(1)
    expect(wrapper.emitted('saved')).toBeUndefined()
    wrapper.unmount()
  })
})


describe('physical sighting action', () => {
  it('retries a lost response with the exact location, version and key', async () => {
    const f = fixture()
    const wrapper = mount(LocalMovementForm, { props: { ...f.props, action: { kind: 'confirm', box } } })
    expect(wrapper.text()).toContain('Confirm only if you can physically see Box 10')
    expect(wrapper.find('#movement-location').exists()).toBe(false)
    expect(wrapper.find('#movement-quantity').exists()).toBe(false)
    expect(f.fetcher).not.toHaveBeenCalled()
    f.fetcher.mockRejectedValueOnce(new TypeError('response lost'))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('outcome could not be confirmed')
    const result = { container: { ...box, version: 4 }, confirmation: {
      locationId: garage.id, version: 4, recordedAt: '2026-12-07T12:00:00Z' } }
    f.fetcher.mockResolvedValueOnce(json(envelope(result)))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const [first, second] = f.requests()
    expect(f.requests()).toHaveLength(2)
    expect(first.headers.get('If-Match')).toBe('"3"')
    expect(second.headers.get('If-Match')).toBe('"3"')
    expect(first.headers.get('Idempotency-Key')).toBeTruthy()
    expect(second.headers.get('Idempotency-Key')).toBe(first.headers.get('Idempotency-Key'))
    expect(await first.json()).toEqual({ locationId: garage.id })
    expect(await second.json()).toEqual({ locationId: garage.id })
    expect(wrapper.emitted('saved')).toHaveLength(1)
    wrapper.unmount()
  })
})
