// @vitest-environment node
import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'
import { settingsFixture } from './settingsFixtures'
import { groupSettings, settingText } from './settingsCopy'

it('has copy for every label and description declared by the server registry', () => {
  // Read declaration metadata as text in this test only. The running client
  // consumes generated types and the settings response, not server modules.
  const registry = readFileSync(new URL('../../../services/boxtrack_persistence/setting_types.py', import.meta.url), 'utf8')
  const spec = JSON.parse(readFileSync(new URL('../../../spec/boxtrack-local-reads.openapi.json', import.meta.url), 'utf8'))
  const declaredCount = spec.components.schemas.SettingKey.enum.length
  for (const name of ['label_key', 'description_key']) {
    const keys = [...registry.matchAll(new RegExp(name + '="([^"]+)"', 'g'))].map(match => match[1])
    expect(keys).toHaveLength(declaredCount)
    expect(new Set(keys).size).toBe(declaredCount)
    for (const key of keys) expect(settingText(key), key).toBeTruthy()
  }
})

it('groups and orders known settings by their registry metadata rather than their keys', () => {
  const [currency, lookup] = settingsFixture()
  const rows = [
    { ...currency, group: 'barcodes', order: 30, tab: 'scanner' },
    { ...lookup, group: 'barcodes', order: 5, tab: 'scanner' },
  ]
  expect(groupSettings(rows, 'household')).toEqual([])
  expect(groupSettings(rows, 'scanner')[0].rows.map(row => row.key)).toEqual(['lookup.online', 'household.currency'])
})
