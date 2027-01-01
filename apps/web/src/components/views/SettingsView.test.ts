import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { describe, expect, it, vi } from 'vitest'
import SettingsView from './SettingsView.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../../localApi'
import { settingsFixture } from '../../settingsFixtures'

const session: LocalSession = {
  accountId: '018f0000-0000-7000-8000-000000000001', groupId: '018f0000-0000-7000-8000-000000000002',
  username: 'sample', idleExpiresAt: 100, absoluteExpiresAt: 200,
}
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
const settingsPath = '/api/boxtrack/v1/groups/' + session.groupId + '/settings'
type Value = LocalInventory['SetSetting']['value']
function fixture() {
  const rows = settingsFixture()
  const money = rows[0]
  let failure = 0
  let reads = 0
  let failRead = false
  function apply(value: Value) {
    const level = money.levels[1]
    level.value = value
    level.version++
    money.value = value ?? 'CAD'
    money.source = value === null ? 'global' : 'household'
  }
  const writes: Array<{ path: string; body: LocalInventory['SetSetting']; version: string | null; key: string | null }> = []
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async input => {
    const request = input as Request
    const path = new URL(request.url).pathname
    if (request.method === 'PATCH') {
      const body = await request.json() as LocalInventory['SetSetting']
      writes.push({ path, body, version: request.headers.get('If-Match'), key: request.headers.get('Idempotency-Key') })
      if (failure) {
        const status = failure
        failure = 0
        if (status === 412) apply('EUR')
        if (status === 503) apply(body.value) // server may have committed
        return json({ code: 'ERROR' }, status)
      }
      apply(body.value)
      return json({ data: { key: money.key, ...money.levels[1] }, meta: { requestId: 'fixture' } })
    }
    expect(path).toBe(settingsPath)
    reads++
    if (failRead) return json({ code: 'ERROR' }, 503)
    // A new key on a newer server must not become a writable or visible row,
    // even if its response names copy keys this client already knows.
    return json({ data: { settings: [...rows].reverse().concat({ ...money, key: 'future.key' } as unknown as LocalInventory['Setting']) }, meta: { requestId: 'fixture' } })
  })
  const w = mount(SettingsView, { props: {
    inventory: createLocalApi(fetcher).forSession(session), groupId: session.groupId,
    route: { kind: 'settings', groupId: session.groupId, tab: 'household' },
    preferences: null, loading: false, saving: false, error: '',
  }, global: { plugins: [createPinia()] } })
  return { w, writes, reads: () => reads, fail: (status: number) => { failure = status }, failRead: (value: boolean) => { failRead = value } }
}
describe('registry settings screen', () => {
  it('orders groups from the response, ignores unknown keys and shows an inherited default', async () => {
    const { w } = fixture()
    try {
      await flushPromises()
      expect(w.findAll('.settings-groups h2').map(h => h.text())).toEqual(['Money', 'Barcodes', 'Purchases & warranties'])
      expect(w.findAll('.generated-setting-row')).toHaveLength(2)
      expect(w.text()).toContain('Instance default: CAD')
      expect(w.find('[aria-label="Reset Default currency"]').exists()).toBe(false)
      expect(w.find('[data-tab=account]').exists()).toBe(false)
    } finally { w.unmount() }
  })
  it('writes at household with the level version and fresh key, then resets to the higher value', async () => {
    const { w, writes, reads } = fixture()
    try {
      await flushPromises()
      await w.get('select').setValue('USD')
      await w.get('form[aria-label="Default currency"]').trigger('submit')
      await flushPromises()
      expect(writes[0]).toMatchObject({ path: settingsPath + '/household.currency/household', body: { value: 'USD' }, version: '"3"', key: expect.any(String) })
      expect(reads()).toBe(2)
      expect(w.get('select').element.value).toBe('USD')
      await w.get('[aria-label="Reset Default currency"]').trigger('click')
      await flushPromises()
      expect(writes[1]).toMatchObject({ body: { value: null }, version: '"4"' })
      expect(writes[1].key).not.toBe(writes[0].key)
      expect(w.get('select').element.value).toBe('CAD')
      expect(w.text()).toContain('Instance default: CAD')
    } finally { w.unmount() }
  })
  it('reloads 412 without replay, preserves the chosen value and retries on the new version', async () => {
    const { w, writes, fail, reads } = fixture()
    try {
      await flushPromises()
      fail(412)
      await w.get('select').setValue('JPY')
      await w.get('form[aria-label="Default currency"]').trigger('submit')
      await flushPromises()
      expect(w.text()).toContain('Changed elsewhere. Reloaded.')
      expect(w.get('select').element.value).toBe('JPY')
      expect(writes).toHaveLength(1)
      expect(reads()).toBe(2)
      await w.get('form[aria-label="Default currency"]').trigger('submit')
      await flushPromises()
      expect(writes[1]).toMatchObject({ body: { value: 'JPY' }, version: '"4"' })
      expect(writes[1].key).not.toBe(writes[0].key)
      expect(w.text()).toContain('Saved')
    } finally { w.unmount() }
  })
  it('reads back an uncertain write without replay or offering a stale retry', async () => {
    const { w, writes, fail, reads } = fixture()
    try {
      await flushPromises()
      fail(503)
      await w.get('select').setValue('JPY')
      await w.get('form[aria-label="Default currency"]').trigger('submit')
      await flushPromises()
      expect(w.text()).toContain('Couldn’t confirm the change. Reloaded.')
      expect(w.get('select').element.value).toBe('JPY')
      expect(writes).toHaveLength(1)
      expect(reads()).toBe(2)
      expect(w.find('[aria-label="Save Default currency"]').exists()).toBe(false)
    } finally { w.unmount() }
  })
  it('removes stale controls if the read fails and restores the attempted choice after retrying the read', async () => {
    const { w, writes, fail, failRead } = fixture()
    try {
      await flushPromises()
      fail(412)
      failRead(true)
      await w.get('select').setValue('JPY')
      await w.get('form[aria-label="Default currency"]').trigger('submit')
      await flushPromises()
      expect(w.find('select').exists()).toBe(false)
      expect(w.text()).toContain('Couldn’t load settings')
      failRead(false)
      await w.get('[role="alert"] button').trigger('click')
      await flushPromises()
      expect(w.get('select').element.value).toBe('JPY')
      expect(writes).toHaveLength(1)
    } finally { w.unmount() }
  })
})
