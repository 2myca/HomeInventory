import { describe, expect, it, vi } from 'vitest'
import { createCandidateV2Api, type LocalInventory as V2 } from './generated/candidate-local-api'
import { createLocalApi, LocalApiError, type LocalSession } from './localApi'

const session: LocalSession = {
  accountId: '018f0000-0000-7000-8000-000000000001',
  groupId: '018f0000-0000-7000-8000-000000000002',
  username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200,
}
const placementId = '018f0000-0000-7000-8000-000000000003'
const boxId = '018f0000-0000-7000-8000-000000000004'
const itemId = '018f0000-0000-7000-8000-000000000005'
const body: V2['CreatePackedPlacement'] = { itemId, quantity: { amount: '999999999999.999999', unit: 'g' } }
const row: V2['Placement'] = { id: placementId, groupId: session.groupId, version: 1,
  itemId, containerId: boxId, locationId: null, locationNote: null, notes: null, quantity: body.quantity }
function json(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('generated isolated candidate transport', () => {
  it('sends exact canonical strings and existing stable replay headers exclusively to v2', async () => {
    const fetcher = vi.fn<typeof fetch>()
    const client = createCandidateV2Api(fetcher).forSession(session)
    const last = () => fetcher.mock.calls.at(-1)![0] as Request
    fetcher.mockResolvedValueOnce(json({ data: row, meta: { requestId: 'fixture' } }, 201))
    expect((await client.pack(boxId, body, 'stable-key')).data).toEqual(row)
    expect(new URL(last().url).pathname).toBe('/api/boxtrack/v2/groups/' + session.groupId + '/containers/' + boxId + '/placements')
    expect(last().credentials).toBe('same-origin')
    expect(last().redirect).toBe('error')
    expect(last().cache).toBe('no-store')
    expect(last().headers.get('X-CSRF')).toBe('1')
    expect(last().headers.get('Idempotency-Key')).toBe('stable-key')
    expect(last().headers.has('Authorization')).toBe(false)
    expect(await last().json()).toEqual(body)
    const debit: V2['ConsumePlacement'] = { quantity: { amount: '0.000001', unit: 'g' } }
    fetcher.mockRejectedValueOnce(new TypeError('uncertain network'))
    await expect(client.consume(placementId, debit, 1, 'consume-key')).rejects.toThrow('uncertain network')
    expect(last().headers.get('If-Match')).toBe('"1"')
    expect(last().headers.get('Idempotency-Key')).toBe('consume-key')
    expect(await last().json()).toEqual(debit)
    expect(fetcher).toHaveBeenCalledTimes(2)
    fetcher.mockResolvedValueOnce(json({ detail: 'candidate unavailable' }, 503))
    await expect(client.consume(placementId, debit, 1, 'consume-key')).rejects.toBeInstanceOf(LocalApiError)
    expect(fetcher).toHaveBeenCalledTimes(3)
    expect(new URL(last().url).pathname).toContain('/api/boxtrack/v2/')
  })
  it('shares local auth, does not change the default v1 transport and never falls back', async () => {
    const fetcher = vi.fn<typeof fetch>()
    const candidate = createCandidateV2Api(fetcher)
    fetcher.mockResolvedValueOnce(json(session))
    expect(await candidate.session()).toEqual(session)
    expect(new URL((fetcher.mock.calls.at(-1)![0] as Request).url).pathname).toBe('/api/local-auth/v1/session')
    fetcher.mockResolvedValueOnce(json({ data: [], meta: { requestId: 'fixture', page: 1, pageSize: 50, totalCount: 0 } }))
    await createLocalApi(fetcher).forSession(session).catalogue()
    expect(new URL((fetcher.mock.calls.at(-1)![0] as Request).url).pathname).toContain('/api/boxtrack/v1/')
    fetcher.mockResolvedValueOnce(json({ detail: 'not found' }, 404))
    await expect(candidate.forSession(session).catalogue()).rejects.toMatchObject({ status: 404 })
    expect(fetcher).toHaveBeenCalledTimes(3)
    expect(new URL((fetcher.mock.calls.at(-1)![0] as Request).url).pathname).toContain('/api/boxtrack/v2/')
  })
})
