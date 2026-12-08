/** Local preview URLs use fragments so static hosting needs no rewrites.
 * A URL addresses a view only; never contains a session or authorizes access.
 */
export type Workspace = 'find' | 'pack' | 'locations' | 'items' | 'labels' | 'settings'
export type Resource = 'boxes' | 'locations' | 'items'
export type PlacementTask = 'place-box-first' | 'place-location-first'
export type LocalTaskRoute =
  | { kind: 'task'; action: 'pack-box'; groupId: string; id: string }
  | { kind: 'task'; action: PlacementTask; groupId: string }
export type LocalRoute =
  | { kind: 'workspace'; page: Workspace }
  | { kind: 'resource'; resource: Resource; groupId: string; id: string }
  | LocalTaskRoute

const uuid7 = '[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}'
const resourcePattern = new RegExp('^#/groups/(' + uuid7 + ')/(boxes|locations|items)/(' + uuid7 + ')

export function parseLocalRoute(hash: string): LocalRoute | null {
  if (!hash) return { kind: 'workspace', page: 'find' }
  if (/\s/.test(hash)) return null
  const workspace = /^#\/(find|pack|locations|items|labels|settings)$/.exec(hash)
  if (workspace) return { kind: 'workspace', page: workspace[1] as Workspace }
  const packing = packingPattern.exec(hash)
  if (packing) return { kind: 'task', action: 'pack-box', groupId: packing[1]!, id: packing[2]! }
  const placement = placementPattern.exec(hash)
  if (placement) return { kind: 'task', action: placement[2] as PlacementTask, groupId: placement[1]! }
  const resource = resourcePattern.exec(hash)
  if (resource) return { kind: 'resource', groupId: resource[1]!, resource: resource[2] as Resource, id: resource[3]! }
  return null
}

export function localRouteHash(route: LocalRoute): string {
  if (route.kind === 'workspace') return '#/' + route.page
  const prefix = '#/groups/' + route.groupId
  if (route.kind === 'resource') return prefix + '/' + route.resource + '/' + route.id
  return route.action === 'pack-box' ? prefix + '/boxes/' + route.id + '/pack'
    : prefix + '/locations/' + route.action
}
)
const packingPattern = new RegExp('^#/groups/(' + uuid7 + ')/boxes/(' + uuid7 + ')/pack

export function parseLocalRoute(hash: string): LocalRoute | null {
  if (!hash) return { kind: 'workspace', page: 'find' }
  if (/\s/.test(hash)) return null
  const workspace = /^#\/(find|pack|locations|items|labels|settings)$/.exec(hash)
  if (workspace) return { kind: 'workspace', page: workspace[1] as Workspace }
  const resource = resourcePattern.exec(hash)
  if (resource) return { kind: 'resource', groupId: resource[1]!, resource: resource[2] as Resource, id: resource[3]! }
  return null
}

export function localRouteHash(route: LocalRoute): string {
  return route.kind === 'workspace' ? '#/' + route.page
    : '#/groups/' + route.groupId + '/' + route.resource + '/' + route.id
}
)
const placementPattern = new RegExp('^#/groups/(' + uuid7 + ')/locations/(place-box-first|place-location-first)

export function parseLocalRoute(hash: string): LocalRoute | null {
  if (!hash) return { kind: 'workspace', page: 'find' }
  if (/\s/.test(hash)) return null
  const workspace = /^#\/(find|pack|locations|items|labels|settings)$/.exec(hash)
  if (workspace) return { kind: 'workspace', page: workspace[1] as Workspace }
  const resource = resourcePattern.exec(hash)
  if (resource) return { kind: 'resource', groupId: resource[1]!, resource: resource[2] as Resource, id: resource[3]! }
  return null
}

export function localRouteHash(route: LocalRoute): string {
  return route.kind === 'workspace' ? '#/' + route.page
    : '#/groups/' + route.groupId + '/' + route.resource + '/' + route.id
}
)

export function parseLocalRoute(hash: string): LocalRoute | null {
  if (!hash) return { kind: 'workspace', page: 'find' }
  if (/\s/.test(hash)) return null
  const workspace = /^#\/(find|pack|locations|items|labels|settings)$/.exec(hash)
  if (workspace) return { kind: 'workspace', page: workspace[1] as Workspace }
  const resource = resourcePattern.exec(hash)
  if (resource) return { kind: 'resource', groupId: resource[1]!, resource: resource[2] as Resource, id: resource[3]! }
  return null
}

export function localRouteHash(route: LocalRoute): string {
  return route.kind === 'workspace' ? '#/' + route.page
    : '#/groups/' + route.groupId + '/' + route.resource + '/' + route.id
}
