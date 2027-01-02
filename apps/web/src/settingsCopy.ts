import type { LocalInventory } from './localApi'
import { settingsTabs, type SettingsTab } from './localRoutes'

type Setting = LocalInventory['Setting']
type CopyKey = `settings.${LocalInventory['SettingKey']}.${'label' | 'description'}`

// The registry owns placement and behavior. This table owns client copy only.
// Exhaustiveness against the generated contract catches newly declared keys.
export const settingCopy = {
  'settings.household.currency.label': 'Default currency',
  'settings.household.currency.description': 'Prefills new prices. Saved prices keep their own currency.',
  'settings.lookup.online.label': 'Online barcode lookup',
  'settings.lookup.online.description': 'Look up unknown barcodes online.',
  'tab.household': 'Household',
  'tab.workspaces': 'Workspaces',
  'tab.scanner': 'Scanner',
  'group.money': 'Money',
  'group.barcodes': 'Barcodes',
} satisfies Record<CopyKey | `tab.${SettingsTab}` | 'group.money' | 'group.barcodes', string>

export function settingText(key: string): string | undefined {
  return Object.hasOwn(settingCopy, key) ? settingCopy[key as keyof typeof settingCopy] : undefined
}

export function knownSetting(setting: Setting) {
  return !!settingText(`settings.${setting.key}.label`) &&
    !!settingText(setting.labelKey) && !!settingText(setting.descriptionKey) &&
    settingsTabs.some(tab => tab === setting.tab)
}

export function groupSettings(settings: readonly Setting[], tab: SettingsTab) {
  const groups = new Map<string, Setting[]>()
  for (const setting of settings.filter(row => row.tab === tab && knownSetting(row))
    .sort((a, b) => a.order - b.order || a.key.localeCompare(b.key))) {
    const group = groups.get(setting.group) ?? []
    group.push(setting)
    groups.set(setting.group, group)
  }
  return [...groups].map(([key, rows]) => ({
    key, label: settingText('group.' + key) ?? key.replace(/[-_]/g, ' ').replace(/^./, first => first.toUpperCase()),
    rows,
  }))
}

// Global writes are reserved for Administration. A household group controls
// its own value even if the session also has instance permissions.
export function settingLevel(setting: Setting) {
  return setting.tab === 'household'
    ? setting.levels.find(row => row.level === 'household')
    : [...setting.levels].reverse().find(row => row.level !== 'global')
}
