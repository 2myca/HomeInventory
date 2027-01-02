import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import SettingRow from './SettingRow.vue'
import { settingsFixture } from '../settingsFixtures'
import type { LocalInventory } from '../localApi'

type Setting = LocalInventory['Setting']
const row = (patch: Partial<Setting> = {}) => ({ ...settingsFixture()[0], ...patch }) as Setting

describe('generated setting controls', () => {
  it('uses the existing currency picker, including the searchable list and explicit save', async () => {
    const w = mount(SettingRow, { props: { setting: row({ value: 'SEK' }), busy: false }, attachTo: document.body })
    try {
      const select = w.get<HTMLSelectElement>('select')
      expect(select.element.value).toBe('SEK')
      expect(select.classes()).toContain('select-field')
      expect(w.text()).toContain('Prefills new prices. Saved prices keep their own currency.')
      await select.setValue('more')
      const search = w.get('input[role="combobox"]')
      await search.setValue('Japanese yen')
      await search.trigger('keydown', { key: 'ArrowDown' })
      await search.trigger('keydown', { key: 'Enter' })
      expect(select.element.value).toBe('JPY')
      expect(w.emitted('save')).toBeUndefined()
      await w.get('form').trigger('submit')
      expect(w.emitted('save')).toEqual([['JPY']])
    } finally { w.unmount() }
  })
  it('uses a native switch for bool and a shared select with exactly the enum choices', async () => {
    const w = mount(SettingRow, { props: { setting: settingsFixture()[1], busy: false } })
    try {
      await w.get('input[role="switch"]').setValue(false)
      await w.get('form').trigger('submit')
      expect(w.emitted('save')).toEqual([[false]])
      await w.setProps({ setting: row({ valueType: 'enum', constraints: { values: ['one', 'two'] }, default: 'one', value: 'one' }) })
      const select = w.get('select')
      expect(select.classes()).toContain('select-field')
      expect(select.findAll('option').map(option => option.text())).toEqual(['one', 'two'])
      await select.setValue('two')
      await w.get('form').trigger('submit')
      expect(w.emitted('save')?.[1]).toEqual(['two'])
    } finally { w.unmount() }
  })
  it('honours string length and numeric min/max, rejecting invalid and empty drafts', async () => {
    const w = mount(SettingRow, { props: { setting: row({ valueType: 'string', constraints: { maxLength: 4 }, default: 'a', value: 'a' }), busy: false } })
    try {
      expect(w.get('input').attributes('maxlength')).toBe('4')
      await w.get('input').setValue('abcde')
      await w.get('form').trigger('submit')
      expect(w.emitted('save')).toBeUndefined()
      await w.get('input').setValue('abcd')
      await w.get('form').trigger('submit')
      expect(w.emitted('save')).toEqual([['abcd']])
      await w.setProps({ setting: row({ valueType: 'number', constraints: { min: 1, max: 5 }, default: 2, value: 2 }) })
      for (const value of ['0', '6', '', 'oops']) {
        await w.get('input').setValue(value)
        await w.get('form').trigger('submit')
        expect(w.emitted('save')).toHaveLength(1)
      }
      await w.get('input').setValue('3.5')
      await w.get('form').trigger('submit')
      expect(w.emitted('save')?.[1]).toEqual([3.5])
    } finally { w.unmount() }
  })
  it('shows inherited value, makes locked/unauthorized rows read-only, and does not emit a write', async () => {
    const setting = row({ tab: 'workspaces', source: 'household', value: 'USD', levels: [
      { level: 'household', value: 'USD', locked: true, canChange: true, version: 2 },
      { level: 'user', value: 'CAD', locked: false, canChange: false, version: 3 },
    ] })
    const w = mount(SettingRow, { props: { setting, busy: false } })
    try {
      expect(w.text()).toContain('Household default: USD')
      expect(w.text()).toContain('Locked by the household')
      expect(w.get('select').element.disabled).toBe(true)
      expect(w.find('button').exists()).toBe(false)
      await w.get('form').trigger('submit')
      expect(w.emitted('save')).toBeUndefined()
      await w.setProps({ setting: row({ levels: [{ level: 'household', value: 'CAD', locked: false, version: 3, canChange: false }] }) })
      expect(w.text()).toContain('Read-only')
      expect(w.get('select').element.disabled).toBe(true)
    } finally { w.unmount() }
  })
})
