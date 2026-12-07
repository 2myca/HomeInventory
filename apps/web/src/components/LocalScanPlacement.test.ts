import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalScanPlacement from './LocalScanPlacement.vue'
import LocalLabelLookup from './LocalLabelLookup.vue'
import LocalMovementForm from './LocalMovementForm.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'

const session: LocalSession = { accountId: '018f0000-0000-7000-8000-000000000001', groupId: '018f0000-0000-7000-8000-000000000002', username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const room: LocalInventory['Location'] = { id: '018f0000-0000-7000-8000-000000000003', groupId: session.groupId, version: 1, name: 'Garage', parentId: null }
const shelf = { ...room, id: '018f0000-0000-7000-8000-000000000004', name: 'Shelf', parentId: room.id }
const box: LocalInventory['Container'] = { id: '018f0000-0000-7000-8000-000000000005', groupId: session.groupId, number: 42, version: 3, label: 'Camping', description: null, locationId: room.id, moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null, storedFor: null, qrStatus: null, contentsStatus: null }
const other = { ...box, id: '018f0000-0000-7000-8000-000000000006', number: 43 }
function fixture(order: 'box' | 'location') {
  const fetcher = vi.fn<typeof fetch>()
  const wrapper = mount(LocalScanPlacement, { props: { order, inventory: createLocalApi(fetcher).forSession(session), locations: [room, shelf], lookupWarning: false } })
  const pick = async (value: LocalInventory['LabelResolution']) => {
    wrapper.getComponent(LocalLabelLookup).vm.$emit('selected', value)
    await flushPromises()
  }
  return { wrapper, fetcher, pick }
}
const response = (data: unknown) => new Response(JSON.stringify({ data, meta: { requestId: 'fixture' } }), { headers: { 'Content-Type': 'application/json' } })

describe('scan placement', () => {
  it('box first previews a destination and writes only on explicit confirmation', async () => {
    const { wrapper, fetcher, pick } = fixture('box')
    await pick({ kind: 'container', container: box })
    await pick({ kind: 'location', location: shelf })
    expect(fetcher).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Garage / Shelf')
    fetcher.mockResolvedValueOnce(response({ ...box, locationId: shelf.id, version: 4 }))
    await wrapper.getComponent(LocalMovementForm).get('form').trigger('submit')
    await flushPromises()
    const request = fetcher.mock.calls[0][0] as Request
    expect(request.method).toBe('POST')
    expect(request.headers.get('If-Match')).toBe('"3"')
    expect(request.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await request.json()).toEqual({ locationId: shelf.id })
    expect(wrapper.emitted('done')).toHaveLength(1)
    wrapper.unmount()
  })
  it('location first retains destination for the next box after each confirmed move', async () => {
    const { wrapper, fetcher, pick } = fixture('location')
    await pick({ kind: 'location', location: shelf })
    await pick({ kind: 'container', container: box })
    fetcher.mockResolvedValueOnce(response({ ...box, locationId: shelf.id, version: 4 }))
    await wrapper.getComponent(LocalMovementForm).get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('done')).toBeUndefined()
    await pick({ kind: 'container', container: other })
    expect(wrapper.findComponent(LocalMovementForm).exists()).toBe(true)
    expect(fetcher).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
  it('does not move or confirm a box already at the chosen location', async () => {
    const { wrapper, fetcher, pick } = fixture('location')
    await pick({ kind: 'location', location: room })
    await pick({ kind: 'container', container: box })
    expect(wrapper.text()).toContain('already at this location')
    expect(wrapper.findComponent(LocalMovementForm).exists()).toBe(false)
    expect(fetcher).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
