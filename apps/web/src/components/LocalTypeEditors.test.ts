import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'
import LocalTypeDetails from './LocalTypeDetails.vue'
import LocalTypeBarcodes from './LocalTypeBarcodes.vue'
import LocalCategoryPicker from './LocalCategoryPicker.vue'
import LocalReferenceManager from './LocalReferenceManager.vue'
import { hasTypeBarcode } from '../productBarcode'

type Detail = LocalInventory['TypeDetailRecord']
type Kind = LocalInventory['DetailKind']
const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const itemId = id(3)
const record = (n: number, extra: Partial<Detail> = {}): Detail => ({
  id: id(n), version: 1, key: 'detail_' + n, label: 'Detail ' + n, kind: 'short_text',
  position: n, archived: false, splitsDisplay: false, options: null, unit: null, ...extra,
})
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { 'Content-Type': 'application/json' },
})
const envelope = (data: unknown) => json({ data, meta: { requestId: 'fixture' } })
const page = (data: unknown[], number = 1, size = 200, total = data.length) =>
  json({ data, meta: { requestId: 'fixture', page: number, pageSize: size, totalCount: total } })
const problem = (status: number, reason?: string) => json({
  type: 'about:blank', title: 'Conflict', status, detail: 'Synthetic', code: 'conflict',
  errors: [], requestId: 'fixture', ...(reason ? { reason } : {}),
}, status)
type Write = { path: string; method: string; body: Record<string, unknown>; key: string | null; version: string | null }

function fixture(initial: Detail[] = [], initialBarcodes: string[] = ['00123', '00456'], legacy = '') {
  let rows = initial.map(row => ({ ...row }))
  let codes = [...initialBarcodes]
  let item: LocalInventory['CatalogueItem'] = {
    id: itemId, groupId: session.groupId, version: 1, name: 'Cable', category: 'Electronics',
    upc: legacy || codes[0] || null,
  }
  const writes: Write[] = []
  let refusal: ((write: Write) => Response | undefined) | undefined
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async request => {
    const req = request as Request
    const url = new URL(req.url)
    const path = url.pathname
    if (req.method === 'GET') {
      if (path.endsWith('/details')) return page(rows)
      if (path.endsWith('/barcodes')) return envelope({ itemId, version: item.version, barcodes: codes })
      if (path.endsWith('/catalogue-items/' + itemId)) return envelope({ item, recordedQuantity: 0, placementCount: 0, description: null, notes: null })
      if (path.endsWith('/catalogue-items')) return page([item])
      throw new Error('Unexpected read ' + path)
    }
    const body = await req.json()
    const write = { path, method: req.method, body: structuredClone(body), key: req.headers.get('Idempotency-Key'), version: req.headers.get('If-Match') }
    writes.push(write)
    const refused = refusal?.(write)
    if (refused) return refused
    if (path.endsWith('/details') && req.method === 'POST') {
      const row = record(100 + rows.length, { position: rows.length, ...body })
      rows = [...rows, row]
      return envelope(row)
    }
    if (path.includes('/details/')) {
      const row = rows.find(row => path.endsWith('/' + row.id))!
      if (write.version !== '"' + row.version + '"') return problem(412)
      const updated = { ...row, ...body, version: row.version + 1 }
      rows = rows.map(value => value.id === row.id ? updated : value)
      return envelope(updated)
    }
    if (write.version !== '"' + item.version + '"') return problem(412)
    if (path.endsWith('/barcodes')) {
      if (body.action === 'add') codes = [...codes, body.code]
      if (body.action === 'remove') codes = codes.filter(code => code !== body.code)
      if (body.action === 'reorder') codes = body.barcodes
      item = { ...item, version: item.version + 1, upc: legacy || codes[0] || null }
      return envelope({ itemId, version: item.version, barcodeCount: codes.length })
    }
    if (path.endsWith('/catalogue-items/' + itemId)) {
      if (body.upc === null) { legacy = ''; body.upc = codes[0] ?? null }
      item = { ...item, ...body, version: item.version + 1 }
      return envelope(item)
    }
    throw new Error('Unexpected write ' + path)
  })
  return { inventory: createLocalApi(fetcher).forSession(session), writes, fetcher,
    get item() { return item }, get rows() { return rows }, get codes() { return codes },
    refuse(fn: typeof refusal) { refusal = fn }, replace(rowsNext: Detail[]) { rows = rowsNext } }
}

describe('Type details', () => {
  const kinds: { kind: Kind; label: string }[] = [
    { kind: 'short_text', label: 'Short text' }, { kind: 'long_text', label: 'Long text' },
    { kind: 'number', label: 'Number' }, { kind: 'choice_single', label: 'Choice (one)' },
    { kind: 'choice_multi', label: 'Choice (several)' }, { kind: 'date', label: 'Date' },
    { kind: 'yes_no', label: 'Yes/No' },
  ]
  for (const { kind, label } of kinds) {
    it('creates ' + label + ' with only its applicable settings', async () => {
      const f = fixture()
      const wrapper = mount(LocalTypeDetails, { props: { itemId, inventory: f.inventory }, attachTo: document.body })
      await flushPromises()
      expect(wrapper.text()).toContain('No details yet')
      expect(wrapper.text()).toContain('Purchased')
      expect(wrapper.text()).toContain('Store')
      const add = wrapper.findAll('button').find(b => b.text() === 'Add')!
      ;(add.element as HTMLButtonElement).focus()
      await add.trigger('click')
      const sheet = wrapper.get('dialog[open]')
      await sheet.get('#type-detail-name').setValue('Cable length')
      await sheet.findAll('button').find(b => b.text() === label)!.trigger('click')
      if (kind === 'number') await sheet.get('#type-detail-unit').setValue('cm')
      if (kind.startsWith('choice')) {
        await sheet.findAll('button').find(b => b.text() === 'Add option')!.trigger('click')
        await sheet.get('#detail-option-0').setValue('Blue')
      }
      if (kind === 'long_text') expect(sheet.find('[role="switch"]').exists()).toBe(false)
      else await sheet.get('[role="switch"]').setValue(true)
      await sheet.get('form').trigger('submit')
      await flushPromises()
      const write = f.writes[0]!
      expect(write.body).toMatchObject({ key: 'cable_length', kind, label: 'Cable length', splitsDisplay: kind !== 'long_text' })
      expect(write.version).toBeNull()
      expect(write.key).toBeTruthy()
      if (kind === 'number') expect(write.body.unit).toBe('cm')
      else expect(write.body).not.toHaveProperty('unit')
      if (kind.startsWith('choice')) expect(write.body.options).toEqual([{ key: expect.stringMatching(/^[a-z0-9_]+$/), label: 'Blue' }])
      else expect(write.body).not.toHaveProperty('options')
      expect(wrapper.find('dialog').exists()).toBe(false)
      expect(document.activeElement).toBe(add.element)
      wrapper.unmount()
    })
  }
  it('keeps keys on rename/reorder, refuses removal in use, and fixes kind after creation', async () => {
    const f = fixture([record(4, { label: 'Colour', kind: 'choice_single', options: [{ key: 'red', label: 'Red' }, { key: 'blue', label: 'Blue' }] })])
    const wrapper = mount(LocalTypeDetails, { props: { itemId, inventory: f.inventory } })
    await flushPromises()
    await wrapper.get('[aria-label="Edit Colour"]').trigger('click')
    expect(wrapper.text()).toContain('To change the kind, archive this and add a new one')
    expect(wrapper.find('[aria-label="Kind"]').exists()).toBe(false)
    await wrapper.get('#detail-option-0').setValue('Crimson')
    await wrapper.get('[aria-label="Move option 1 down"]').trigger('click')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(f.writes[0]!.body).toMatchObject({ options: [{ key: 'blue', label: 'Blue' }, { key: 'red', label: 'Crimson' }] })
    expect(f.writes[0]!.body).not.toHaveProperty('kind')
    expect(f.writes[0]!.version).toBe('"1"')
    await wrapper.get('[aria-label="Edit Colour"]').trigger('click')
    await wrapper.get('[aria-label="Remove option 1"]').trigger('click')
    f.refuse(() => problem(409, 'option_in_use'))
    expect(wrapper.text()).toContain('Cannot undo')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toBe('Option in use')
    expect(f.rows[0]!.options).toHaveLength(2)
    wrapper.unmount()
  })
  it('orders details, archives/restores, resolves ties and enforces 20 active', async () => {
    const f = fixture([record(5, { position: 0 }), record(4, { position: 0 }), record(6, { archived: true })])
    const wrapper = mount(LocalTypeDetails, { props: { itemId, inventory: f.inventory } })
    await flushPromises()
    const labels = () => wrapper.findAll('.type-editor-rows:first-of-type > li strong').slice(0, 2).map(node => node.text())
    expect(labels()).toEqual(['Detail 4', 'Detail 5'])
    expect(wrapper.get('details').attributes('open')).toBeUndefined()
    await wrapper.get('[aria-label="Move Detail 4 down"]').trigger('click')
    await flushPromises()
    expect(labels()).toEqual(['Detail 5', 'Detail 4'])
    await wrapper.get('[aria-label="Archive Detail 4"]').trigger('click')
    await flushPromises()
    expect(f.rows.find(row => row.id === id(4))?.archived).toBe(true)
    await wrapper.get('[aria-label="Restore Detail 4"]').trigger('click')
    await flushPromises()
    expect(f.rows.find(row => row.id === id(4))?.archived).toBe(false)
    wrapper.unmount()
    const full = fixture([...Array.from({ length: 20 }, (_, i) => record(i + 10)), record(9, { archived: true })])
    const capped = mount(LocalTypeDetails, { props: { itemId, inventory: full.inventory } })
    await flushPromises()
    expect(capped.text()).toContain('20 details maximum')
    expect(capped.findAll('button').find(b => b.text() === 'Add')!.attributes('disabled')).toBeDefined()
    expect(capped.get('[aria-label="Restore Detail 9"]').attributes('disabled')).toBeDefined()
    capped.unmount()
  })
  it('retries a definite key refusal only once and reloads a stale edit', async () => {
    const f = fixture([record(4, { key: 'colour', archived: true })])
    f.refuse(write => write.body.key === 'colour' ? problem(409, 'detail_key_used') : undefined)
    const wrapper = mount(LocalTypeDetails, { props: { itemId, inventory: f.inventory } })
    await flushPromises()
    await wrapper.findAll('button').find(b => b.text() === 'Add')!.trigger('click')
    await wrapper.get('#type-detail-name').setValue('Colour')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(f.writes.map(write => write.body.key)).toEqual(['colour', 'colour_2'])
    expect(new Set(f.writes.map(write => write.key)).size).toBe(2)
    await wrapper.get('[aria-label="Edit Colour"]').trigger('click')
    f.replace(f.rows.map(row => row.label === 'Colour' ? { ...row, label: 'New colour', version: 3 } : row))
    await wrapper.get('#type-detail-name').setValue('Other colour')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Changed elsewhere. Reloaded.')
    expect(wrapper.text()).toContain('New colour')
    expect(wrapper.find('dialog').exists()).toBe(false)
    expect(f.writes).toHaveLength(3)
    wrapper.unmount()
  })
})

describe('Type barcodes and category', () => {
  it('keeps leading zeros, handles duplicates and reorders with the current Type version', async () => {
    const f = fixture()
    const wrapper = mount(LocalTypeBarcodes, { props: { item: f.item, inventory: f.inventory },
      global: { stubs: { LocalCameraScanner: true } } })
    await flushPromises()
    expect(wrapper.get('.barcode-rows li').text()).toContain('00123 Main')
    await wrapper.findAll('button').find(b => b.text() === 'Add')!.trigger('click')
    const input = wrapper.get('#selector-code')
    await input.setValue('00123')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toBe('Already added')
    await input.setValue('ABC-123')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toBe('Enter 1–64 digits')
    await input.setValue('000789')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(f.writes[0]).toMatchObject({ body: { action: 'add', code: '000789' }, version: '"1"', key: expect.any(String) })
    await wrapper.get('[aria-label="Move 00456 up"]').trigger('click')
    await flushPromises()
    expect(f.writes[1]).toMatchObject({ body: { action: 'reorder', barcodes: ['00456', '00123', '000789'] }, version: '"2"' })
    await wrapper.get('[aria-label="Remove 00123"]').trigger('click')
    expect(wrapper.text()).toContain('Cannot undo')
    await wrapper.get('dialog').findAll('button').find(b => b.text() === 'Remove')!.trigger('click')
    await flushPromises()
    expect(f.writes[2]).toMatchObject({ body: { action: 'remove', code: '00123' }, version: '"3"' })
    expect(f.codes).toEqual(['00456', '000789'])
    wrapper.unmount()
  })
  it('shows old code separately and removes only that text', async () => {
    const f = fixture([], ['00123'], 'ABC-123')
    const wrapper = mount(LocalTypeBarcodes, { props: { item: f.item, inventory: f.inventory } })
    await flushPromises()
    expect(wrapper.text()).toContain('Old code: ABC-123')
    await wrapper.get('[aria-label="Remove old code"]').trigger('click')
    await wrapper.get('dialog').findAll('button').find(b => b.text() === 'Remove')!.trigger('click')
    await flushPromises()
    expect(f.writes[0]).toMatchObject({ method: 'PATCH', version: '"1"', key: null })
    expect(f.item.upc).toBe('00123')
    expect(f.codes).toEqual(['00123'])
    expect(wrapper.text()).not.toContain('Old code:')
    wrapper.unmount()
  })
  it('caps at 20 and reloads on barcode version conflict', async () => {
    const f = fixture([], Array.from({ length: 20 }, (_, i) => '00' + i))
    const wrapper = mount(LocalTypeBarcodes, { props: { item: f.item, inventory: f.inventory } })
    await flushPromises()
    expect(wrapper.text()).toContain('20 barcodes maximum')
    expect(wrapper.findAll('button').find(b => b.text() === 'Add')!.attributes('disabled')).toBeDefined()
    f.refuse(() => problem(412))
    await wrapper.get('[aria-label="Move 001 up"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Changed elsewhere. Reloaded.')
    expect(f.writes).toHaveLength(1)
    wrapper.unmount()
  })
  it('selects household categories and Create by keyboard in the shared SearchField', async () => {
    const f = fixture()
    const wrapper = mount(LocalCategoryPicker, { props: { id: 'category', modelValue: '', inventory: f.inventory } })
    await flushPromises()
    const input = wrapper.get('[role="combobox"]')
    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('update:modelValue')).toEqual([['Electronics']])
    await wrapper.setProps({ modelValue: 'Tools' })
    await input.trigger('keydown', { key: 'ArrowDown' })
    expect(wrapper.get('[role="option"]').text()).toBe("Create 'Tools'")
    await input.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['Tools'])
    expect(input.attributes('aria-expanded')).toBe('false')
    wrapper.unmount()
  })
  it('uses a refreshed Type version for the ordinary metadata form and never submits upc', async () => {
    const f = fixture()
    const wrapper = mount(LocalReferenceManager, { props: { inventory: f.inventory, kind: 'catalogue',
      locations: [], locationWarning: false, initialItem: f.item, editorOnly: true },
      global: { stubs: { LocalCameraScanner: true } } })
    await flushPromises()
    expect(wrapper.find('#reference-upc').exists()).toBe(false)
    await wrapper.get('#reference-name').setValue('New cable')
    await wrapper.get('[aria-label="Barcodes"]').findAll('button').find(b => b.text() === 'Add')!.trigger('click')
    await wrapper.get('#selector-code').setValue('000789')
    await wrapper.get('[aria-label="Barcodes"] form').trigger('submit')
    await flushPromises()
    expect((wrapper.get('#reference-name').element as HTMLInputElement).value).toBe('New cable')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(f.writes[1]).toMatchObject({ body: { name: 'New cable' }, version: '"2"' })
    wrapper.unmount()
  })
  it('validates secondary barcode membership without equating it to upc', () => {
    expect(hasTypeBarcode({ upc: '001', barcodes: ['001', '002'] }, '002')).toBe(true)
    expect(hasTypeBarcode({ upc: '001', barcodes: ['002'] }, '001')).toBe(false)
    expect(hasTypeBarcode({ upc: '001' }, '001')).toBe(true)
    expect(hasTypeBarcode({ upc: 'ABC-123', barcodes: ['002'] }, 'ABC-123')).toBe(false)
  })
})
