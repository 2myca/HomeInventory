import type { LocalInventory } from './localApi'

/** A physical location may have the same name under different parents.
 * Do not infer a root when a parent is unavailable in a partial lookup.
 * Guard malformed legacy cycles instead of looping indefinitely.
 */
export function locationPath(id: string, locations: LocalInventory['Location'][]): string {
  const byId = new Map(locations.map(location => [location.id, location]))
  const names: string[] = []
  const visited = new Set<string>()
  let current: string | null | undefined = id
  while (current) {
    if (visited.has(current)) { names.unshift('Hierarchy unavailable'); break }
    visited.add(current)
    const location = byId.get(current)
    if (!location) { names.unshift('Location name unavailable'); break }
    names.unshift(location.name)
    current = location.parentId
  }
  return names.join(' / ')
}
