/** Local preview URLs use fragments so static hosting needs no rewrites.
 * A URL addresses a view only; never contains a session or authorizes access.
 */
export type Workspace = 'find' | 'pack' | 'locations' | 'items' | 'labels' | 'settings'
export type Resource = 'boxes' | 'locations' | 'items'
export type LocalRoute =
  | { kind: 'workspace'; page: Workspace }
  | { kind: 'resource'; resource: Resource; groupId: string; id: string }

const uuid7 = '[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}'
const resourcePattern = new RegExp('^#/groups/(' + uuid7 + ')/(boxes|locations|items)/(' + uuid7 + ')$')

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
