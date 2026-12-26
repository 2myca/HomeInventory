import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia } from 'pinia'
import { clearPackingAccount, usePackingStore } from './packing'
import { canRetry, type PackingRequest } from '../packingRequest'
import { LocalApiError, type LocalInventory } from '../localApi'
import { emptySession, suggestedBox, type PackingSession, type SessionBox } from '../packingSession'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const key = (a: number, g: number, s: number) => 'comb.packing.session.v1:' + [id(a), id(g), id(s)].join(':')
const location = { id: id(31), groupId: id(2), version: 1, name: 'Garage', parentId: null }
const box = (n: number): SessionBox => ({
  box: { id: id(n), groupId: id(2), number: n, version: 1, label: null, description: null, locationId: null,
    moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null, storedFor: null, qrStatus: null, contentsStatus: null },
  openedAt: null, state: 'packing', packingBy: [], closed: null, itemKinds: 0, countedUnits: 0,
})
const both: PackingSession = { sessionId: id(9), area: null, activeBoxId: id(3), boxes: [box(3), box(4)] }
const envelope = (data: PackingSession) => ({ data, meta: { requestId: 'x' } })
const request: PackingRequest = { kind: 'undo', pathIds: [id(50)], body: { packingSessionId: id(9) },
  ifMatch: null, idempotencyKey: id(55), label: 'Undid item', startedAt: Date.now() }

describe('packing session store', () => {
  beforeEach(() => localStorage.clear())
  it('migrates the legacy area once, then uses server area and never persists it', async () => {
    localStorage.setItem(key(1, 2, 9), JSON.stringify({ areaId: location.id, createdItemIds: [id(5)] }))
    const migrated = { ...both, area: location }
    const inventory = {
      packingSession: vi.fn(async () => envelope(both)),
      setPackingSessionArea: vi.fn(async () => envelope(migrated)),
    }
    const store = usePackingStore(createPinia())
    await store.load(inventory as never, vi.fn(), id(1), id(2))
    expect(inventory.setPackingSessionArea).toHaveBeenCalledExactlyOnceWith({ locationId: location.id, expectedSessionId: id(9) })
    expect(store.areaId).toBe(location.id)
    expect(store.createdItemIds).toEqual([id(5)])
    expect(JSON.parse(localStorage.getItem(key(1, 2, 9))!)).not.toHaveProperty('areaId')
    inventory.packingSession.mockResolvedValue(envelope(migrated))
    await store.load(inventory as never, vi.fn(), id(1), id(2))
    expect(inventory.setPackingSessionArea).toHaveBeenCalledTimes(1)
  })
  it('persists stock descriptors, expires them conservatively and prunes only the same account/household', () => {
    const store = usePackingStore(createPinia())
    store.bindSession(id(1), id(2), id(9))
    store.setPending(request)
    localStorage.setItem(key(1, 2, 8), '{}')
    localStorage.setItem(key(1, 3, 8), '{}')
    const reopened = usePackingStore(createPinia())
    reopened.bindSession(id(1), id(2), id(9))
    expect(reopened.pending).toEqual(request)
    expect(canRetry(reopened.pending!, request.startedAt + 23 * 60 * 60 * 1000)).toBe(false)
    expect(canRetry(reopened.pending!, request.startedAt - 1)).toBe(false)
    expect(localStorage.getItem(key(1, 2, 8))).toBeNull()
    expect(localStorage.getItem(key(1, 3, 8))).not.toBeNull()
    reopened.setPending(null)
    expect(reopened.pending).toBeNull()
  })
  it('closes one box, switches to next active and removes the key after last close', async () => {
    const store = usePackingStore(createPinia())
    const inventory = {
      packingSession: vi.fn(async () => envelope(both)),
      closePackingSessionBox: vi.fn().mockResolvedValueOnce(envelope({ ...both, boxes: [box(4)], activeBoxId: id(4) })).mockResolvedValueOnce(envelope(emptySession())),
    }
    await store.load(inventory as never, vi.fn(), id(1), id(2))
    store.markCreated(id(5))
    expect(await store.change(inventory as never, { kind: 'close', containerId: id(3) }, vi.fn())).toBe(true)
    expect(store.activeBox?.id).toBe(id(4))
    expect(store.session?.sessionId).toBe(id(9))
    expect(await store.change(inventory as never, { kind: 'close', containerId: id(4) }, vi.fn())).toBe(true)
    expect(store.session?.sessionId).toBeNull()
    expect(localStorage.getItem(key(1, 2, 9))).toBeNull()
  })
  it.each([true, false])('finishes with closeBoxes=%s', async closeBoxes => {
    const store = usePackingStore(createPinia())
    const inventory = { packingSession: vi.fn(async () => envelope(both)), finishPackingSession: vi.fn(async () => envelope(emptySession())) }
    await store.load(inventory as never, vi.fn())
    expect(await store.change(inventory as never, { kind: 'finish', closeBoxes }, vi.fn())).toBe(true)
    expect(inventory.finishPackingSession).toHaveBeenCalledExactlyOnceWith({ expectedSessionId: id(9), closeBoxes })
  })
  it('reconciles a lost active-switch response without replay, and does not persist a receipt', async () => {
    const store = usePackingStore(createPinia())
    const inventory = {
      packingSession: vi.fn().mockResolvedValueOnce(envelope(both)).mockResolvedValueOnce(envelope({ ...both, activeBoxId: id(4) })),
      setPackingSessionActiveBox: vi.fn().mockRejectedValue(new TypeError('lost response')),
    }
    await store.load(inventory as never, vi.fn(), id(1), id(2))
    expect(await store.change(inventory as never, { kind: 'active', containerId: id(4) }, vi.fn())).toBe(true)
    expect(inventory.setPackingSessionActiveBox).toHaveBeenCalledExactlyOnceWith({ containerId: id(4), expectedSessionId: id(9) })
    expect(store.activeBox?.id).toBe(id(4))
    expect(store.pending).toBeNull()
    expect(localStorage.getItem(key(1, 2, 9))).toBeNull()
  })
  it('re-reads the box on uncertain close, but does not confirm absent intended state', async () => {
    const store = usePackingStore(createPinia())
    const inventory = { packingSession: vi.fn().mockResolvedValueOnce(envelope(both)).mockResolvedValueOnce(envelope({ ...both, activeBoxId: id(4), boxes: [box(4)] })),
      closePackingSessionBox: vi.fn().mockRejectedValue(new TypeError('timeout')),
      containerPackingState: vi.fn(async () => ({ data: { state: 'packing' } })),
    }
    await store.load(inventory as never, vi.fn())
    expect(await store.change(inventory as never, { kind: 'close', containerId: id(3) }, vi.fn())).toBe(false)
    expect(inventory.containerPackingState).toHaveBeenCalledExactlyOnceWith(id(3))
    expect(store.error).toBe("Couldn't confirm. Try again")
    expect(inventory.closePackingSessionBox).toHaveBeenCalledTimes(1)
  })
  it('ignores malformed stored values', () => {
    localStorage.setItem(key(1, 2, 9), '{"areaId":"../x","createdItemIds":[1,"bad"]}')
    const store = usePackingStore(createPinia())
    store.bindSession(id(1), id(2), id(9))
    expect(store.areaId).toBeNull()
    expect(store.createdItemIds).toEqual([])
  })
  it('drops stale response after reset and propagates 401', async () => {
    const store = usePackingStore(createPinia())
    let release!: (value: unknown) => void
    const inventory = { packingSession: vi.fn(() => new Promise(resolve => { release = resolve })) }
    const expired = vi.fn()
    const loading = store.load(inventory as never, expired)
    store.reset()
    release(envelope(both))
    await loading
    expect(store.session).toBeNull()
    expect(store.busy).toBe(false)
    inventory.packingSession.mockRejectedValueOnce(new LocalApiError(401, undefined, null))
    await store.load(inventory as never, expired)
    expect(expired).toHaveBeenCalledOnce()
  })
  it('clears all session keys for only the signing-out account', () => {
    for (const k of [key(1, 2, 9), key(1, 3, 8), key(2, 3, 8)]) localStorage.setItem(k, '{}')
    clearPackingAccount(id(1))
    expect(localStorage.getItem(key(1, 2, 9))).toBeNull()
    expect(localStorage.getItem(key(1, 3, 8))).toBeNull()
    expect(localStorage.getItem(key(2, 3, 8))).toBe('{}')
  })
  it('suggests most recent non-undone inbound same-category addition to an open box', () => {
    const row = (n: number, kind: LocalInventory['PackingAddition']['kind'], containerId: string, itemCategory: string | null, undoneAt: string | null = null): LocalInventory['PackingAddition'] =>
      ({ id: id(n), kind, containerId, itemCategory, itemId: id(5), itemName: 'Test', quantity: 1, occurredAt: '2026-12-23T00:00:00Z', undoneAt })
    const history = [row(60, 'transfer_out', id(3), 'Tools'), row(59, 'acquire', id(3), 'Tools', '2026-12-23T00:00:00Z'), row(58, 'transfer', id(7), 'Tools'), row(57, 'acquire', id(4), 'Tools')]
    expect(suggestedBox(history, 'Tools', both.boxes, id(3))).toBe(id(4))
    expect(suggestedBox(history, 'Linen', both.boxes, id(3))).toBe(id(3))
  })
})
