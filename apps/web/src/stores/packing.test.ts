import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia } from 'pinia'
import { usePackingStore } from './packing'
import { LocalApiError } from '../localApi'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')

describe('packing store', () => {
  beforeEach(() => localStorage.clear())

  it('persists the area per account, household and session, never across sessions', () => {
    const store = usePackingStore(createPinia())
    store.bindSession(id(1), id(2), id(9))
    store.setArea(id(31))
    store.markCreated(id(5))
    const reopened = usePackingStore(createPinia())
    reopened.bindSession(id(1), id(2), id(9))
    expect(reopened.areaId).toBe(id(31))
    expect(reopened.createdItemIds).toEqual([id(5)])
    reopened.bindSession(id(1), id(2), id(10))
    expect(reopened.areaId).toBeNull()
    reopened.bindSession(id(7), id(2), id(9))
    expect(reopened.areaId).toBeNull()
    expect(reopened.createdItemIds).toEqual([])
  })

  it('ignores malformed stored values', () => {
    localStorage.setItem('comb.packing.session.v1:' + [id(1), id(2), id(9)].join(':'), '{"areaId":"../x","createdItemIds":[1,"bad"]}')
    const store = usePackingStore(createPinia())
    store.bindSession(id(1), id(2), id(9))
    expect(store.areaId).toBeNull()
    expect(store.createdItemIds).toEqual([])
  })

  it('loads and changes the continuation, and drops a response after reset', async () => {
    const store = usePackingStore(createPinia())
    let release!: (value: unknown) => void
    const inventory = {
      packingContinuation: vi.fn(() => new Promise(resolve => { release = resolve })),
      setPackingContinuation: vi.fn(async () => ({ data: { box: null, sessionId: null }, meta: { requestId: 'x' } })),
    }
    const expired = vi.fn()
    const loading = store.load(inventory as never, expired)
    store.reset()
    release({ data: { box: null, sessionId: id(9) }, meta: { requestId: 'x' } })
    await loading
    expect(store.continuation).toBeNull()
    expect(store.busy).toBe(false)
    inventory.packingContinuation.mockResolvedValueOnce({ data: { box: null, sessionId: id(9) }, meta: { requestId: 'x' } })
    await store.load(inventory as never, expired)
    expect(store.continuation?.sessionId).toBe(id(9))
    expect(await store.change(inventory as never, null, expired)).toBe(true)
    expect(inventory.setPackingContinuation).toHaveBeenCalledWith({ containerId: null, expectedSessionId: id(9) })
    inventory.packingContinuation.mockRejectedValueOnce(new LocalApiError(401, undefined, null))
    await store.load(inventory as never, expired)
    expect(expired).toHaveBeenCalledOnce()
  })
})
