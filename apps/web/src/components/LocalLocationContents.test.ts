import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalLocationContents from './LocalLocationContents.vue'
import { createLocalApi, type LocalSession, type LocalInventory } from '../localApi'

const groupId = '018f0000-0000-7000-8000-000000000001'
const locationId = '018f0000-0000-7000-8000-000000000002'
const boxId = '018f0000-0000-7000-8000-000000000003'
const session: LocalSession = { groupId, accountId: '018f0000-0000-7000-8000-000000000004', username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const box: LocalInventory['Container'] = { id: boxId, groupId, number: 42, version: 3, locationId, label: 'Tools', description: null, moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null, storedFor: null, qrStatus: null, contentsStatus: null }
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })

describe('expected boxes at one location', () => {
  it('uses scoped pagination, renders real sighting time and opens only explicitly', async () => {
    const fetcher = vi.fn<typeof fetch>()
    fetcher.mockResolvedValueOnce(json({ data: [{ container: box, confirmation: { locationId, version: 2, recordedAt: '2026-12-07T12:00:00Z' } }], meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: 25 } }))
    const state = { containerId: boxId, state: 'closed', packingBy: [{ accountId: session.accountId, displayName: 'Alex' }], closed: { at: '2026-12-23T00:00:00Z', byName: 'Alex' }, itemKinds: 1, countedUnits: 2 }
    fetcher.mockResolvedValueOnce(json({ data: [state], meta: { requestId: 'fixture' } }))
    fetcher.mockResolvedValueOnce(json({ data: [{ container: box, confirmation: null }], meta: { requestId: 'fixture', page: 2, pageSize: 24, totalCount: 25 } }))
    const wrapper = mount(LocalLocationContents, { props: { locationId, inventory: createLocalApi(fetcher).forSession(session) } })
    await flushPromises()
    const url = new URL((fetcher.mock.calls[0][0] as Request).url)
    expect(url.pathname).toBe('/api/boxtrack/v1/groups/' + groupId + '/locations/' + locationId + '/containers')
    expect(url.searchParams.get('pageSize')).toBe('24')
    expect(wrapper.get('.comb-box-state').text()).toBe('Closed')
    expect(wrapper.get('.comb-box-person').text()).toBe('Alex')
    expect(new URL((fetcher.mock.calls[1]![0] as Request).url).searchParams.getAll('containerId')).toEqual([boxId])
    expect(wrapper.get('time').attributes('datetime')).toBe('2026-12-07T12:00:00Z')
    expect(wrapper.emitted('box')).toBeUndefined()
    await wrapper.get('li button').trigger('click')
    expect(wrapper.emitted('box')).toEqual([[boxId]])
    await wrapper.get('nav button:last-child').trigger('click')
    await flushPromises()
    expect(new URL((fetcher.mock.calls[2][0] as Request).url).searchParams.get('page')).toBe('2')
    expect(wrapper.text()).toContain('Not physically confirmed at this location')
    expect(wrapper.find('time').exists()).toBe(false)
    wrapper.unmount()
  })
  it('distinguishes unavailable from empty and propagates session expiry', async () => {
    const fetcher = vi.fn<typeof fetch>()
    fetcher.mockResolvedValueOnce(json({ code: 'SERVICE_UNAVAILABLE', message: 'Unavailable' }, 503))
    fetcher.mockResolvedValueOnce(json({ data: [], meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: 0 } }))
    fetcher.mockResolvedValueOnce(json({ code: 'UNAUTHORIZED', message: 'Sign in' }, 401))
    const wrapper = mount(LocalLocationContents, { props: { locationId, inventory: createLocalApi(fetcher).forSession(session) } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Expected boxes unavailable')
    expect(wrapper.text()).not.toContain('No boxes directly assigned')
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('No boxes directly assigned here')
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('expired')).toHaveLength(1)
    wrapper.unmount()
  })
})
