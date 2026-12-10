import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalProductionWorkspace from './LocalProductionWorkspace.vue'
import LocalProductionCompletion from './LocalProductionCompletion.vue'
import { createCandidateV2Api, type LocalInventory as V2 } from '../generated/candidate-local-api'
import type { LocalSession } from '../localApi'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { groupId: id(1), accountId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const groupId = session.groupId
const flour: V2['CatalogueItem'] = { id: id(3), groupId, version: 1, name: 'Flour', upc: '000123', category: 'Food', quantityUnit: 'g' }
const milk: V2['CatalogueItem'] = { ...flour, id: id(4), name: 'Oat milk', upc: null, quantityUnit: 'mL' }
const bread: V2['CatalogueItem'] = { ...flour, id: id(5), name: 'Bread', upc: null, quantityUnit: 'count' }
const room: V2['Location'] = { id: id(6), groupId, version: 1, name: 'Pantry', parentId: null }
const recipeId = id(7), eventId = id(8)
const mass = { amount: '750.000001', unit: 'g' } as const
const volume = { amount: '125.500000', unit: 'mL' } as const
const units = { amount: '2', unit: 'count' } as const
const recipe: V2['ProductionRecipe'] = { id: recipeId, version: 1, name: 'Bread', inputs: [
  { itemId: flour.id, quantity: mass }, { itemId: milk.id, quantity: volume }], outputs: [{ itemId: bread.id, quantity: units }] }
const meta = { requestId: 'fixture', page: 1, pageSize: 16, totalCount: 3 }
function response(data: unknown, status = 200) {
  return new Response(JSON.stringify({ data, meta }), { status, headers: { 'Content-Type': 'application/json' } })
}
function stock(item: V2['CatalogueItem'], placementId: string, quantity: V2['CanonicalQuantity']): V2['StockViewRow'] {
  return { match: { item, placement: { id: placementId, itemId: item.id, groupId, version: 4,
    quantity, containerId: null, locationId: room.id, locationNote: null, notes: null }, container: null, effectiveLocationId: room.id },
    details: { placementId, itemId: item.id, version: 4, quantity, assetId: null, lot: null, purpose: null } }
}
const flourStock = stock(flour, id(9), { amount: '1000.000001', unit: 'g' })
const milkStock = stock(milk, id(10), { amount: '500.000000', unit: 'mL' })

describe('mixed-unit candidate production', () => {
  it('creates a mixed recipe without stock mutation and retries the captured exact body', async () => {
    const writes: { key: string | null; body: unknown }[] = []
    const fetcher = vi.fn<typeof fetch>(async input => {
      const req = input as Request
      if (req.method === 'POST') {
        const body = await req.json()
        writes.push({ key: req.headers.get('Idempotency-Key'), body })
        if (writes.length === 1) throw new TypeError('Lost response')
        return response({ ...recipe, ...body }, 201)
      }
      return response([flour, milk, bread])
    })
    const wrapper = mount(LocalProductionWorkspace, { props: { route: { kind: 'production', groupId, view: 'recipes', operation: 'new' },
      inventory: createCandidateV2Api(fetcher).forSession(session) } })
    await flushPromises()
    await wrapper.get('#recipe-name').setValue('Bread')
    await wrapper.findAll('button').find(b => b.text() === '+ Add ingredient')!.trigger('click')
    await flushPromises()
    for (const [index, label] of ['Flour', 'Oat milk', 'Bread'].entries()) {
      const picker = wrapper.findAll('.local-record-picker')[index]!
      await picker.get('input').trigger('focus')
      await flushPromises()
      await picker.findAll('[role="option"]').find(o => o.text().includes(label))!.trigger('click')
    }
    await wrapper.get('#recipe-count-1').setValue('750.000001')
    await wrapper.get('#recipe-count-3').setValue('125.5')
    await wrapper.get('#recipe-count-2').setValue('2')
    expect(writes).toHaveLength(0)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(writes).toHaveLength(2)
    expect(writes[0]).toEqual(writes[1])
    expect(writes[0]!.key).toBeTruthy()
    expect(writes[0]!.body).toEqual({ name: recipe.name, inputs: recipe.inputs, outputs: recipe.outputs })
    expect(wrapper.emitted('navigate')?.[0]).toEqual([{ kind: 'production', groupId, view: 'recipes', recipeId }])
    wrapper.unmount()
  })

  it('reviews and completes mixed stock exactly, with a stable retry receipt', async () => {
    const writes: { key: string | null; body: V2['CompleteProduction'] }[] = []
    const fetcher = vi.fn<typeof fetch>(async input => {
      const req = input as Request
      const path = new URL(req.url).pathname
      if (req.method === 'POST') {
        const body = await req.json() as V2['CompleteProduction']
        writes.push({ key: req.headers.get('Idempotency-Key'), body })
        if (writes.length === 1) throw new TypeError('Lost response')
        return response({ id: eventId, occurredAt: '2026-12-10T12:00:00Z', recipe: body.recipe,
          inputs: body.inputs.map(row => row.placementId === flourStock.details.placementId
            ? { ...row, itemId: flour.id, lotId: null, beforeQuantity: flourStock.details.quantity, remainingQuantity: { amount: '250.000000', unit: 'g' } }
            : { ...row, itemId: milk.id, lotId: null, beforeQuantity: milkStock.details.quantity, remainingQuantity: { amount: '374.500000', unit: 'mL' } }),
          outputs: body.outputs.map(row => ({ ...row, placementId: id(11), lotId: id(12) })) }, 201)
      }
      if (path.endsWith('/revisions/1')) return response(recipe)
      if (path.endsWith('/stock')) return response([flourStock, milkStock])
      if (path.endsWith('/locations')) return response([room])
      return response([flour, milk, bread])
    })
    const wrapper = mount(LocalProductionCompletion, { props: { route: { kind: 'production', groupId, view: 'events', operation: 'new', recipeId, revision: 1 },
      inventory: createCandidateV2Api(fetcher).forSession(session), locations: [room] } })
    await flushPromises()
    await wrapper.findAll('button').find(b => b.text() === '+ Add input')!.trigger('click')
    await flushPromises()
    for (const [index, label] of ['Flour', 'Oat milk', 'Bread', 'Pantry'].entries()) {
      const picker = wrapper.findAll('.local-record-picker')[index]!
      await picker.get('input').trigger('focus')
      await flushPromises()
      await picker.findAll('[role="option"]').find(o => o.text().includes(label))!.trigger('click')
    }
    await wrapper.get('#input-count-1').setValue('750.000001')
    await wrapper.get('#input-count-3').setValue('125.5')
    await wrapper.get('#output-count-2').setValue('2')
    await wrapper.get('[aria-label="Intended use"]').findAll('button')[1]!.trigger('click')
    await wrapper.get('#produced-2').setValue('2026-12-10')
    await wrapper.get('#batch-2').setValue('Bread-1')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.text()).toContain('250 g remaining')
    expect(wrapper.text()).toContain('374.5 mL remaining')
    expect(writes).toHaveLength(0)
    const confirm = () => wrapper.get('[aria-label="Review actual production"]').get('button').trigger('click')
    await confirm(); await flushPromises()
    await confirm(); await flushPromises()
    expect(writes).toHaveLength(2)
    expect(writes[0]).toEqual(writes[1])
    expect(writes[0]!.body.inputs).toEqual([{ placementId: flourStock.details.placementId, version: 4, quantity: mass },
      { placementId: milkStock.details.placementId, version: 4, quantity: volume }])
    expect(writes[0]!.body.outputs[0]!.quantity).toEqual(units)
    expect(writes[0]!.body.recipe).toEqual({ id: recipeId, version: 1 })
    expect(wrapper.emitted('navigate')?.[0]).toEqual([{ kind: 'production', groupId, view: 'events', eventId }])
    wrapper.unmount()
  })
})
