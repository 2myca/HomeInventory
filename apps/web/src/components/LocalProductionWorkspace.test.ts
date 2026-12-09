import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalProductionWorkspace from './LocalProductionWorkspace.vue'
import { createLocalApi, type LocalSession, type LocalInventory } from '../localApi'

const groupId = '018f0000-0000-7000-8000-000000000001'
const id = '018f0000-0000-7000-8000-000000000002'
const session: LocalSession = { groupId, accountId: id, username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const saved: LocalInventory['ProductionRecipe'] = { id, version: 1, name: 'Jam', inputs: [{ itemId: id, quantity: 3 }], outputs: [{ itemId: id, quantity: 10 }] }
const meta = { requestId: 'fixture' }
function response(data: unknown, status = 200) { return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } }) }
describe('production recipe workspace', () => {
  it('opens exact history without submitting a mutation', async () => {
    const fetcher = vi.fn<typeof fetch>(async input => {
      const url = new URL((input as Request).url)
      if (url.pathname.endsWith('/revisions/1')) return response({ data: saved, meta })
      if (url.pathname.endsWith('/revisions')) return response({ data: [{ id, version: 1, name: 'Jam' }], meta: { ...meta, page: 1, pageSize: 12, totalCount: 1 } })
      return response({ code: 'NOT_FOUND' }, 404)
    })
    const wrapper = mount(LocalProductionWorkspace, { props: { route: { kind: 'production', groupId, view: 'recipes', recipeId: id, revision: 1 }, inventory: createLocalApi(fetcher).forSession(session) } })
    await flushPromises()
    expect(wrapper.text()).toContain('Historical snapshot')
    expect(wrapper.text()).toContain('× 10')
    expect(wrapper.text()).not.toContain('Edit recipe')
    expect(fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET')).toBe(true)
    await wrapper.findAll('button').find(button => button.text() === 'Open current recipe')!.trigger('click')
    expect(wrapper.emitted('navigate')?.[0]).toEqual([{ kind: 'production', groupId, view: 'recipes', recipeId: id }])
    wrapper.unmount()
  })
  it('distinguishes a non-produced lot from an unavailable lot', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(response({ data: null, meta }))
    const wrapper = mount(LocalProductionWorkspace, { props: { route: { kind: 'production', groupId, view: 'events', lotId: id }, inventory: createLocalApi(fetcher).forSession(session) } })
    await flushPromises()
    expect(wrapper.text()).toContain('No recorded production event for this batch.')
    expect(new URL((fetcher.mock.calls[0]![0] as Request).url).pathname).toContain('/stock-lots/' + id + '/producer')
    wrapper.unmount()
  })
  it('saves a selected recipe and retries the same body and key after a lost response', async () => {
    const catalogue: LocalInventory['CatalogueItem'] = { id, groupId, version: 1, name: 'Jam ingredient', upc: '000123', category: 'Food' }
    const requests: { key: string | null; body: unknown }[] = []
    const fetcher = vi.fn<typeof fetch>(async input => {
      const request = input as Request
      if (request.method === 'POST') {
        const body = await request.json()
        requests.push({ key: request.headers.get('Idempotency-Key'), body })
        if (requests.length === 1) throw new TypeError('Lost response')
        return response({ data: { ...saved, ...body }, meta }, 201)
      }
      return response({ data: [catalogue], meta: { ...meta, page: 1, pageSize: 16, totalCount: 1 } })
    })
    const wrapper = mount(LocalProductionWorkspace, { props: { route: { kind: 'production', groupId, view: 'recipes', operation: 'new' }, inventory: createLocalApi(fetcher).forSession(session) } })
    await flushPromises()
    await wrapper.get('#recipe-name').setValue('Jam')
    const pickers = wrapper.findAll('.local-record-picker')
    expect(pickers).toHaveLength(2)
    for (const picker of pickers) {
      await picker.get('input').trigger('focus')
      await picker.get('[role="option"]').trigger('click')
    }
    await wrapper.get('#recipe-count-1').setValue('3')
    await wrapper.get('#recipe-count-2').setValue('10')
    await wrapper.get('form[aria-label="Recipe editor"]').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Retry the same request')
    expect(requests).toHaveLength(1)
    await wrapper.get('form[aria-label="Recipe editor"]').trigger('submit')
    await flushPromises()
    expect(requests).toHaveLength(2)
    expect(requests[0]).toEqual(requests[1])
    expect(requests[0]?.key).toBeTruthy()
    expect(requests[0]?.body).toEqual({ name: 'Jam', inputs: saved.inputs, outputs: saved.outputs })
    expect(wrapper.emitted('navigate')?.[0]).toEqual([{ kind: 'production', groupId, view: 'recipes', recipeId: id }])
    wrapper.unmount()
  })
  it('opens a new recipe without writing stock and rejects an incomplete plan', async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => response({ data: [], meta: { ...meta, page: 1, pageSize: 16, totalCount: 0 } }))
    const wrapper = mount(LocalProductionWorkspace, { props: { route: { kind: 'production', groupId, view: 'recipes', operation: 'new' }, inventory: createLocalApi(fetcher).forSession(session) } })
    await flushPromises()
    await wrapper.get('#recipe-name').setValue('Jam')
    await wrapper.get('form[aria-label="Recipe editor"]').trigger('submit')
    expect(wrapper.text()).toContain('distinct items per direction')
    expect(fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET')).toBe(true)
    wrapper.unmount()
  })
})
