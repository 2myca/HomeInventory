import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalAssetPurchase from './LocalAssetPurchase.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const purchase: LocalInventory['AssetPurchase'] = {
  id: id(5), purchaseDate: '2026-12-28', amount: '129.9900', currency: 'USD', store: 'Sample store',
  warrantyDuration: 1, warrantyUnit: 'years', estimatedManufacturerExpiry: '2027-12-28',
}
const envelope = (data: unknown) => new Response(JSON.stringify({ data, meta: { requestId: 'fixture' } }), { headers: { 'Content-Type': 'application/json' } })
type InitialPurchase = LocalInventory['AssetPurchase'] | null

function editor(initial: InitialPurchase = null, defaultCurrency: string | null = 'SEK', typeWarranty: number | null = null) {
  let row: LocalInventory['PurchaseWarrantyState'] = {
    placementId: id(3), assetId: initial ? id(4) : null, version: 7, purchase: initial, policy: null, estimatedExtendedExpiry: null,
  }
  const writes: Array<{ body: LocalInventory['SetAssetPurchase']; version: string | null }> = []
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const path = new URL(req.url).pathname
    if (path.endsWith('/household-settings')) {
      if (defaultCurrency === null) return new Response(null, { status: 503 })
      return envelope({ defaultCurrency, version: 1 })
    }
    if (path.endsWith('/warranty-policies')) return new Response(JSON.stringify({ data: [], meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: 0 } }), { headers: { 'Content-Type': 'application/json' } })
    if (path.endsWith('/warranty-policy')) return envelope(row)
    if (path.endsWith('/purchase') && req.method === 'PATCH') {
      const body: LocalInventory['SetAssetPurchase'] = await req.json()
      writes.push({ body, version: req.headers.get('If-Match') })
      row = { ...row, version: row.version + 1, assetId: id(4), purchase: {
        id: id(5), ...body, estimatedManufacturerExpiry: body.purchaseDate === '2026-12-28' && body.warrantyDuration === 1 && body.warrantyUnit === 'years' ? '2027-12-28' : null,
      } }
      return envelope({ placementId: row.placementId, version: row.version, assetId: row.assetId, purchase: row.purchase })
    }
    throw new Error('Unexpected request ' + path)
  })
  const wrapper = mount(LocalAssetPurchase, {
    attachTo: document.body,
    props: { placementId: id(3), itemId: id(6), itemName: 'Synthetic drill', inventory: createLocalApi(fetcher).forSession(session),
      defaultWarrantyDuration: typeWarranty, defaultWarrantyUnit: typeWarranty === null ? null : 'months' },
  })
  return { wrapper, writes, fetcher }
}

describe('Purchase & warranty overlay (#250)', () => {
  it.each(['CAD', 'SEK', null])('defaults new price to household currency %s, with silent CAD fallback', async code => {
    const { wrapper, writes } = editor(null, code)
    try {
      await flushPromises()
      const currency = wrapper.get<HTMLSelectElement>('#purchase-currency')
      expect(currency.element.value).toBe(code ?? 'CAD')
      const codes = currency.findAll('option').map(option => option.element.value)
      expect(codes.slice(0, code === 'SEK' ? 10 : 9)).toEqual([
        ...(code === 'SEK' ? ['SEK'] : []), 'CAD', 'USD', 'EUR', 'GBP', 'AUD', 'NZD', 'JPY', 'CHF', 'MXN',
      ])
      expect(wrapper.find('[role="alert"]').exists()).toBe(false)
      await wrapper.get('#purchase-store').setValue('Sample store')
      await wrapper.get('form[aria-label="Purchase"]').trigger('submit')
      await flushPromises()
      expect(writes[0]).toEqual({ version: '"7"', body: {
        purchaseDate: null, amount: null, currency: null, store: 'Sample store', warrantyDuration: null, warrantyUnit: null,
      } })
    } finally { wrapper.unmount() }
  })

  it('keeps the saved currency and exact amount, not the household default', async () => {
    const { wrapper, writes } = editor(purchase, 'JPY')
    try {
      await flushPromises()
      expect(wrapper.get<HTMLSelectElement>('#purchase-currency').element.value).toBe('USD')
      expect(wrapper.get<HTMLInputElement>('#purchase-amount').element.value).toBe('129.99')
      await wrapper.get('#purchase-store').setValue('Other store')
      await wrapper.get('form[aria-label="Purchase"]').trigger('submit')
      await flushPromises()
      expect(writes[0]?.body).toEqual({ purchaseDate: purchase.purchaseDate, amount: purchase.amount, currency: 'USD', store: 'Other store',
        warrantyDuration: 1, warrantyUnit: 'years' })
    } finally { wrapper.unmount() }
  })

  it('validates minor units, never rounds, and carries exact strings through the existing transport', async () => {
    const { wrapper, writes } = editor(null, 'CAD')
    try {
      await flushPromises()
      const amount = wrapper.get('#purchase-amount')
      expect(amount.attributes('inputmode')).toBe('decimal')
      expect(wrapper.get('.purchase-money-field span').text()).toBe('$')
      await amount.setValue('12.345')
      expect(amount.attributes('aria-invalid')).toBe('true')
      await wrapper.get('form[aria-label="Purchase"]').trigger('submit')
      expect(writes).toHaveLength(0)
      await amount.setValue('12.30')
      await wrapper.get('form[aria-label="Purchase"]').trigger('submit')
      await flushPromises()
      expect(writes[0]?.body.amount).toBe('12.30')
      await wrapper.get('#purchase-currency').setValue('JPY')
      expect(wrapper.get('.purchase-money-field span').text()).toContain('¥')
      expect(wrapper.get('#purchase-amount-error').text()).toContain('whole')
      await wrapper.get('form[aria-label="Purchase"]').trigger('submit')
      expect(writes).toHaveLength(1)
      await amount.setValue('1200')
      await wrapper.get('form[aria-label="Purchase"]').trigger('submit')
      await flushPromises()
      expect(writes[1]).toMatchObject({ body: { amount: '1200', currency: 'JPY' }, version: '"8"' })
      await amount.setValue('')
      await wrapper.get('form[aria-label="Purchase"]').trigger('submit')
      await flushPromises()
      expect(writes[2]?.body).toMatchObject({ amount: null, currency: null })
    } finally { wrapper.unmount() }
  })

  it('searches uncommon currencies by name and restores keyboard focus to the selector', async () => {
    const { wrapper, writes } = editor(null, 'CAD')
    try {
      await flushPromises()
      await wrapper.get('#purchase-currency').setValue('more')
      await flushPromises()
      const picker = wrapper.get('#purchase-currency-search')
      expect(document.activeElement).toBe(picker.element)
      await picker.setValue('Swedish krona')
      const options = wrapper.findAll('[role="option"]')
      expect(options).toHaveLength(1)
      expect(options[0]!.text()).toMatch(/SEK.*Swedish Krona/i)
      await picker.trigger('keydown', { key: 'ArrowDown' })
      await picker.trigger('keydown', { key: 'Enter' })
      await flushPromises()
      const select = wrapper.get<HTMLSelectElement>('#purchase-currency')
      expect(select.element.value).toBe('SEK')
      expect(document.activeElement).toBe(select.element)
      expect(wrapper.find('#purchase-currency-search').exists()).toBe(false)
      expect(writes).toHaveLength(0)
    } finally { wrapper.unmount() }
  })

  it('keeps or discards a dirty tab, uses roving tab focus, and saves tabs independently', async () => {
    const { wrapper, writes } = editor(null, 'CAD', 12)
    try {
      await flushPromises()
      const [purchaseTab, warrantyTab] = wrapper.findAll('[role="tab"]')
      expect(purchaseTab!.attributes('aria-selected')).toBe('true')
      expect(warrantyTab!.attributes('tabindex')).toBe('-1')
      await wrapper.get('#purchase-store').setValue('Draft')
      await warrantyTab!.trigger('click')
      await flushPromises()
      expect(wrapper.get('[role="tab"][aria-selected="true"]').text()).toBe('Purchase')
      const keep = wrapper.findAll('button').find(button => button.text() === 'Keep editing')!
      await keep.trigger('click')
      expect(wrapper.get<HTMLInputElement>('#purchase-store').element.value).toBe('Draft')
      await warrantyTab!.trigger('click')
      await wrapper.findAll('button').find(button => button.text() === 'Discard')!.trigger('click')
      await flushPromises()
      expect(wrapper.get<HTMLInputElement>('#purchase-store').element.value).toBe('')
      expect(warrantyTab!.attributes('aria-selected')).toBe('true')
      expect(document.activeElement).toBe(warrantyTab!.element)
      expect(wrapper.get<HTMLInputElement>('#warranty-duration').element.value).toBe('12')
      expect(wrapper.get<HTMLSelectElement>('#warranty-unit').element.value).toBe('months')
      expect(wrapper.get('[role="tabpanel"][aria-labelledby="' + warrantyTab!.attributes('id') + '"]').text()).toContain('From the Type')
      await warrantyTab!.trigger('keydown', { key: 'ArrowLeft' })
      await flushPromises()
      expect(document.activeElement).toBe(purchaseTab!.element)
      await wrapper.get('#purchase-date').setValue('2026-12-28')
      await wrapper.get('#purchase-store').setValue('Sample store')
      await wrapper.get('form[aria-label="Purchase"]').trigger('submit')
      await flushPromises()
      expect(writes[0]?.body).toMatchObject({ warrantyDuration: null, warrantyUnit: null })
      await purchaseTab!.trigger('keydown', { key: 'ArrowRight' })
      await wrapper.get('#warranty-duration').setValue('1')
      await wrapper.get('#warranty-unit').setValue('years')
      expect(wrapper.text()).not.toContain('From the Type')
      await wrapper.get('form[aria-label="Warranty"]').trigger('submit')
      await flushPromises()
      expect(writes[1]).toEqual({ version: '"8"', body: {
        purchaseDate: '2026-12-28', amount: null, currency: null, store: 'Sample store', warrantyDuration: 1, warrantyUnit: 'years',
      } })
      expect(wrapper.text()).toContain('Covered until 28 Dec 2027 · manufacturer')
      await wrapper.get('button[aria-label="About the coverage estimate"]').trigger('click')
      expect(wrapper.text()).toContain('not verified coverage')
    } finally { wrapper.unmount() }
  })

  it('does not overwrite a saved warranty with the Type default and clears paired terms on empty length', async () => {
    const { wrapper, writes } = editor(purchase, 'CAD', 24)
    try {
      await flushPromises()
      await wrapper.findAll('[role="tab"]')[1]!.trigger('click')
      expect(wrapper.get<HTMLInputElement>('#warranty-duration').element.value).toBe('1')
      expect(wrapper.text()).not.toContain('From the Type')
      await wrapper.get('#warranty-duration').setValue('')
      expect(wrapper.text()).toContain('Add a purchase date and warranty length to see when coverage ends.')
      await wrapper.get('form[aria-label="Warranty"]').trigger('submit')
      await flushPromises()
      expect(writes[0]?.body).toMatchObject({ amount: purchase.amount, currency: 'USD', warrantyDuration: null, warrantyUnit: null })
      expect(wrapper.get<HTMLInputElement>('#warranty-duration').element.value).toBe('')
    } finally { wrapper.unmount() }
  })
})
