import { computed, inject, type Component, type InjectionKey, type Ref } from 'vue'
import type LocalIcon from './components/LocalIcon.vue'
import type { LocalInventory } from './localApi'
import type { LocalRoute, SettingsTab, StockViewRoute } from './localRoutes'
import { quantityText, type InventoryClient, type PackingItem, type PackingMatch } from './packingQuantity'

type Icon = InstanceType<typeof LocalIcon>['$props']['name']
type Purpose = NonNullable<StockViewRoute['purpose']>
type Amount = Parameters<typeof quantityText>[0]
export type TeaserPlace = 'nav' | 'item-page'
export type ModuleRole = 'owner' | 'member'
export type ModulePreferences = LocalInventory['WorkspacePreferences']
export type MarkerRow = { purpose?: Exclude<Purpose, 'unassigned'> | null; byPurpose?: Record<Purpose, Amount> }
export type RowMarker = { key: Purpose; label: string }
export type UseFilterValue = { value: Purpose; label: string; detailLabel?: string }
type StockPage = { view: StockViewRoute['view']; label: string; description: string; purpose?: Purpose }
export type ItemModuleContext = { inventory: InventoryClient; stock: PackingMatch | null; disabled: boolean }
export type ModuleAction = { id: string; label: string; run: () => void; disabled?: boolean }
export type ModuleSection = { id: string; component: Component }
type ScanResolution = LocalInventory['LabelResolution']
type ProductionLink = { value: 'recipes' | 'events'; label: string }
export interface WorkspaceModule {
  id: string
  name: string
  available: boolean
  workspacePage?: { stock?: StockPage; production?: readonly ProductionLink[] }
  navEntry?: { icon: Icon; route: (groupId: string) => LocalRoute }
  homeCard?: { icon: Icon; view: StockViewRoute['view']; description: string }
  rowMarkers?: (row: MarkerRow) => readonly RowMarker[]
  useFilterValues?: readonly UseFilterValue[]
  itemActions?: (item: PackingItem, ctx: ItemModuleContext) => readonly ModuleAction[]
  itemSections?: readonly ModuleSection[]
  scanActions?: (resolution: ScanResolution) => readonly ModuleAction[]
  settingsGroups?: readonly (ModuleSection & { tab: SettingsTab })[]
  teasers?: readonly TeaserPlace[]
}

const positive = (amount: Amount) => typeof amount === 'number' ? amount > 0 : /[1-9]/.test(amount.amount)
const purposeKeys = ['sale', 'household', 'unassigned'] as const
function marker(value: UseFilterValue) {
  return (row: MarkerRow): RowMarker[] => {
    if (!row.byPurpose) return row.purpose === value.value ? [{ key: value.value, label: value.label }] : []
    const entries = purposeKeys.filter(key => positive(row.byPurpose![key]))
    if (!entries.includes(value.value) || (value.value === 'unassigned' && entries.length === 1)) return []
    return [{ key: value.value, label: value.label +
      (entries.length > 1 ? ' · ' + quantityText(row.byPurpose[value.value], true) : '') }]
  }
}
const unassigned: UseFilterValue = { value: 'unassigned', label: 'Unassigned' }
const household: UseFilterValue = { value: 'household', label: 'Household', detailLabel: 'Household use' }
const sale: UseFilterValue = { value: 'sale', label: 'For sale' }

// The registry describes installed client features, not authorization. M1
// preserves the current navigation: only Home and the stock selector have
// workspace shortcuts. navEntry is intentionally empty until one is needed.
export const workspaces: readonly WorkspaceModule[] = [
  { id: 'storage', name: 'Storage', available: true,
    workspacePage: { stock: { view: 'all', label: 'All stock', description: 'All positive recorded stock, including unassigned stock.' } },
    rowMarkers: marker(unassigned), useFilterValues: [unassigned] },
  { id: 'pantry', name: 'Pantry', available: true,
    workspacePage: { stock: { view: 'pantry', label: 'Pantry', purpose: 'household', description: 'Stock explicitly allocated for household use. No food classification is inferred.' } },
    homeCard: { icon: 'pantry', view: 'pantry', description: 'See what is in your pantry' },
    rowMarkers: marker(household), useFilterValues: [household], teasers: ['nav', 'item-page'] },
  { id: 'belongings', name: 'Belongings', available: false },
  { id: 'crafts', name: 'Crafts', available: false },
  { id: 'make-sell', name: 'Make & Sell', available: true,
    workspacePage: { stock: { view: 'make-sell', label: 'Make & Sell', purpose: 'sale', description: 'Stock marked for sale. Intended use does not confirm sale eligibility or availability for a particular customer.' },
      production: [{ value: 'recipes', label: 'Recipes' }, { value: 'events', label: 'Production history' }] },
    homeCard: { icon: 'make-sell', view: 'make-sell', description: 'Manage things you make and sell' },
    rowMarkers: marker(sale), useFilterValues: [sale], teasers: ['nav', 'item-page'] },
  { id: 'garden', name: 'Garden', available: false },
  { id: 'digital', name: 'Digital', available: false },
  { id: 'camping', name: 'Camping/RV', available: false },
]

export interface ModuleState {
  module: WorkspaceModule
  available: boolean
  enabled: boolean
  shown: boolean
}
// M2 seam: replace this resolver with the verified household manifest value.
// No inference from the personal preferences or session/account name.
export function householdModuleEnabled(module: WorkspaceModule): boolean { return module.available }
export function moduleStates(preferences: ModulePreferences | null, modules = workspaces,
  enabledForHousehold = householdModuleEnabled): ModuleState[] {
  return modules.map(module => {
    const core = module.id === 'storage'
    const available = core || module.available
    return { module, available, enabled: core || (available && enabledForHousehold(module)),
      shown: core || (!!preferences && !preferences.disabledWorkspaces.includes(module.id) && (available || preferences.showUpcoming)) }
  })
}

export const moduleStatesKey: InjectionKey<Readonly<Ref<readonly ModuleState[]>>> = Symbol('workspace module states')
export const moduleRoleKey: InjectionKey<Readonly<Ref<ModuleRole>>> = Symbol('workspace module role')
export function useModuleStates(preferences: () => ModulePreferences | null = () => null) {
  return inject(moduleStatesKey, computed(() => moduleStates(preferences())))
}
export function enabledModules(states: readonly ModuleState[]) {
  return states.filter(state => state.enabled).map(state => state.module)
}
export function shownModules(states: readonly ModuleState[]) {
  return states.filter(state => state.enabled && state.shown).map(state => state.module)
}
export function moduleTeasers(states: readonly ModuleState[], place: TeaserPlace) {
  return states.filter(state => state.module.id !== 'storage' && !state.enabled && state.module.teasers?.includes(place))
}
export function stockPages(states: readonly ModuleState[]) {
  return enabledModules(states).flatMap(module => module.workspacePage?.stock ? [{ module, page: module.workspacePage.stock }] : [])
}
export function productionLinks(states: readonly ModuleState[]) {
  return enabledModules(states).flatMap(module => module.workspacePage?.production ?? [])
}
export function workspaceRouteEnabled(states: readonly ModuleState[], route: LocalRoute) {
  if (route.kind === 'production') return productionLinks(states).some(link => link.value === route.view)
  if (route.kind === 'stock-view' && !stockPages(states).some(({ page }) => page.view === route.view)) return false
  if ((route.kind === 'stock-view' || route.kind === 'resource') && route.purpose)
    return useFilterValues(states).some(option => option.value === route.purpose)
  return true
}
export function rowMarkers(states: readonly ModuleState[], row: MarkerRow) {
  return enabledModules(states).flatMap(module => module.rowMarkers?.(row) ?? [])
    .sort((a, b) => purposeKeys.indexOf(a.key) - purposeKeys.indexOf(b.key))
}
export function useFilterValues(states: readonly ModuleState[]) {
  const order = ['household', 'sale', 'unassigned']
  return enabledModules(states).flatMap(module => module.useFilterValues ?? [])
    .sort((a, b) => order.indexOf(a.value) - order.indexOf(b.value))
}
export function purposeLabel(states: readonly ModuleState[], purpose: MarkerRow['purpose']) {
  const value = useFilterValues(states).find(option => option.value === (purpose ?? 'unassigned'))
  return value?.detailLabel ?? value?.label
}
