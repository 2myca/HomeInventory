import { describe, expect, it, vi } from 'vitest'
import { createLocalApi, LocalApiError, type LocalSession, type LocalInventory } from './localApi'

const session: LocalSession = {
  accountId: '018f0000-0000-7000-8000-000000000001',
  groupId: '018f0000-0000-7000-8000-000000000002',
  username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200,
}
const room: LocalInventory['Location'] = {
  id: '018f0000-0000-7000-8000-000000000003', groupId: session.groupId,
  version: 7, name: 'Garage', parentId: null,
}
function json(value: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json', ...headers } })
}
function transport() {
  const fetcher = vi.fn<typeof fetch>()
  const api = createLocalApi(fetcher)
  const last = () => fetcher.mock.calls.at(-1)![0] as Request
  return { fetcher, api, last }
}

describe('authenticated generated client', () => {
  it('uses only same-origin cookie transport and browser CSRF on sign-in', async () => {
    const { fetcher, api, last } = transport()
    fetcher.mockResolvedValueOnce(json(session))
    expect(await api.login({ username: 'owner', password: 'fixture password' })).toEqual(session)
    expect(new URL(last().url).pathname).toBe('/api/local-auth/v1/login')
    expect(last().credentials).toBe('same-origin')
    expect(last().redirect).toBe('error')
    expect(last().headers.get('X-CSRF')).toBe('1')
    expect(last().headers.has('Authorization')).toBe(false)
    expect(await last().json()).toEqual({ username: 'owner', password: 'fixture password' })
    fetcher.mockResolvedValueOnce(json(session))
    expect(await api.session()).toEqual(session)
    expect(last().method).toBe('GET')
    fetcher.mockResolvedValueOnce(new Response(null, { status: 204 }))
    await api.logout(true)
    expect(new URL(last().url).pathname).toBe('/api/local-auth/v1/logout-all')
  })

  it('reads the single real data/meta envelope and retains pagination', async () => {
    const { fetcher, api, last } = transport()
    const envelope: LocalInventory['LocationPage'] = {
      data: [room], meta: { requestId: 'fixture', page: 2, pageSize: 1, totalCount: 2 },
    }
    fetcher.mockResolvedValueOnce(json(envelope))
    const result = await api.forSession(session).locations({ page: 2, pageSize: 1 })
    expect(result.data).toEqual([room])
    expect(result.meta.totalCount).toBe(2)
    const url = new URL(last().url)
    expect(url.pathname).toBe(`/api/boxtrack/v1/groups/${session.groupId}/locations`)
    expect(url.searchParams.get('page')).toBe('2')
  })

  it('preserves explicit replay keys and quoted versions without automatic retries', async () => {
    const { fetcher, api, last } = transport()
    const inventory = api.forSession(session)
    const envelope = { data: room, meta: { requestId: 'fixture' } }
    fetcher.mockResolvedValueOnce(json(envelope, 201))
    await inventory.createLocation({ name: 'Garage' }, 'stable-action')
    expect(last().headers.get('Idempotency-Key')).toBe('stable-action')
    expect(last().headers.get('If-Match')).toBeNull()
    fetcher.mockRejectedValueOnce(new TypeError('network failure'))
    await expect(inventory.updateLocation(room.id, { name: 'Shelf' }, 7)).rejects.toThrow('network failure')
    expect(fetcher).toHaveBeenCalledTimes(2)
    expect(last().headers.get('If-Match')).toBe('"7"')
    expect(last().headers.get('Idempotency-Key')).toBeNull()
    fetcher.mockResolvedValueOnce(json({ code: 'VERSION_MISMATCH', message: 'stale' }, 412))
    await expect(inventory.updateLocation(room.id, { name: 'Shelf' }, 7)).rejects.toMatchObject({ status: 412 })
    expect(fetcher).toHaveBeenCalledTimes(3)
    await expect(inventory.updateLocation(room.id, { name: 'Shelf' }, 0)).rejects.toThrow(RangeError)
    await expect(inventory.createLocation({ name: 'Shelf' }, '')).rejects.toThrow(RangeError)
    expect(fetcher).toHaveBeenCalledTimes(3)
  })

  it('reads and explicitly selects or clears a frozen purchase policy with versioned transport', async () => {
    const { fetcher, api, last } = transport()
    const inventory = api.forSession(session)
    const placementId = room.id
    const state: LocalInventory['PurchaseWarrantyState'] = { placementId, version: 7, assetId: null,
      purchase: null, policy: null, estimatedExtendedExpiry: null }
    fetcher.mockResolvedValueOnce(json({ data: state, meta: { requestId: 'fixture' } }))
    expect((await inventory.purchaseWarranty(placementId)).data).toEqual(state)
    expect(last().method).toBe('GET')
    expect(new URL(last().url).pathname).toBe('/api/boxtrack/v1/groups/' + session.groupId + '/placements/' + placementId + '/warranty-policy')
    const selection: LocalInventory['SetPurchaseWarranty'] = { policy: { policyId: room.id, policyVersion: 2 } }
    fetcher.mockResolvedValueOnce(json({ code: 'VERSION_MISMATCH' }, 412))
    await expect(inventory.setPurchaseWarranty(placementId, selection, 7)).rejects.toMatchObject({ status: 412 })
    expect(last().headers.get('If-Match')).toBe('"7"')
    expect(last().headers.get('X-CSRF')).toBe('1')
    expect(last().headers.get('Idempotency-Key')).toBeNull()
    expect(await last().json()).toEqual(selection)
    fetcher.mockResolvedValueOnce(json({ data: { ...state, version: 8 }, meta: { requestId: 'fixture' } }))
    await inventory.setPurchaseWarranty(placementId, { policy: null }, 7)
    expect(await last().json()).toEqual({ policy: null })
    fetcher.mockResolvedValueOnce(json({ data: [], meta: { requestId: 'fixture', page: 2, pageSize: 24, totalCount: 0 } }))
    await inventory.warrantyPolicies({ q: 'Card', page: 2, pageSize: 24 })
    expect(new URL(last().url).searchParams.get('q')).toBe('Card')
    expect(fetcher).toHaveBeenCalledTimes(4)
  })

  it('does not turn expired sessions, rate limits or failed logout into success', async () => {
    const { fetcher, api } = transport()
    fetcher.mockResolvedValueOnce(json({ code: 'UNAUTHORIZED', message: 'Sign in required' }, 401))
    await expect(api.session()).rejects.toBeInstanceOf(LocalApiError)
    fetcher.mockResolvedValueOnce(json({ code: 'RATE_LIMITED', message: 'Wait' }, 429, { 'Retry-After': '12' }))
    await expect(api.login({ username: 'owner', password: 'fixture' })).rejects.toMatchObject({ status: 429, retryAfter: '12' })
    fetcher.mockResolvedValueOnce(json({ code: 'SERVICE_UNAVAILABLE', message: 'Unavailable' }, 503))
    await expect(api.logout()).rejects.toMatchObject({ status: 503 })
    expect(fetcher).toHaveBeenCalledTimes(3)
  })
})
