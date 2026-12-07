import type { LocalInventory } from './localApi'
type Location = LocalInventory['Location']
export function locationTree(locations: Location[]) {
  const unique = new Map(locations.map(row => [row.id, row]))
  const children = new Map<string | null | undefined, Location[]>()
  for (const row of unique.values()) {
    const siblings = children.get(row.parentId) ?? []
    siblings.push(row)
    children.set(row.parentId, siblings)
  }
  const result: { location: Location; depth: number; incomplete: boolean }[] = []
  const seen = new Set<string>()
  const stack = (children.get(null) ?? []).slice().reverse().map(location => ({ location, depth: 0 }))
  while (stack.length) {
    const current = stack.pop()!
    if (seen.has(current.location.id)) continue
    seen.add(current.location.id)
    result.push({ ...current, incomplete: false })
    for (const location of (children.get(current.location.id) ?? []).slice().reverse()) {
      stack.push({ location, depth: current.depth + 1 })
    }
  }
  for (const location of unique.values()) {
    if (!seen.has(location.id)) result.push({ location, depth: 0, incomplete: true })
  }
  return result
}
