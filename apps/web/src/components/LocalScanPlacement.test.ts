import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalScanPlacement from './LocalScanPlacement.vue'
import LocalCameraScanner from './LocalCameraScanner.vue'
import { labelCode } from '../labelCode'
import LocalMovementForm from './LocalMovementForm.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'

const session: LocalSession = { accountId: '018f0000-0000-7000-8000-000000000001', groupId: '018f0000-0000-7000-8000-000000000002', username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const room: LocalInventory['Location'] = { id: '018f0000-0000-7000-8000-000000000003', groupId: session.groupId, version: 1, name: 'Garage', parentId: null }
const shelf = { ...room, id: '018f0000-0000-7000-8000-000000000004', name: 'Shelf', parentId: room.id }
const box: LocalInventory['Container'] = { id: '018f0000-0000-7000-8000-000000000005', groupId: session.groupId, number: 42, version: 3, label: 'Camping', description: null, locationId: room.id, moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null, storedFor: null, qrStatus: null, contentsStatus: null }
const other = { ...box, id: '018f0000-0000-7000-8000-000000000006', number: 43 }
function fixture(order: 'box' | 'location') {
  const fetcher = vi.fn<typeof fetch>()
  const wrapper = mount(LocalScanPlacement, { props: { order, inventory: createLocalApi(fetcher).forSession(session), locations: [room, shelf], lookupWarning: false }, global: { stubs: { LocalCameraScanner: true } } })
  const requests = () => fetcher.mock.calls.map(([request]) => request as Request)
  const writes = () => requests().filter(request => request.method !== 'GET')
  const pick = async (value: LocalInventory['LabelResolution']) => {
    const row = value.kind === 'container' ? value.container : value.location
    await wrapper.get('[aria-label="Scan item or box code"]').trigger('click')
    expect(wrapper.getComponent(LocalCameraScanner).props('productCodes')).toBe(false)
    fetcher.mockResolvedValueOnce(response(value))
    await wrapper.get('#selector-code').setValue(labelCode(value.kind, row))
    await wrapper.get('form:has(#selector-code)').trigger('submit')
    await flushPromises()
  }
  return { wrapper, fetcher, pick, requests, writes }
}
const response = (data: unknown) => new Response(JSON.stringify({ data, meta: { requestId: 'fixture' } }), { headers: { 'Content-Type': 'application/json' } })

describe('scan placement', () => {
  it('box first previews a destination and writes only on explicit confirmation', async () => {
    const { wrapper, fetcher, pick, writes } = fixture('box')
    await pick({ kind: 'container', container: box })
    await pick({ kind: 'location', location: shelf })
    expect(writes()).toHaveLength(0)
    expect(wrapper.text()).toContain('Garage / Shelf')
    fetcher.mockResolvedValueOnce(response({ ...box, locationId: shelf.id, version: 4 }))
    await wrapper.getComponent(LocalMovementForm).get('form').trigger('submit')
    await flushPromises()
    const request = writes()[0]!
    expect(request.method).toBe('POST')
    expect(request.headers.get('If-Match')).toBe('"3"')
    expect(request.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await request.json()).toEqual({ locationId: shelf.id })
    expect(wrapper.emitted('done')).toHaveLength(1)
    wrapper.unmount()
  })
  it('location first retains destination for the next box after each confirmed move', async () => {
    const { wrapper, fetcher, pick, writes } = fixture('location')
    await pick({ kind: 'location', location: shelf })
    await pick({ kind: 'container', container: box })
    fetcher.mockResolvedValueOnce(response({ ...box, locationId: shelf.id, version: 4 }))
    await wrapper.getComponent(LocalMovementForm).get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('done')).toBeUndefined()
    await pick({ kind: 'container', container: other })
    expect(wrapper.findComponent(LocalMovementForm).exists()).toBe(true)
    expect(writes()).toHaveLength(1)
    wrapper.unmount()
  })
  it('uses one searchable box picker and paged server locations outside the cache', async () => {
    const { wrapper, fetcher, requests, writes } = fixture('box')
    const page = (data: unknown[], number = 1, count = data.length) => new Response(JSON.stringify({ data, meta: { requestId: 'fixture', page: number, pageSize: 24, totalCount: count } }), { headers: { 'Content-Type': 'application/json' } })
    fetcher.mockResolvedValueOnce(page([box], 1, 25))
    await wrapper.get('#scan-placement-box-query').setValue('Camping')
    await wrapper.get('#scan-placement-box-query').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(new URL(requests()[0].url).searchParams.get('q')).toBe('Camping')
    fetcher.mockResolvedValueOnce(page([other], 2, 25))
    await wrapper.get('[aria-label="Boxes pages"]').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(new URL(requests()[1].url).searchParams.get('page')).toBe('2')
    await wrapper.get('[role="option"]').trigger('click')
    expect(wrapper.text()).toContain('Box 43')
    const remote = { ...shelf, id: '018f0000-0000-7000-8000-000000000012', name: 'Upper shelf' }
    fetcher.mockResolvedValueOnce(page([remote]))
    await wrapper.get('#scan-placement-location').setValue('Upper shelf')
    await wrapper.get('#scan-placement-location').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(new URL(requests()[2].url).searchParams.get('q')).toBe('Upper shelf')
    expect(wrapper.findComponent(LocalMovementForm).exists()).toBe(false)
    await wrapper.get('[role="option"]').trigger('click')
    expect(wrapper.text()).toContain('Garage / Upper shelf')
    expect(writes()).toHaveLength(0)
    fetcher.mockResolvedValueOnce(response({ ...other, locationId: remote.id, version: 4 }))
    await wrapper.getComponent(LocalMovementForm).get('form').trigger('submit')
    await flushPromises()
    expect(writes()).toHaveLength(1)
    expect(await writes()[0]!.json()).toEqual({ locationId: remote.id })
    expect(writes()[0]!.headers.get('If-Match')).toBe('"3"')
    expect(new URL(writes()[0]!.url).pathname).toContain(other.id)
    wrapper.unmount()
  })

  it('rejects wrong-type, mismatched and foreign QR results before selection', async () => {
    const { wrapper, fetcher, writes } = fixture('location')
    await wrapper.get('[aria-label="Scan item or box code"]').trigger('click')
    await wrapper.get('#selector-code').setValue(labelCode('location', shelf))
    const submit = () => wrapper.get('form:has(#selector-code)').trigger('submit')
    fetcher.mockResolvedValueOnce(response({ kind: 'container', container: box }))
    await submit()
    await flushPromises()
    expect(wrapper.text()).toContain('Scan a matching location label')
    fetcher.mockResolvedValueOnce(response({ kind: 'location', location: room }))
    await submit()
    await flushPromises()
    expect(wrapper.text()).toContain('Scan a matching location label')
    const foreign = { ...shelf, groupId: box.id }
    fetcher.mockResolvedValueOnce(response({ kind: 'location', location: foreign }))
    await wrapper.get('#selector-code').setValue(labelCode('location', foreign))
    await submit()
    await flushPromises()
    expect(wrapper.text()).toContain('Scan a matching location label')
    expect(wrapper.find('#scan-placement-box-query').exists()).toBe(false)
    expect(writes()).toHaveLength(0)
    wrapper.unmount()
  })

  it('creates a destination explicitly but never moves a box until the move is saved', async () => {
    const { wrapper, fetcher, pick, writes } = fixture('box')
    await pick({ kind: 'container', container: box })
    await wrapper.get('#scan-placement-location').trigger('focus')
    await wrapper.findAll('button').find(button => button.text() === '+ New location')!.trigger('click')
    expect(wrapper.findAll('button').find(button => button.text() === 'Done')!.attributes('disabled')).toBeDefined()
    await wrapper.get('#reference-name').setValue('Workshop')
    await wrapper.get('[aria-label="Location hierarchy"]').findAll('button')[0]!.trigger('click')
    const created = { ...room, id: '018f0000-0000-7000-8000-000000000013', name: 'Workshop' }
    fetcher.mockResolvedValueOnce(response(created))
    await wrapper.get('.local-location-create-form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Destination: Workshop')
    expect(writes()).toHaveLength(1)
    expect(await writes()[0]!.json()).toEqual({ name: 'Workshop', parentId: null })
    expect(new URL(writes()[0]!.url).pathname.endsWith('/locations')).toBe(true)
    fetcher.mockResolvedValueOnce(response({ ...box, locationId: created.id, version: 4 }))
    await wrapper.getComponent(LocalMovementForm).get('form').trigger('submit')
    await flushPromises()
    expect(writes()).toHaveLength(2)
    expect(await writes()[1]!.json()).toEqual({ locationId: created.id })
    wrapper.unmount()
  })

  it('ignores outdated box results and excludes boxes already at the destination', async () => {
    const { wrapper, fetcher, pick, requests, writes } = fixture('location')
    await pick({ kind: 'location', location: shelf })
    const page = (data: LocalInventory['Container'][]) => new Response(JSON.stringify({ data, meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: data.length } }), { headers: { 'Content-Type': 'application/json' } })
    let release!: (value: Response) => void
    fetcher.mockImplementationOnce(() => new Promise<Response>(resolve => { release = resolve }))
    await wrapper.get('#scan-placement-box-query').setValue('Old')
    await wrapper.get('#scan-placement-box-query').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    fetcher.mockResolvedValueOnce(page([other, { ...box, locationId: shelf.id }]))
    await wrapper.get('#scan-placement-box-query').setValue('New')
    await wrapper.get('#scan-placement-box-query').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    release(page([box]))
    await flushPromises()
    expect(new URL(requests()[2]!.url).searchParams.get('q')).toBe('New')
    const options = wrapper.findAll('[role="option"]')
    expect(options).toHaveLength(1)
    expect(options[0]!.text()).toContain('Box 43')
    expect(options[0]!.text()).toContain('Garage')
    expect(writes()).toHaveLength(0)
    await wrapper.get('[role="option"]').trigger('click')
    expect(wrapper.findComponent(LocalMovementForm).exists()).toBe(true)
    expect(writes()).toHaveLength(0)
    wrapper.unmount()
  })

  it('does not move or confirm a box already at the chosen location', async () => {
    const { wrapper, pick, writes } = fixture('location')
    await pick({ kind: 'location', location: room })
    await pick({ kind: 'container', container: box })
    expect(wrapper.text()).toContain('already at this location')
    expect(wrapper.findComponent(LocalMovementForm).exists()).toBe(false)
    expect(writes()).toHaveLength(0)
    wrapper.unmount()
  })
})
