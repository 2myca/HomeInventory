import { describe, expect, it, vi } from 'vitest'
import { createLocalApi, LocalApiError, type LocalSession, type LocalInventory } from './localApi'
import type { LocalInventory as V2 } from './generated/candidate-local-api'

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

  it('uses generated production transport with exact historical versions and explicit receipt', async () => {
    const { fetcher, api, last } = transport()
    const inventory = api.forSession(session)
    const plan: LocalInventory['SetProductionRecipe'] = { name: 'Recipe', inputs: [{ itemId: room.id, quantity: 3 }], outputs: [{ itemId: session.accountId, quantity: 10 }] }
    const historical = { id: room.id, version: 1, ...plan }
    fetcher.mockResolvedValueOnce(json({ data: historical, meta: { requestId: 'fixture' } }, 201))
    expect((await inventory.createProductionRecipe(plan, 'recipe-key')).data).toEqual(historical)
    expect(last().headers.get('Idempotency-Key')).toBe('recipe-key')
    expect(last().headers.get('If-Match')).toBeNull()
    fetcher.mockResolvedValueOnce(json({ data: { ...historical, version: 2 }, meta: { requestId: 'fixture' } }))
    await inventory.reviseProductionRecipe(room.id, plan, 1, 'revise-key')
    expect(last().method).toBe('PATCH')
    expect(last().headers.get('If-Match')).toBe('"1"')
    expect(last().headers.get('Idempotency-Key')).toBe('revise-key')
    fetcher.mockResolvedValueOnce(json({ data: historical, meta: { requestId: 'fixture' } }))
    await inventory.productionRecipeRevision(room.id, 1)
    expect(new URL(last().url).pathname).toContain('/production-recipes/' + room.id + '/revisions/1')
    const body: LocalInventory['CompleteProduction'] = {
      recipe: { id: room.id, version: 1 },
      inputs: [{ placementId: room.id, version: 7, quantity: 3 }],
      outputs: [{ itemId: session.accountId, quantity: 10, containerId: null, locationId: room.id,
        purpose: 'sale', batchCode: null, producedOn: '2026-12-09', expiresOn: null }],
    }
    fetcher.mockResolvedValueOnce(json({ code: 'VERSION_MISMATCH' }, 412))
    await expect(inventory.completeProduction(body, 'production-key')).rejects.toMatchObject({ status: 412 })
    expect(last().headers.get('Idempotency-Key')).toBe('production-key')
    expect(last().headers.get('If-Match')).toBeNull()
    expect(await last().json()).toEqual(body)
    expect(fetcher).toHaveBeenCalledTimes(4)
    fetcher.mockResolvedValueOnce(json({ data: null, meta: { requestId: 'fixture' } }))
    expect((await inventory.productionProducer(room.id)).data).toBeNull()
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


describe('multi-box transport (Amendment 3)', () => {
  it('sends exact CAS bodies and CSRF on all six session POSTs, without receipts or If-Match', async () => {
    const { fetcher, api, last } = transport()
    const inventory = api.forSession(session)
    const token = session.accountId
    const boxId = room.id
    const expected = { expectedSessionId: token }
    const calls: [string, object, () => Promise<unknown>][] = [
      ['boxes', { containerId: boxId, ...expected }, () => inventory.openPackingSessionBox({ containerId: boxId, ...expected })],
      ['active', { containerId: boxId, ...expected }, () => inventory.setPackingSessionActiveBox({ containerId: boxId, ...expected })],
      ['area', { locationId: room.id, ...expected }, () => inventory.setPackingSessionArea({ locationId: room.id, ...expected })],
      ['boxes/' + boxId + '/close', expected, () => inventory.closePackingSessionBox(boxId, expected)],
      ['boxes/' + boxId + '/reopen', expected, () => inventory.reopenPackingSessionBox(boxId, expected)],
      ['finish', { ...expected, closeBoxes: false }, () => inventory.finishPackingSession({ ...expected, closeBoxes: false })],
    ]
    for (const [path, body, send] of calls) {
      fetcher.mockResolvedValueOnce(json({ data: { sessionId: null, area: null, activeBoxId: null, boxes: [] }, meta: { requestId: 'test' } }))
      await send()
      expect(last().method).toBe('POST')
      expect(new URL(last().url).pathname).toBe('/api/boxtrack/v1/groups/' + session.groupId + '/packing-session/' + path)
      expect(last().headers.get('X-CSRF')).toBe('1')
      expect(last().headers.has('Idempotency-Key')).toBe(false)
      expect(last().headers.has('If-Match')).toBe(false)
      expect(await last().json()).toEqual(body)
    }
  })

  it('keeps "at least one change" in the generated types of both versions', () => {
    // Fails the type check when a schema change makes the generated type looser, such as unknown.
    // @ts-expect-error a detail change names something to change
    const empty: [LocalInventory['SetSegmentDetails'], V2['SetSegmentDetails']] = [{}, {}]
    // @ts-expect-error a quantity alone changes nothing
    const alone: LocalInventory['SetSegmentDetails'] = { quantity: 1 }
    // @ts-expect-error the same for v2
    const aloneV2: V2['SetSegmentDetails'] = { quantity: { amount: '1', unit: 'count' } }
    // @ts-expect-error dates are text
    const wrong: LocalInventory['SetSegmentDetails'] = { purchasedOn: 2021 }
    const right: LocalInventory['SetSegmentDetails'][] = [{ purchasedOn: null }, { purchaseStore: 'Shop', quantity: 1 }, { details: [{ definitionId: room.id, value: 'x' }] }]
    expect([empty, alone, aloneV2, wrong, right]).toHaveLength(5)
  })
  it('sends detail and barcode writes with their version and receipt key, and Undo with a key alone', async () => {
    const { fetcher, api, last } = transport()
    const client = api.forSession(session)
    const id = '018f0000-0000-7000-8000-000000000009'
    const base = '/api/boxtrack/v1/groups/' + session.groupId
    const requests: [() => Promise<unknown>, string, string, unknown, string | null][] = [
      [() => client.createTypeDetail(id, { key: 'colour', label: 'Colour', kind: 'short_text' }, 'k'), 'POST', `/catalogue-items/${id}/details`, { key: 'colour', label: 'Colour', kind: 'short_text' }, null],
      [() => client.updateTypeDetail(id, id, { archived: true }, 3, 'k'), 'PATCH', `/catalogue-items/${id}/details/${id}`, { archived: true }, '"3"'],
      [() => client.changeTypeBarcodes(id, { action: 'add', code: '000123' }, 4, 'k'), 'PATCH', `/catalogue-items/${id}/barcodes`, { action: 'add', code: '000123' }, '"4"'],
      [() => client.setSegmentDetails(id, { purchaseStore: null, quantity: 2 }, 5, 'k'), 'PATCH', `/placements/${id}/details`, { purchaseStore: null, quantity: 2 }, '"5"'],
      [() => client.undoSegmentDetails(id, 'k'), 'POST', `/detail-changes/${id}/undo`, {}, null],
    ]
    for (const [send, method, path, body, version] of requests) {
      fetcher.mockResolvedValueOnce(json({ data: {}, meta: { requestId: 'fixture' } }))
      await send()
      const request = last()
      expect([request.method, new URL(request.url).pathname, request.headers.get('If-Match')]).toEqual([method, base + path, version])
      expect([request.headers.get('Idempotency-Key'), request.headers.get('X-CSRF')]).toEqual(['k', '1'])
      expect(await request.json()).toEqual(body)
    }
  })
  it('reads a display group and changes it with its token and receipt key', async () => {
    const { fetcher, api, last } = transport()
    const client = api.forSession(session)
    const id = '018f0000-0000-7000-8000-000000000009'
    const path = '/api/boxtrack/v1/groups/' + session.groupId + '/placements/' + id + '/group-details'
    const token = 'a1'.repeat(32)
    fetcher.mockResolvedValueOnce(json({ data: { token }, meta: { requestId: 'fixture' } }))
    expect((await client.groupDetails(id)).data.token).toBe(token)
    expect([last().method, new URL(last().url).pathname]).toEqual(['GET', path])
    fetcher.mockResolvedValueOnce(json({ data: {}, meta: { requestId: 'fixture' } }))
    await client.setGroupDetails(id, { purchaseStore: 'Shop', quantity: 2 }, token, 'k')
    expect([last().method, new URL(last().url).pathname]).toEqual(['PATCH', path])
    expect(['If-Match', 'Idempotency-Key', 'X-CSRF'].map(name => last().headers.get(name))).toEqual([`"${token}"`, 'k', '1'])
    expect(await last().json()).toEqual({ purchaseStore: 'Shop', quantity: 2 })
    // @ts-expect-error a group change names something to change, in both versions
    const empty: [LocalInventory['SetGroupDetails'], V2['SetGroupDetails']] = [{}, {}]
    // @ts-expect-error a quantity alone changes nothing
    const alone: LocalInventory['SetGroupDetails'] = { quantity: 1 }
    expect([empty, alone]).toHaveLength(2)
  })
  it('reads the household settings and changes them with their version and receipt key', async () => {
    const { fetcher, api, last } = transport()
    const client = api.forSession(session)
    const path = '/api/boxtrack/v1/groups/' + session.groupId + '/household-settings'
    fetcher.mockResolvedValueOnce(json({ data: { defaultCurrency: 'CAD', version: 1 }, meta: { requestId: 'fixture' } }))
    expect((await client.householdSettings()).data).toEqual({ defaultCurrency: 'CAD', version: 1 })
    expect([last().method, new URL(last().url).pathname]).toEqual(['GET', path])
    fetcher.mockResolvedValueOnce(json({ data: { defaultCurrency: 'USD', version: 2 }, meta: { requestId: 'fixture' } }))
    await client.updateHouseholdSettings({ defaultCurrency: 'USD' }, 1, 'k')
    expect([last().method, new URL(last().url).pathname]).toEqual(['PATCH', path])
    expect(['If-Match', 'Idempotency-Key', 'X-CSRF'].map(name => last().headers.get(name))).toEqual(['"1"', 'k', '1'])
    expect(await last().json()).toEqual({ defaultCurrency: 'USD' })
    // @ts-expect-error only listed codes, in capitals
    const wrong: [LocalInventory['SetHouseholdSettings'], V2['SetHouseholdSettings']] = [{ defaultCurrency: 'usd' }, { defaultCurrency: 'usd' }]
    expect(wrong).toHaveLength(2)
  })
  it('reads the settings and changes one at one level with its version and receipt key', async () => {
    const { fetcher, api, last } = transport()
    const client = api.forSession(session)
    const path = '/api/boxtrack/v1/groups/' + session.groupId + '/settings'
    fetcher.mockResolvedValueOnce(json({ data: { settings: [] }, meta: { requestId: 'fixture' } }))
    expect((await client.settings()).data.settings).toEqual([])
    expect([last().method, new URL(last().url).pathname]).toEqual(['GET', path])
    const change: LocalInventory['SettingChange'] = { key: 'lookup.online', level: 'global', value: false, locked: true, version: 4 }
    fetcher.mockResolvedValueOnce(json({ data: change, meta: { requestId: 'fixture' } }))
    expect((await client.updateSetting('lookup.online', 'global', { value: false, locked: true }, 3, 'k')).data).toEqual(change)
    expect([last().method, new URL(last().url).pathname]).toEqual(['PATCH', path + '/lookup.online/global'])
    expect(['If-Match', 'Idempotency-Key', 'X-CSRF'].map(name => last().headers.get(name))).toEqual(['"3"', 'k', '1'])
    expect(await last().json()).toEqual({ value: false, locked: true })
    fetcher.mockResolvedValueOnce(json({ data: { ...change, value: null, locked: false }, meta: { requestId: 'fixture' } }))
    await client.updateSetting('lookup.online', 'global', { value: null }, 4, 'k2')
    expect(await last().json()).toEqual({ value: null })  // a reset is sent, not left out
    // @ts-expect-error only declared settings, in both versions
    const key: [LocalInventory['SettingKey'], V2['SettingKey']] = ['lookup.offline', 'lookup.offline']
    // @ts-expect-error the device level never reaches the server
    const level: LocalInventory['SettingLevel'] = 'device'
    // @ts-expect-error a lock alone changes nothing
    const alone: LocalInventory['SetSetting'] = { locked: true }
    expect([key, level, alone]).toHaveLength(3)
  })
  it('turns online lookup off and looks up a barcode without a write', async () => {
    const { fetcher, api, last } = transport()
    const client = api.forSession(session)
    const base = '/api/boxtrack/v1/groups/' + session.groupId
    fetcher.mockResolvedValueOnce(json({ data: { defaultCurrency: 'CAD', onlineLookup: false, canManage: true, version: 2 }, meta: { requestId: 'fixture' } }))
    expect((await client.updateHouseholdSettings({ onlineLookup: false }, 1, 'k')).data).toMatchObject({ onlineLookup: false, canManage: true })
    expect(await last().json()).toEqual({ onlineLookup: false })
    const answer: LocalInventory['BarcodeLookupEnvelope'] = {
      data: {
        code: '0036000291452', source: 'openfoodfacts', cached: true, global: [],
        household: { types: [], typeCount: 0, stock: [], stockCount: 0 },
        suggestion: { name: 'Tomato ketchup', brand: null, quantity: '570 g' },
        attribution: { text: 'Fixture', url: 'https://example.test', licenseUrl: 'https://example.test/license' },
        attempts: [{ provider: 'household', outcome: 'miss' }, { provider: 'global', outcome: 'miss' }, { provider: 'cache', outcome: 'hit' }],
      }, meta: { requestId: 'fixture' },
    }
    fetcher.mockResolvedValueOnce(json(answer))
    expect(await client.lookUpBarcode('036000291452')).toEqual(answer)
    expect([last().method, new URL(last().url).pathname]).toEqual(['GET', base + '/barcodes/036000291452/lookup'])
    fetcher.mockResolvedValueOnce(json({ code: 'SERVICE_UNAVAILABLE' }, 503))
    await expect(client.lookUpBarcode('036000291452')).rejects.toBeInstanceOf(LocalApiError)
  })
  it('reads store names for suggestions, with and without a search', async () => {
    const { fetcher, api, last } = transport()
    const client = api.forSession(session)
    const answer: LocalInventory['StoreNameListEnvelope'] = { data: [{ name: 'Costco', useCount: 3 }], meta: { requestId: 'fixture' } }
    fetcher.mockResolvedValueOnce(json(answer))
    expect(await client.storeNames()).toEqual(answer)
    expect([last().method, new URL(last().url).pathname, new URL(last().url).search])
      .toEqual(['GET', `/api/boxtrack/v1/groups/${session.groupId}/stores`, ''])
    fetcher.mockResolvedValueOnce(json({ ...answer, data: [] }))
    expect((await client.storeNames({ q: '50% & more', limit: 5 })).data).toEqual([])
    expect(Object.fromEntries(new URL(last().url).searchParams)).toEqual({ q: '50% & more', limit: '5' })
  })
  it('retains stock and per-box state on 304, isolates cache keys, and leaves batch reads unconditional', async () => {
    const { fetcher, api, last } = transport()
    const inventory = api.forSession(session)
    const stock = { data: [], meta: { requestId: 'stock', totalCount: 0, page: 1, pageSize: 200 } }
    const state = { data: { containerId: room.id, state: 'closed', packingBy: [], closed: null, itemKinds: 0, countedUnits: 0 }, meta: { requestId: 'state' } }
    fetcher.mockResolvedValueOnce(json(stock, 200, { ETag: '"stock-v1"' }))
    expect(await inventory.containerStock(room.id, { page: 1, pageSize: 200 })).toEqual(stock)
    expect(last().headers.get('If-None-Match')).toBeNull()
    fetcher.mockResolvedValueOnce(new Response(null, { status: 304, headers: { ETag: '"stock-v1"' } }))
    expect(await inventory.containerStock(room.id, { page: 1, pageSize: 200 })).toEqual(stock)
    expect(last().headers.get('If-None-Match')).toBe('"stock-v1"')
    fetcher.mockResolvedValueOnce(json(stock, 200, { ETag: '"other-page"' }))
    await inventory.containerStock(room.id, { page: 2, pageSize: 200 })
    expect(last().headers.get('If-None-Match')).toBeNull()
    fetcher.mockResolvedValueOnce(json(state, 200, { ETag: '"state-v1"' }))
    expect(await inventory.containerPackingState(room.id)).toEqual(state)
    expect(last().headers.get('If-None-Match')).toBeNull()
    fetcher.mockResolvedValueOnce(new Response(null, { status: 304, headers: { ETag: '"state-v1"' } }))
    expect(await inventory.containerPackingState(room.id)).toEqual(state)
    expect(last().headers.get('If-None-Match')).toBe('"state-v1"')
    fetcher.mockResolvedValueOnce(json({ data: [state.data], meta: { requestId: 'batch' } }))
    await inventory.containerPackingStates([room.id])
    expect(last().headers.get('If-None-Match')).toBeNull()
  })
})
