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
