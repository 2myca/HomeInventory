import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalConsumeStock from './LocalConsumeStock.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const initial: LocalInventory['StockDetailsState'] = { placementId: id(3), itemId: id(4), version: 1, quantity: 3, assetId: null, lot: null, purpose: 'household' }
const json = (data: unknown, status = 200) => new Response(JSON.stringify(status === 200 ? { data, meta: { requestId: 'fixture' } } : data), { status, headers: { 'Content-Type': 'application/json' } })
const result = { placementId: initial.placementId, itemId: initial.itemId, version: 2, quantity: 1 }
function form(fetcher: typeof fetch) {
  return mount(LocalConsumeStock, { props: { placementId: initial.placementId, itemId: initial.itemId, itemName: 'Jam', inventory: createLocalApi(fetcher).forSession(session) } })
}
describe('explicit stock consumption', () => {
  it('does not write on open or quantity change, retries the same action after uncertainty', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(initial)).mockRejectedValueOnce(new Error('network')).mockResolvedValueOnce(json(result))
    const wrapper = form(fetcher)
    await flushPromises()
    await wrapper.get('#consume-quantity').setValue('2')
    expect(wrapper.text()).toContain('Remaining after consumption: 1')
    expect(fetcher).toHaveBeenCalledTimes(1)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const first = fetcher.mock.calls[1]![0] as Request
    expect(first.headers.get('If-Match')).toBe('"1"')
    expect(first.headers.get('Idempotency-Key')).toBeTruthy()
    expect(await first.json()).toEqual({ quantity: 2 })
    expect(wrapper.get('#consume-quantity').attributes('disabled')).toBeDefined()
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const retry = fetcher.mock.calls[2]![0] as Request
    expect(retry.headers.get('Idempotency-Key')).toBe(first.headers.get('Idempotency-Key'))
    expect(await retry.json()).toEqual({ quantity: 2 })
    expect(wrapper.emitted('saved')).toHaveLength(1)
    wrapper.unmount()
  })
  it('requires review after stale stock and never offers identified assets', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(initial)).mockResolvedValueOnce(json({ code: 'VERSION_MISMATCH' }, 412))
    const wrapper = form(fetcher)
    await flushPromises()
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    await wrapper.get('form').trigger('submit')
    expect(fetcher).toHaveBeenCalledTimes(2)
    expect(wrapper.get('[role="alert"]').text()).toContain('Review current stock')
    wrapper.unmount()
    const asset = form(vi.fn<typeof fetch>().mockResolvedValueOnce(json({ ...initial, quantity: 1, assetId: id(5) })))
    await flushPromises()
    expect(asset.find('form').exists()).toBe(false)
    asset.unmount()
  })
})
