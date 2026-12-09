import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalProductionCompletion from './LocalProductionCompletion.vue'
import { createLocalApi, type LocalSession, type LocalInventory } from '../localApi'

const groupId = '018f0000-0000-7000-8000-000000000001'
const itemId = '018f0000-0000-7000-8000-000000000002'
const roomId = '018f0000-0000-7000-8000-000000000003'
const sourceId = '018f0000-0000-7000-8000-000000000004'
const secondId = '018f0000-0000-7000-8000-000000000005'
const eventId = '018f0000-0000-7000-8000-000000000006'
const lotId = '018f0000-0000-7000-8000-000000000007'
const session: LocalSession = { groupId, accountId: itemId, username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const item = { id: itemId, groupId, name: 'Jar', version: 1, upc: '000123', category: 'Food' }
const room = { id: roomId, groupId, name: 'Pantry', version: 1 }
function source(id: string, quantity: number, assetId: string | null = null): LocalInventory['StockViewRow'] {
  return { match: { item, placement: { id, groupId, itemId, version: 4, quantity, locationId: roomId }, container: null, effectiveLocationId: roomId },
    details: { placementId: id, itemId, version: 4, quantity, assetId, lot: null, purpose: null } }
}
const meta = { requestId: 'fixture', page: 1, pageSize: 16, totalCount: 3 }
function response(data: unknown, status = 200) { return new Response(JSON.stringify({ data, meta }), { status, headers: { 'Content-Type': 'application/json' } }) }
function fixture(status?: number, withRecipe = false) {
  const writes: { key: string | null; body: LocalInventory['CompleteProduction'] }[] = []
  const fetcher = vi.fn<typeof fetch>(async input => {
    const req = input as Request
    const path = new URL(req.url).pathname
    if (req.method === 'POST') {
      const body = await req.json() as LocalInventory['CompleteProduction']
      writes.push({ key: req.headers.get('Idempotency-Key'), body })
      if (status) return response(null, status)
      if (writes.length === 1) throw new TypeError('Lost response')
      return response({ id: eventId, occurredAt: '2026-12-09T12:00:00Z', recipe: body.recipe,
        inputs: body.inputs.map(row => ({ ...row, itemId, lotId: null, beforeQuantity: 5, remainingQuantity: 5 - row.quantity })),
        outputs: body.outputs.map(row => ({ ...row, placementId: secondId, lotId })) }, 201)
    }
    if (path.endsWith('/revisions/2')) return response({ id: itemId, name: 'Jam', version: 2, inputs: [{ itemId, quantity: 3 }], outputs: [{ itemId, quantity: 10 }] })
    if (path.endsWith('/stock')) return response([source(sourceId, 5), source(secondId, 5), source(lotId, 1, itemId)])
    if (path.endsWith('/locations')) return response([room])
    return response([item])
  })
  const wrapper = mount(LocalProductionCompletion, { props: { route: { kind: 'production', groupId, view: 'events', operation: 'new', ...(withRecipe ? { recipeId: itemId, revision: 2 } : {}) }, inventory: createLocalApi(fetcher).forSession(session), locations: [room] } })
  return { wrapper, writes }
}
async function fill(wrapper: ReturnType<typeof fixture>['wrapper']) {
  await flushPromises()
  await wrapper.get('#source-1').trigger('focus')
  expect(wrapper.findAll('[role="option"]').filter(option => option.text().includes('available'))).toHaveLength(2)
  await wrapper.findAll('.local-record-picker')[0]!.findAll('[role="option"]')[0]!.trigger('click')
  await wrapper.get('#input-count-1').setValue('3')
  await wrapper.get('#output-item-2').trigger('focus')
  await wrapper.findAll('.local-record-picker')[1]!.get('[role="option"]').trigger('click')
  await wrapper.get('#output-count-2').setValue('10')
  await wrapper.get('#destination-2').trigger('focus')
  await wrapper.findAll('.local-record-picker')[2]!.get('[role="option"]').trigger('click')
  await wrapper.get('[aria-label="Intended use"]').findAll('button')[1]!.trigger('click')
  await wrapper.get('#produced-2').setValue('2026-12-09')
  await wrapper.get('#batch-2').setValue('Jam-1')
}
describe('production completion', () => {
  it('does not write on incomplete form, selection or review; retries exact body and key', async () => {
    const { wrapper, writes } = fixture()
    await flushPromises()
    await wrapper.get('form').trigger('submit')
    expect(writes).toHaveLength(0)
    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    expect(wrapper.text()).toContain('2 remaining')
    expect(writes).toHaveLength(0)
    const confirm = () => wrapper.get('[aria-label="Review actual production"]').get('button').trigger('click')
    await confirm(); await flushPromises()
    expect(wrapper.text()).toContain('Retry same completion')
    await confirm(); await flushPromises()
    expect(writes).toHaveLength(2)
    expect(writes[0]).toEqual(writes[1])
    expect(writes[0]?.key).toBeTruthy()
    expect(writes[0]?.body).toEqual({ recipe: null, inputs: [{ placementId: sourceId, version: 4, quantity: 3 }], outputs: [{ itemId, quantity: 10, containerId: null, locationId: roomId, purpose: 'sale', producedOn: '2026-12-09', expiresOn: null, batchCode: 'Jam-1' }] })
    expect(wrapper.emitted('navigate')?.[0]).toEqual([{ kind: 'production', groupId, view: 'events', eventId }])
    wrapper.unmount()
  })
  it('records multiple distinct source placements against an exact historical recipe revision', async () => {
    const { wrapper, writes } = fixture(undefined, true)
    await fill(wrapper)
    expect(wrapper.text()).toContain('exact revision 2')
    await wrapper.findAll('button').find(button => button.text() === '+ Add input')!.trigger('click')
    await flushPromises()
    await wrapper.get('#source-3').trigger('focus')
    const second = wrapper.findAll('.local-record-picker')[1]!
    expect(second.findAll('[role="option"]')).toHaveLength(1)
    await second.get('[role="option"]').trigger('click')
    await wrapper.get('#input-count-3').setValue('2')
    await wrapper.get('form').trigger('submit')
    expect(writes).toHaveLength(0)
    const confirm = () => wrapper.get('[aria-label="Review actual production"]').get('button').trigger('click')
    await confirm(); await flushPromises()
    await confirm(); await flushPromises()
    expect(writes[1]?.body.recipe).toEqual({ id: itemId, version: 2 })
    expect(writes[1]?.body.inputs).toEqual([{ placementId: sourceId, version: 4, quantity: 3 }, { placementId: secondId, version: 4, quantity: 2 }])
    expect(wrapper.emitted('navigate')?.[0]).toEqual([{ kind: 'production', groupId, view: 'events', eventId }])
    wrapper.unmount()
  })
  it('blocks stale stock rather than making a new request', async () => {
    const { wrapper, writes } = fixture(412)
    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await wrapper.get('[aria-label="Review actual production"]').get('button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Review history and current stock')
    expect(wrapper.text()).not.toContain('Retry same completion')
    expect(writes).toHaveLength(1)
    wrapper.unmount()
  })
})
