import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import HouseholdCurrencySettings from './HouseholdCurrencySettings.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'

const session: LocalSession = {
  accountId: '018f0000-0000-7000-8000-000000000001', groupId: '018f0000-0000-7000-8000-000000000002',
  username: 'sample', idleExpiresAt: 100, absoluteExpiresAt: 200,
}
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
function fixture(initial = 'SEK') {
  let row: LocalInventory['HouseholdSettings'] = { defaultCurrency: initial, version: 3 }
  let failure = 0
  const writes: Array<{ body: unknown; version: string | null; key: string | null }> = []
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async input => {
    const request = input as Request
    expect(new URL(request.url).pathname).toBe('/api/boxtrack/v1/groups/' + session.groupId + '/household-settings')
    if (request.method === 'PATCH') {
      const body = await request.json() as LocalInventory['SetHouseholdSettings']
      writes.push({ body, version: request.headers.get('If-Match'), key: request.headers.get('Idempotency-Key') })
      if (failure) {
        const status = failure
        failure = 0
        if (status === 412) row = { defaultCurrency: 'EUR', version: 4 }
        return json({ code: 'ERROR' }, status)
      }
      row = { defaultCurrency: body.defaultCurrency ?? row.defaultCurrency, version: row.version + 1 }
    }
    return json({ data: row, meta: { requestId: 'fixture' } })
  })
  const wrapper = mount(HouseholdCurrencySettings, { props: { inventory: createLocalApi(fetcher).forSession(session) }, attachTo: document.body })
  return { wrapper, writes, fail: (status: number) => { failure = status } }
}
describe('household default currency settings', () => {
  it('reads uncommon codes, searches the shared picker, and saves with the current version and action key', async () => {
    const { wrapper, writes } = fixture()
    try {
      await flushPromises()
      const select = wrapper.get<HTMLSelectElement>('#household-currency')
      expect(select.element.value).toBe('SEK')
      expect(wrapper.text()).toContain('Prefills new prices. Saved prices keep their own currency.')
      await select.setValue('more')
      const search = wrapper.get('#household-currency-search')
      await search.setValue('Japanese yen')
      await search.trigger('keydown', { key: 'ArrowDown' })
      await search.trigger('keydown', { key: 'Enter' })
      await flushPromises()
      expect(select.element.value).toBe('JPY')
      expect(writes).toHaveLength(0)
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(writes[0]).toMatchObject({ body: { defaultCurrency: 'JPY' }, version: '"3"', key: expect.any(String) })
      expect(wrapper.text()).toContain('Saved.')
      await select.setValue('USD')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(writes[1]).toMatchObject({ body: { defaultCurrency: 'USD' }, version: '"4"' })
      expect(writes[1]?.key).not.toBe(writes[0]?.key)
    } finally { wrapper.unmount() }
  })
  it('reloads a stale version without automatically rewriting the new value', async () => {
    const { wrapper, writes, fail } = fixture()
    try {
      await flushPromises()
      fail(412)
      await wrapper.get('#household-currency').setValue('USD')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(wrapper.text()).toContain('Changed elsewhere. Reloaded.')
      expect(wrapper.get<HTMLSelectElement>('#household-currency').element.value).toBe('EUR')
      expect(writes).toHaveLength(1)
      await wrapper.get('#household-currency').setValue('CAD')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(writes[1]?.version).toBe('"4"')
    } finally { wrapper.unmount() }
  })
  it('uses a read-only value after an owner-only 403 without claiming a save', async () => {
    const { wrapper, writes, fail } = fixture()
    try {
      await flushPromises()
      fail(403)
      await wrapper.get('#household-currency').setValue('USD')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(wrapper.text()).toContain('Only the owner can change this')
      expect(wrapper.text()).toContain('SEK')
      expect(wrapper.find('form').exists()).toBe(false)
      expect(wrapper.text()).not.toContain('Saved.')
      expect(writes).toHaveLength(1)
    } finally { wrapper.unmount() }
  })
  it('keeps the exact receipt key, version and payload after an uncertain save', async () => {
    const { wrapper, writes, fail } = fixture()
    try {
      await flushPromises()
      fail(503)
      await wrapper.get('#household-currency').setValue('USD')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(wrapper.get('.currency-choice').attributes('disabled')).toBeDefined()
      expect(wrapper.text()).toContain('Save could not be confirmed.')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(writes).toHaveLength(2)
      expect(writes[0]).toEqual(writes[1])
    } finally { wrapper.unmount() }
  })
})
