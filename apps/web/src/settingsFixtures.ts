import type { LocalInventory } from './localApi'

type Setting = LocalInventory['Setting']
export function settingsFixture(): Setting[] {
  return [
    {
      key: 'household.currency', valueType: 'currency', constraints: {}, default: 'CAD', lockable: false,
      tab: 'household', group: 'money', order: 10, labelKey: 'settings.household.currency.label',
      descriptionKey: 'settings.household.currency.description', value: 'CAD', source: 'global', locked: false,
      levels: [{ level: 'global', value: 'CAD', locked: false, version: 2, canChange: true },
        { level: 'household', value: null, locked: false, version: 3, canChange: true }],
    },
    {
      key: 'lookup.online', valueType: 'bool', constraints: {}, default: true, lockable: true,
      tab: 'household', group: 'barcodes', order: 20, labelKey: 'settings.lookup.online.label',
      descriptionKey: 'settings.lookup.online.description', value: true, source: 'default', locked: false,
      levels: [{ level: 'global', value: null, locked: false, version: 1, canChange: true },
        { level: 'household', value: null, locked: false, version: 1, canChange: true }],
    },
  ]
}
