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
const policy: LocalInventory['WarrantyPolicy'] = {
  id: id(9), groupId: session.groupId, version: 2, name: 'Sample card', mode: 'double',
  fixedDuration: null, fixedUnit: null, capDuration: 1, capUnit: 'years', capBasis: 'additional',
}
const { groupId: _group, ...policyTerms } = policy

function editor(initial: InitialPurchase = null, defaultCurrency: string | null = 'SEK', typeWarranty: number | null = null) {
  let row: LocalInventory['PurchaseWarrantyState'] = {
    placementId: id(3), assetId: initial ? id(4) : null, version: 7, purchase: initial, policy: null, estimatedExtendedExpiry: null,
  }
  const writes: Array<{ body: LocalInventory['SetAssetPurchase']; version: string | null }> = []
  const policyWrites: Array<{ body: LocalInventory['SetPurchaseWarranty']; version: string | null }> = []
  let failPolicy: number | null = null
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const url = new URL(req.url)
    const path = url.pathname
    if (path.endsWith('/stores')) return envelope(url.searchParams.get('q') ? [] : [
      { name: 'Fictional Market', useCount: 4 }, { name: 'Sample Goods', useCount: 2 },
    ])
    if (path.endsWith('/household-settings')) {
      if (defaultCurrency === null) return new Response(null, { status: 503 })
      return envelope({ defaultCurrency, version: 1 })
    }
    if (path.endsWith('/warranty-policies')) return new Response(JSON.stringify({ data: [policy], meta: { requestId: 'fixture', page: 1, pageSize: 24, totalCount: 1 } }), { headers: { 'Content-Type': 'application/json' } })
    if (path.endsWith('/warranty-policy')) {
      if (req.method === 'PATCH') {
        const body = await req.json() as LocalInventory['SetPurchaseWarranty']
        policyWrites.push({ body, version: req.headers.get('If-Match') })
        if (failPolicy !== null) {
          const status = failPolicy
          failPolicy = null
          return new Response(null, { status })
        }
        if (!row.purchase || req.headers.get('If-Match') !== '"' + row.version + '"') return new Response(null, { status: 412 })
        row = { ...row, version: row.version + 1, policy: body.policy ? { ...policyTerms, currentVersion: policy.version } : null }
      }
      return envelope(row)
    }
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
  return { wrapper, writes, fetcher, policyWrites, failPolicy: (status: number) => { failPolicy = status } }
}

describe('Purchase & warranty overlay (#250)', () => {
  it.each([true, false])('saves the chosen or newly typed Store through the existing purchase write (suggestion: %s)', async chooseExisting => {
    const { wrapper, writes, fetcher } = editor()
    try {
      await flushPromises()
      const store = wrapper.get<HTMLInputElement>('#purchase-store')
      store.element.focus()
      await flushPromises()
      expect(wrapper.findAll('[role="option"]').map(option => option.text())).toEqual(['Fictional Market', 'Sample Goods'])
      const read = fetcher.mock.calls.map(([req]) => new URL((req as Request).url)).find(url => url.pathname.endsWith('/stores'))!
      expect(read.pathname).toContain('/groups/' + session.groupId + '/stores')
      expect(Object.fromEntries(read.searchParams)).toEqual({ q: '', limit: '8' })
      if (chooseExisting) {
        await store.trigger('keydown', { key: 'ArrowDown' })
        await store.trigger('keydown', { key: 'Enter' })
        expect(store.element.value).toBe('Fictional Market')
      } else {
        await store.setValue('  New Market  ')
        await vi.waitFor(() => expect(wrapper.get('[role="option"]').text()).toBe('Use "New Market"'))
        // A person can leave the list without selecting and still save free text.
        await store.trigger('blur')
        expect(store.element.value).toBe('  New Market  ')
      }
      expect(writes).toHaveLength(0)
      await wrapper.get('form[aria-label="Purchase and warranty"]').trigger('submit')
      await flushPromises()
      expect(writes).toHaveLength(1)
      expect(writes[0]).toMatchObject({ version: '"7"', body: { store: chooseExisting ? 'Fictional Market' : 'New Market' } })
    } finally { wrapper.unmount() }
  })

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
      await wrapper.get('form[aria-label="Purchase and warranty"]').trigger('submit')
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
      await wrapper.get('form[aria-label="Purchase and warranty"]').trigger('submit')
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
      await wrapper.get('form[aria-label="Purchase and warranty"]').trigger('submit')
      expect(writes).toHaveLength(0)
      await amount.setValue('12.30')
      await wrapper.get('form[aria-label="Purchase and warranty"]').trigger('submit')
      await flushPromises()
      expect(writes[0]?.body.amount).toBe('12.30')
      await wrapper.get('#purchase-currency').setValue('JPY')
      expect(wrapper.get('.purchase-money-field span').text()).toContain('¥')
      expect(wrapper.get('#purchase-amount-error').text()).toContain('whole')
      await wrapper.get('form[aria-label="Purchase and warranty"]').trigger('submit')
      expect(writes).toHaveLength(1)
      await amount.setValue('1200')
      await wrapper.get('form[aria-label="Purchase and warranty"]').trigger('submit')
      await flushPromises()
      expect(writes[1]).toMatchObject({ body: { amount: '1200', currency: 'JPY' }, version: '"8"' })
      await amount.setValue('')
      await wrapper.get('form[aria-label="Purchase and warranty"]').trigger('submit')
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

  it('keeps both tab drafts and saves the complete form once, with the item type default', async () => {
    const { wrapper, writes } = editor(null, 'CAD', 12)
    try {
      await flushPromises()
      const [purchaseTab, warrantyTab] = wrapper.findAll('[role="tab"]')
      expect(purchaseTab!.attributes('aria-selected')).toBe('true')
      expect(warrantyTab!.attributes('tabindex')).toBe('-1')
      await wrapper.get('#purchase-store').setValue('Draft')
      await warrantyTab!.trigger('click')
      await flushPromises()
      expect(wrapper.findAll('dialog')).toHaveLength(1)
      expect(warrantyTab!.attributes('aria-selected')).toBe('true')
      expect(document.activeElement).toBe(warrantyTab!.element)
      expect(wrapper.get<HTMLInputElement>('#warranty-duration').element.value).toBe('12')
      expect(wrapper.get<HTMLSelectElement>('#warranty-unit').element.value).toBe('months')
      expect(wrapper.text()).toContain('From the item type')
      await wrapper.get('#warranty-duration').setValue('1')
      await wrapper.get('#warranty-unit').setValue('years')
      await warrantyTab!.trigger('keydown', { key: 'ArrowLeft' })
      await flushPromises()
      expect(document.activeElement).toBe(purchaseTab!.element)
      expect(wrapper.get<HTMLInputElement>('#purchase-store').element.value).toBe('Draft')
      await wrapper.get('#purchase-date').setValue('2026-12-28')
      expect(wrapper.findAll('form')).toHaveLength(1)
      expect(wrapper.findAll('button[type="submit"]')).toHaveLength(1)
      expect(writes).toHaveLength(0)
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(writes).toEqual([{ version: '"7"', body: {
        purchaseDate: '2026-12-28', amount: null, currency: null, store: 'Draft', warrantyDuration: 1, warrantyUnit: 'years',
      } }])
      await purchaseTab!.trigger('keydown', { key: 'ArrowRight' })
      expect(wrapper.text()).toContain('Covered until 28 Dec 2027 · manufacturer')
      await wrapper.get('button[aria-label="About the coverage estimate"]').trigger('click')
      expect(wrapper.text()).toContain('not verified coverage')
      await wrapper.get('form').trigger('submit')
      expect(writes).toHaveLength(1)
      await wrapper.get('[aria-label="Close dialog"]').trigger('click')
      expect(wrapper.emitted('saved')).toHaveLength(1)
      expect(wrapper.findAll('dialog')).toHaveLength(1)
    } finally { wrapper.unmount() }
  })

  it('validates both panels, announces their errors and focuses the first invalid hidden field', async () => {
    const { wrapper, writes } = editor()
    try {
      await flushPromises()
      const [purchaseTab, warrantyTab] = wrapper.findAll('[role="tab"]')
      await wrapper.get('#purchase-amount').setValue('12.345')
      await warrantyTab!.trigger('click')
      await wrapper.get('#warranty-duration').setValue('0')
      expect(purchaseTab!.attributes('aria-label')).toBe('Purchase, has errors')
      expect(warrantyTab!.attributes('aria-label')).toBe('Warranty, has errors')
      expect(wrapper.findAll('.purchase-tab-error')).toHaveLength(2)
      expect(wrapper.findAll('dialog')).toHaveLength(1)
      expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(purchaseTab!.attributes('aria-selected')).toBe('true')
      expect(document.activeElement).toBe(wrapper.get('#purchase-amount').element)
      await wrapper.get('#purchase-amount').setValue('12.34')
      expect(purchaseTab!.attributes('aria-label')).toBeUndefined()
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(warrantyTab!.attributes('aria-selected')).toBe('true')
      expect(document.activeElement).toBe(wrapper.get('#warranty-duration').element)
      expect(wrapper.get('#warranty-duration').attributes('aria-invalid')).toBe('true')
      expect(wrapper.get('#warranty-duration').attributes('aria-describedby')).toBe('warranty-duration-error')
      expect(writes).toHaveLength(0)
      await wrapper.get('#warranty-duration').setValue('2')
      expect(wrapper.findAll('.purchase-tab-error')).toHaveLength(0)
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(writes[0]?.body).toMatchObject({ amount: '12.34', warrantyDuration: 2 })
    } finally { wrapper.unmount() }
  })

  it.each(['close', 'escape', 'backdrop'] as const)('prompts only on %s with changes on either tab', async method => {
    const { wrapper, writes } = editor()
    try {
      await flushPromises()
      const [purchaseTab, warrantyTab] = wrapper.findAll('[role="tab"]')
      await wrapper.get('#purchase-store').setValue('Draft')
      await warrantyTab!.trigger('click')
      await wrapper.get('#warranty-duration').setValue('2')
      await purchaseTab!.trigger('click')
      expect(wrapper.findAll('dialog')).toHaveLength(1)
      const close = async () => {
        if (method === 'close') await wrapper.get('[aria-label="Close dialog"]').trigger('click')
        else if (method === 'escape') await wrapper.get('dialog').trigger('cancel')
        else {
          const dialog = wrapper.get('dialog')
          await dialog.trigger('pointerdown', { clientX: -1, clientY: -1 })
          await dialog.trigger('click', { clientX: -1, clientY: -1 })
        }
      }
      await close()
      await wrapper.findAll('button').find(button => button.text() === 'Keep editing')!.trigger('click')
      expect(wrapper.get<HTMLInputElement>('#purchase-store').element.value).toBe('Draft')
      expect(wrapper.get<HTMLInputElement>('#warranty-duration').element.value).toBe('2')
      await close()
      await wrapper.findAll('button').find(button => button.text() === 'Discard')!.trigger('click')
      expect(wrapper.emitted('cancel')).toHaveLength(1)
      expect(writes).toHaveLength(0)
    } finally { wrapper.unmount() }
  })

  it.each([400, 412])('saves facts then policy at the readback version and handles a policy %s without repeating facts', async status => {
    const f = editor()
    const { wrapper, writes, policyWrites } = f
    try {
      await flushPromises()
      await wrapper.get('#purchase-store').setValue('Sample store')
      const [purchaseTab, warrantyTab] = wrapper.findAll('[role="tab"]')
      await warrantyTab!.trigger('click')
      await flushPromises()
      await wrapper.get('#warranty-duration').setValue('2')
      await wrapper.get('#purchase-policy').trigger('focus')
      await wrapper.get('[role="option"]').trigger('click')
      await purchaseTab!.trigger('click')
      expect(wrapper.text()).toContain('Selected: Sample card')
      expect(wrapper.findAll('dialog')).toHaveLength(1)
      f.failPolicy(status)
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(writes).toHaveLength(1)
      expect(policyWrites).toEqual([{ body: { policy: { policyId: policy.id, policyVersion: 2 } }, version: '"8"' }])
      const calls = f.fetcher.mock.calls.map(([request]) => request as Request)
      const facts = calls.findIndex(request => request.method === 'PATCH' && request.url.endsWith('/purchase'))
      expect(calls.slice(facts, facts + 3).map(req => [req.method, new URL(req.url).pathname.split('/').pop()]))
        .toEqual([['PATCH', 'purchase'], ['GET', 'warranty-policy'], ['PATCH', 'warranty-policy']])
      expect(wrapper.text()).toContain('Purchase and manufacturer warranty saved.')
      expect(wrapper.text()).toContain('Selected: Sample card')
      if (status === 400) {
        await wrapper.get('form').trigger('submit')
        await flushPromises()
        expect(policyWrites).toHaveLength(2)
        expect(policyWrites[1]).toEqual(policyWrites[0])
        expect(wrapper.text()).toContain('Saved version 2')
      } else {
        expect(wrapper.text()).toContain('Review current stock')
        expect(wrapper.find('button[type="submit"]').exists()).toBe(false)
        await wrapper.get('form').trigger('submit')
        expect(policyWrites).toHaveLength(1)
      }
      expect(writes).toHaveLength(1)
    } finally { wrapper.unmount() }
  })

  it('saves a prefilled warranty even when Save is pressed from Purchase', async () => {
    const { wrapper, writes } = editor(null, 'CAD', 12)
    try {
      await flushPromises()
      await wrapper.get('#purchase-store').setValue('Sample store')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(writes[0]?.body).toMatchObject({ store: 'Sample store', warrantyDuration: 12, warrantyUnit: 'months' })
    } finally { wrapper.unmount() }
  })

  it('does not overwrite a saved warranty with the Type default and clears paired terms on empty length', async () => {
    const { wrapper, writes } = editor(purchase, 'CAD', 24)
    try {
      await flushPromises()
      await wrapper.findAll('[role="tab"]')[1]!.trigger('click')
      expect(wrapper.get<HTMLInputElement>('#warranty-duration').element.value).toBe('1')
      expect(wrapper.text()).not.toContain('From the item type')
      await wrapper.get('#warranty-duration').setValue('')
      expect(wrapper.text()).toContain('Add a purchase date and warranty length to see when coverage ends.')
      await wrapper.get('form[aria-label="Purchase and warranty"]').trigger('submit')
      await flushPromises()
      expect(writes[0]?.body).toMatchObject({ amount: purchase.amount, currency: 'USD', warrantyDuration: null, warrantyUnit: null })
      expect(wrapper.get<HTMLInputElement>('#warranty-duration').element.value).toBe('')
    } finally { wrapper.unmount() }
  })
})
