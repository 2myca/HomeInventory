/** Local preview URLs use fragments so static hosting needs no rewrites.
 * A URL addresses a view only; never contains a session or authorizes access.
 */
export type Workspace = 'find' | 'pack' | 'locations' | 'items' | 'labels' | 'settings'
export type Resource = 'boxes' | 'locations' | 'items'
export type PlacementTask = 'place-box-first' | 'place-location-first'
export type BoxAction = 'edit' | 'move' | 'confirm-location' | 'print-label'
export type LocationAction = 'edit' | 'print-label'
export type ItemAction = 'edit' | 'edit-text'
export type ReferenceAction = LocationAction | ItemAction
export type StockAction = 'move' | 'asset' | 'purchase'
export type ItemSection = 'stock' | 'history' | 'details'
export type ScannerPage = 'find' | 'pack'
export type LocalTaskRoute =
  | { kind: 'task'; action: 'pack-box'; groupId: string; id: string }
  | { kind: 'task'; action: 'box-action'; operation: BoxAction; groupId: string; id: string }
  | { kind: 'task'; action: 'location-action'; operation: LocationAction; groupId: string; id: string }
  | { kind: 'task'; action: 'item-action'; operation: ItemAction; groupId: string; id: string }
  | { kind: 'task'; action: PlacementTask; groupId: string }
export type WarrantyPolicyRoute = { kind: 'warranty-policy'; groupId: string; policyId?: string; operation?: 'new' | 'edit' }
export type LocalRoute =
  | WarrantyPolicyRoute
  | { kind: 'workspace'; page: Workspace }
  | { kind: 'resource'; resource: Resource; groupId: string; id: string }
  | { kind: 'create'; resource: Resource; groupId: string }
  | { kind: 'section'; resource: 'items'; groupId: string; id: string; section: Exclude<ItemSection, 'stock'> }
  | { kind: 'section'; resource: 'boxes'; groupId: string; id: string; section: 'activity' }
  | { kind: 'scanner'; groupId: string; page: ScannerPage }
  | { kind: 'stock'; groupId: string; itemId: string; placementId: string; operation?: StockAction }
  | LocalTaskRoute

const uuid7 = '[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}'
const warrantyPolicyPattern = new RegExp('^#/groups/(' + uuid7 + ')/settings/warranty-policies(?:/(new|(' + uuid7 + ')(?:/(edit))?))? new RegExp('^#/groups/(' + uuid7 + ')/(boxes|locations|items)/(' + uuid7 + ')$')
const itemSectionPattern = new RegExp('^#/groups/(' + uuid7 + ')/items/(' + uuid7 + ')/(history|details)$')
const boxSectionPattern = new RegExp('^#/groups/(' + uuid7 + ')/boxes/(' + uuid7 + ')/activity$')
const scannerPattern = new RegExp('^#/groups/(' + uuid7 + ')/(find|pack)/scan$')
const createPattern = new RegExp('^#/groups/(' + uuid7 + ')/(boxes|locations|items)/new$')
const stockPattern = new RegExp('^#/groups/(' + uuid7 + ')/items/(' + uuid7 + ')/stock/(' + uuid7 + ')(?:/(move|asset|purchase))?$')
const packingPattern = new RegExp('^#/groups/(' + uuid7 + ')/boxes/(' + uuid7 + ')/pack$')
const boxActionPattern = new RegExp('^#/groups/(' + uuid7 + ')/boxes/(' + uuid7 + ')/(edit|move|confirm-location|print-label)$')
const locationActionPattern = new RegExp('^#/groups/(' + uuid7 + ')/locations/(' + uuid7 + ')/(edit|print-label)$')
const itemActionPattern = new RegExp('^#/groups/(' + uuid7 + ')/items/(' + uuid7 + ')/(edit|edit-text)$')
const placementPattern = new RegExp('^#/groups/(' + uuid7 + ')/locations/(place-box-first|place-location-first)$')

export function parseLocalRoute(hash: string): LocalRoute | null {
  if (!hash) return { kind: 'workspace', page: 'find' }
  if (/\s/.test(hash)) return null
  const workspace = /^#\/(find|pack|locations|items|labels|settings)$/.exec(hash)
  if (workspace) return { kind: 'workspace', page: workspace[1] as Workspace }
  const warranty = warrantyPolicyPattern.exec(hash)
  if (warranty) return { kind: 'warranty-policy', groupId: warranty[1]!,
    ...(warranty[3] ? { policyId: warranty[3] } : {}),
    ...(warranty[2] === 'new' ? { operation: 'new' as const } : warranty[4] ? { operation: 'edit' as const } : {}) }
  const itemSection = itemSectionPattern.exec(hash)
  if (itemSection) return { kind: 'section', resource: 'items', groupId: itemSection[1]!, id: itemSection[2]!, section: itemSection[3] as Exclude<ItemSection, 'stock'> }
  const boxSection = boxSectionPattern.exec(hash)
  if (boxSection) return { kind: 'section', resource: 'boxes', groupId: boxSection[1]!, id: boxSection[2]!, section: 'activity' }
  const scanner = scannerPattern.exec(hash)
  if (scanner) return { kind: 'scanner', groupId: scanner[1]!, page: scanner[2] as ScannerPage }
  const create = createPattern.exec(hash)
  if (create) return { kind: 'create', groupId: create[1]!, resource: create[2] as Resource }
  const stock = stockPattern.exec(hash)
  if (stock) return { kind: 'stock', groupId: stock[1]!, itemId: stock[2]!, placementId: stock[3]!,
    ...(stock[4] ? { operation: stock[4] as StockAction } : {}) }
  const packing = packingPattern.exec(hash)
  if (packing) return { kind: 'task', action: 'pack-box', groupId: packing[1]!, id: packing[2]! }
  const boxAction = boxActionPattern.exec(hash)
  if (boxAction) return { kind: 'task', action: 'box-action', groupId: boxAction[1]!, id: boxAction[2]!, operation: boxAction[3] as BoxAction }
  const locationAction = locationActionPattern.exec(hash)
  if (locationAction) return { kind: 'task', action: 'location-action', groupId: locationAction[1]!, id: locationAction[2]!, operation: locationAction[3] as LocationAction }
  const itemAction = itemActionPattern.exec(hash)
  if (itemAction) return { kind: 'task', action: 'item-action', groupId: itemAction[1]!, id: itemAction[2]!, operation: itemAction[3] as ItemAction }
  const placement = placementPattern.exec(hash)
  if (placement) return { kind: 'task', action: placement[2] as PlacementTask, groupId: placement[1]! }
  const resource = resourcePattern.exec(hash)
  if (resource) return { kind: 'resource', groupId: resource[1]!, resource: resource[2] as Resource, id: resource[3]! }
  return null
}

export function localRouteHash(route: LocalRoute): string {
  if (route.kind === 'workspace') return '#/' + route.page
  const prefix = '#/groups/' + route.groupId
  if (route.kind === 'warranty-policy') return prefix + '/settings/warranty-policies' +
    (route.policyId ? '/' + route.policyId : '') + (route.operation ? '/' + route.operation : '')
  if (route.kind === 'section') return prefix + '/' + route.resource + '/' + route.id + '/' + route.section
  if (route.kind === 'scanner') return prefix + '/' + route.page + '/scan'
  if (route.kind === 'create') return prefix + '/' + route.resource + '/new'
  if (route.kind === 'resource') return prefix + '/' + route.resource + '/' + route.id
  if (route.kind === 'stock') return prefix + '/items/' + route.itemId + '/stock/' + route.placementId +
    (route.operation ? '/' + route.operation : '')
  if (route.action === 'box-action') return prefix + '/boxes/' + route.id + '/' + route.operation
  if (route.action === 'location-action') return prefix + '/locations/' + route.id + '/' + route.operation
  if (route.action === 'item-action') return prefix + '/items/' + route.id + '/' + route.operation
  return route.action === 'pack-box' ? prefix + '/boxes/' + route.id + '/pack'
    : prefix + '/locations/' + route.action
}
)
const resourcePattern = new RegExp('^#/groups/(' + uuid7 + ')/(boxes|locations|items)/(' + uuid7 + ')$')
const itemSectionPattern = new RegExp('^#/groups/(' + uuid7 + ')/items/(' + uuid7 + ')/(history|details)$')
const boxSectionPattern = new RegExp('^#/groups/(' + uuid7 + ')/boxes/(' + uuid7 + ')/activity$')
const scannerPattern = new RegExp('^#/groups/(' + uuid7 + ')/(find|pack)/scan$')
const createPattern = new RegExp('^#/groups/(' + uuid7 + ')/(boxes|locations|items)/new$')
const stockPattern = new RegExp('^#/groups/(' + uuid7 + ')/items/(' + uuid7 + ')/stock/(' + uuid7 + ')(?:/(move|asset|purchase))?$')
const packingPattern = new RegExp('^#/groups/(' + uuid7 + ')/boxes/(' + uuid7 + ')/pack$')
const boxActionPattern = new RegExp('^#/groups/(' + uuid7 + ')/boxes/(' + uuid7 + ')/(edit|move|confirm-location|print-label)$')
const locationActionPattern = new RegExp('^#/groups/(' + uuid7 + ')/locations/(' + uuid7 + ')/(edit|print-label)$')
const itemActionPattern = new RegExp('^#/groups/(' + uuid7 + ')/items/(' + uuid7 + ')/(edit|edit-text)$')
const placementPattern = new RegExp('^#/groups/(' + uuid7 + ')/locations/(place-box-first|place-location-first)$')

export function parseLocalRoute(hash: string): LocalRoute | null {
  if (!hash) return { kind: 'workspace', page: 'find' }
  if (/\s/.test(hash)) return null
  const workspace = /^#\/(find|pack|locations|items|labels|settings)$/.exec(hash)
  if (workspace) return { kind: 'workspace', page: workspace[1] as Workspace }
  const itemSection = itemSectionPattern.exec(hash)
  if (itemSection) return { kind: 'section', resource: 'items', groupId: itemSection[1]!, id: itemSection[2]!, section: itemSection[3] as Exclude<ItemSection, 'stock'> }
  const boxSection = boxSectionPattern.exec(hash)
  if (boxSection) return { kind: 'section', resource: 'boxes', groupId: boxSection[1]!, id: boxSection[2]!, section: 'activity' }
  const scanner = scannerPattern.exec(hash)
  if (scanner) return { kind: 'scanner', groupId: scanner[1]!, page: scanner[2] as ScannerPage }
  const create = createPattern.exec(hash)
  if (create) return { kind: 'create', groupId: create[1]!, resource: create[2] as Resource }
  const stock = stockPattern.exec(hash)
  if (stock) return { kind: 'stock', groupId: stock[1]!, itemId: stock[2]!, placementId: stock[3]!,
    ...(stock[4] ? { operation: stock[4] as StockAction } : {}) }
  const packing = packingPattern.exec(hash)
  if (packing) return { kind: 'task', action: 'pack-box', groupId: packing[1]!, id: packing[2]! }
  const boxAction = boxActionPattern.exec(hash)
  if (boxAction) return { kind: 'task', action: 'box-action', groupId: boxAction[1]!, id: boxAction[2]!, operation: boxAction[3] as BoxAction }
  const locationAction = locationActionPattern.exec(hash)
  if (locationAction) return { kind: 'task', action: 'location-action', groupId: locationAction[1]!, id: locationAction[2]!, operation: locationAction[3] as LocationAction }
  const itemAction = itemActionPattern.exec(hash)
  if (itemAction) return { kind: 'task', action: 'item-action', groupId: itemAction[1]!, id: itemAction[2]!, operation: itemAction[3] as ItemAction }
  const placement = placementPattern.exec(hash)
  if (placement) return { kind: 'task', action: placement[2] as PlacementTask, groupId: placement[1]! }
  const resource = resourcePattern.exec(hash)
  if (resource) return { kind: 'resource', groupId: resource[1]!, resource: resource[2] as Resource, id: resource[3]! }
  return null
}

export function localRouteHash(route: LocalRoute): string {
  if (route.kind === 'workspace') return '#/' + route.page
  const prefix = '#/groups/' + route.groupId
  if (route.kind === 'section') return prefix + '/' + route.resource + '/' + route.id + '/' + route.section
  if (route.kind === 'scanner') return prefix + '/' + route.page + '/scan'
  if (route.kind === 'create') return prefix + '/' + route.resource + '/new'
  if (route.kind === 'resource') return prefix + '/' + route.resource + '/' + route.id
  if (route.kind === 'stock') return prefix + '/items/' + route.itemId + '/stock/' + route.placementId +
    (route.operation ? '/' + route.operation : '')
  if (route.action === 'box-action') return prefix + '/boxes/' + route.id + '/' + route.operation
  if (route.action === 'location-action') return prefix + '/locations/' + route.id + '/' + route.operation
  if (route.action === 'item-action') return prefix + '/items/' + route.id + '/' + route.operation
  return route.action === 'pack-box' ? prefix + '/boxes/' + route.id + '/pack'
    : prefix + '/locations/' + route.action
}
