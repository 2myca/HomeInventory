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
export type StockAction = 'move' | 'asset' | 'purchase' | 'lot' | 'consume'
export type ItemSection = 'stock' | 'history' | 'details'
export type ScannerPage = 'find' | 'pack'
export type LocalTaskRoute =
  | { kind: 'task'; action: 'pack-box'; groupId: string; id: string }
  | { kind: 'task'; action: 'box-action'; operation: BoxAction; groupId: string; id: string }
  | { kind: 'task'; action: 'location-action'; operation: LocationAction; groupId: string; id: string }
  | { kind: 'task'; action: 'item-action'; operation: ItemAction; groupId: string; id: string }
  | { kind: 'task'; action: PlacementTask; groupId: string }
export type WarrantyPolicyRoute = { kind: 'warranty-policy'; groupId: string; policyId?: string; operation?: 'new' | 'edit' }
export type StockViewRoute = { kind: 'stock-view'; groupId: string; view: 'all' | 'pantry' | 'make-sell'; purpose?: 'household' | 'sale' | 'unassigned'; expiry?: 'unknown'; expiresBy?: string; q?: string; barcode?: string; containerId?: string; itemId?: string; page?: number }
export type ProductionRoute =
  | { kind: 'production'; groupId: string; view: 'recipes'; recipeId?: string; operation?: 'new' | 'edit'; revision?: number }
  | { kind: 'production'; groupId: string; view: 'events'; eventId?: string; lotId?: string; operation?: 'new'; recipeId?: string; revision?: number }
export type LocalRoute =
  | ProductionRoute
  | StockViewRoute
  | WarrantyPolicyRoute
  | { kind: 'workspace'; page: Workspace }
  | { kind: 'resource'; resource: Resource; groupId: string; id: string }
  | { kind: 'create'; resource: Resource; groupId: string }
  | { kind: 'section'; resource: 'items'; groupId: string; id: string; section: Exclude<ItemSection, 'stock'> }
  | { kind: 'section'; resource: 'boxes'; groupId: string; id: string; section: 'activity' }
  | { kind: 'scanner'; groupId: string; page: ScannerPage }
  | { kind: 'barcode'; groupId: string; code: string; create?: true }
  | { kind: 'stock'; groupId: string; itemId: string; placementId: string; operation?: StockAction }
  | LocalTaskRoute

const uuid7 = '[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}'
const warrantyPolicyPattern = new RegExp('^#/groups/(' + uuid7 + ')/settings/warranty-policies(?:/(new|(' + uuid7 + ')(?:/(edit))?))?$')
const resourcePattern = new RegExp('^#/groups/(' + uuid7 + ')/(boxes|locations|items)/(' + uuid7 + ')$')
const itemSectionPattern = new RegExp('^#/groups/(' + uuid7 + ')/items/(' + uuid7 + ')/(history|details)$')
const boxSectionPattern = new RegExp('^#/groups/(' + uuid7 + ')/boxes/(' + uuid7 + ')/activity$')
const barcodePattern = new RegExp('^#/groups/(' + uuid7 + ')/find/barcode/([0-9]{1,64})(/new)?$')
const scannerPattern = new RegExp('^#/groups/(' + uuid7 + ')/(find|pack)/scan$')
const createPattern = new RegExp('^#/groups/(' + uuid7 + ')/(boxes|locations|items)/new$')
const stockPattern = new RegExp('^#/groups/(' + uuid7 + ')/items/(' + uuid7 + ')/stock/(' + uuid7 + ')(?:/(move|asset|purchase|lot|consume))?$')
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
  const stockView = new RegExp('^#/groups/(' + uuid7 + ')/stock-view/(all|pantry|make-sell)(?:\\?([^#]+))?$').exec(hash)
  if (stockView) {
    const params = new URLSearchParams(stockView[3] ?? '')
    const keys = ['purpose', 'expiry', 'expiresBy', 'q', 'barcode', 'containerId', 'itemId', 'page']
    for (const key of params.keys()) if (!keys.includes(key) || params.getAll(key).length !== 1) return null
    const route: StockViewRoute = { kind: 'stock-view', groupId: stockView[1]!, view: stockView[2] as StockViewRoute['view'] }
    const purpose = params.get('purpose'), expiry = params.get('expiry'), expiresBy = params.get('expiresBy')
    const q = params.get('q'), barcode = params.get('barcode'), containerId = params.get('containerId'), itemId = params.get('itemId'), page = params.get('page')
    if (purpose !== null) {
      if (route.view !== 'all' || !['household', 'sale', 'unassigned'].includes(purpose)) return null
      route.purpose = purpose as StockViewRoute['purpose']
    }
    if (expiry !== null) { if (expiry !== 'unknown' || expiresBy !== null) return null; route.expiry = expiry }
    if (expiresBy !== null) { if (!/^\d{4}-\d{2}-\d{2}$/.test(expiresBy)) return null; route.expiresBy = expiresBy }
    if (q !== null) { if (!q.trim() || q.length > 200) return null; route.q = q }
    if (barcode !== null) { if (!/^[0-9]{1,64}$/.test(barcode)) return null; route.barcode = barcode }
    const idPattern = new RegExp('^' + uuid7 + '$')
    if (containerId !== null) { if (!idPattern.test(containerId)) return null; route.containerId = containerId }
    if (itemId !== null) { if (!idPattern.test(itemId)) return null; route.itemId = itemId }
    if (page !== null) { if (!/^[1-9][0-9]{0,8}$/.test(page)) return null; route.page = Number(page) }
    return route
  }
  const recipes = new RegExp('^#/groups/(' + uuid7 + ')/production/recipes(?:/(new|(' + uuid7 + ')(?:/(edit|revisions/([1-9][0-9]{0,9})))?))?$').exec(hash)
  if (recipes) {
    const revision = recipes[5] ? Number(recipes[5]) : undefined
    if (revision !== undefined && revision > 2147483647) return null
    return { kind: 'production', groupId: recipes[1]!, view: 'recipes',
      ...(recipes[3] ? { recipeId: recipes[3] } : {}),
      ...(recipes[2] === 'new' ? { operation: 'new' as const } : recipes[4] === 'edit' ? { operation: 'edit' as const } : {}),
      ...(revision !== undefined ? { revision } : {}) }
  }
  const completion = new RegExp('^#/groups/(' + uuid7 + ')/production/events/new(?:/recipes/(' + uuid7 + ')/revisions/([1-9][0-9]{0,9}))?('^#/groups/(' + uuid7 + ')/production/events(?:/(' + uuid7 + '))?$').exec(hash)
  if (events) return { kind: 'production', groupId: events[1]!, view: 'events', ...(events[2] ? { eventId: events[2] } : {}) }
  const producer = new RegExp('^#/groups/(' + uuid7 + ')/production/lots/(' + uuid7 + ')$').exec(hash)
  if (producer) return { kind: 'production', groupId: producer[1]!, view: 'events', lotId: producer[2]! }
  const warranty = warrantyPolicyPattern.exec(hash)
  if (warranty) return { kind: 'warranty-policy', groupId: warranty[1]!,
    ...(warranty[3] ? { policyId: warranty[3] } : {}),
    ...(warranty[2] === 'new' ? { operation: 'new' as const } : warranty[4] ? { operation: 'edit' as const } : {}) }
  const itemSection = itemSectionPattern.exec(hash)
  if (itemSection) return { kind: 'section', resource: 'items', groupId: itemSection[1]!, id: itemSection[2]!, section: itemSection[3] as Exclude<ItemSection, 'stock'> }
  const boxSection = boxSectionPattern.exec(hash)
  if (boxSection) return { kind: 'section', resource: 'boxes', groupId: boxSection[1]!, id: boxSection[2]!, section: 'activity' }
  const barcode = barcodePattern.exec(hash)
  if (barcode) return { kind: 'barcode', groupId: barcode[1]!, code: barcode[2]!,
    ...(barcode[3] ? { create: true as const } : {}) }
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
  if (route.kind === 'stock-view') {
    const params = new URLSearchParams()
    for (const key of ['purpose', 'expiry', 'expiresBy', 'q', 'barcode', 'containerId', 'itemId', 'page'] as const) {
      const value = route[key]
      if (value !== undefined) params.set(key, String(value))
    }
    const query = params.toString()
    return prefix + '/stock-view/' + route.view + (query ? '?' + query : '')
  }
  if (route.kind === 'production') {
    const root = prefix + '/production/'
    if (route.view === 'events' && route.operation === 'new') return root + 'events/new' +
      (route.recipeId && route.revision !== undefined ? '/recipes/' + route.recipeId + '/revisions/' + route.revision : '')
    if (route.view === 'events') return route.lotId ? root + 'lots/' + route.lotId : root + 'events' + (route.eventId ? '/' + route.eventId : '')
    return root + 'recipes' + (route.recipeId ? '/' + route.recipeId : '') +
      (route.operation ? '/' + route.operation : route.revision !== undefined ? '/revisions/' + route.revision : '')
  }
  if (route.kind === 'warranty-policy') return prefix + '/settings/warranty-policies' +
    (route.policyId ? '/' + route.policyId : '') + (route.operation ? '/' + route.operation : '')
  if (route.kind === 'section') return prefix + '/' + route.resource + '/' + route.id + '/' + route.section
  if (route.kind === 'barcode') return prefix + '/find/barcode/' + route.code + (route.create ? '/new' : '')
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
).exec(hash)
  if (completion) {
    const revision = completion[3] ? Number(completion[3]) : undefined
    if (revision !== undefined && revision > 2147483647) return null
    return { kind: 'production', groupId: completion[1]!, view: 'events', operation: 'new',
      ...(completion[2] && revision !== undefined ? { recipeId: completion[2], revision } : {}) }
  }
  const events = new RegExp('^#/groups/(' + uuid7 + ')/production/events(?:/(' + uuid7 + '))?$').exec(hash)
  if (events) return { kind: 'production', groupId: events[1]!, view: 'events', ...(events[2] ? { eventId: events[2] } : {}) }
  const producer = new RegExp('^#/groups/(' + uuid7 + ')/production/lots/(' + uuid7 + ')$').exec(hash)
  if (producer) return { kind: 'production', groupId: producer[1]!, view: 'events', lotId: producer[2]! }
  const warranty = warrantyPolicyPattern.exec(hash)
  if (warranty) return { kind: 'warranty-policy', groupId: warranty[1]!,
    ...(warranty[3] ? { policyId: warranty[3] } : {}),
    ...(warranty[2] === 'new' ? { operation: 'new' as const } : warranty[4] ? { operation: 'edit' as const } : {}) }
  const itemSection = itemSectionPattern.exec(hash)
  if (itemSection) return { kind: 'section', resource: 'items', groupId: itemSection[1]!, id: itemSection[2]!, section: itemSection[3] as Exclude<ItemSection, 'stock'> }
  const boxSection = boxSectionPattern.exec(hash)
  if (boxSection) return { kind: 'section', resource: 'boxes', groupId: boxSection[1]!, id: boxSection[2]!, section: 'activity' }
  const barcode = barcodePattern.exec(hash)
  if (barcode) return { kind: 'barcode', groupId: barcode[1]!, code: barcode[2]!,
    ...(barcode[3] ? { create: true as const } : {}) }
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
  if (route.kind === 'stock-view') {
    const params = new URLSearchParams()
    for (const key of ['purpose', 'expiry', 'expiresBy', 'q', 'barcode', 'containerId', 'itemId', 'page'] as const) {
      const value = route[key]
      if (value !== undefined) params.set(key, String(value))
    }
    const query = params.toString()
    return prefix + '/stock-view/' + route.view + (query ? '?' + query : '')
  }
  if (route.kind === 'production') {
    const root = prefix + '/production/'
    if (route.view === 'events') return route.lotId ? root + 'lots/' + route.lotId : root + 'events' + (route.eventId ? '/' + route.eventId : '')
    return root + 'recipes' + (route.recipeId ? '/' + route.recipeId : '') +
      (route.operation ? '/' + route.operation : route.revision !== undefined ? '/revisions/' + route.revision : '')
  }
  if (route.kind === 'warranty-policy') return prefix + '/settings/warranty-policies' +
    (route.policyId ? '/' + route.policyId : '') + (route.operation ? '/' + route.operation : '')
  if (route.kind === 'section') return prefix + '/' + route.resource + '/' + route.id + '/' + route.section
  if (route.kind === 'barcode') return prefix + '/find/barcode/' + route.code + (route.create ? '/new' : '')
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
