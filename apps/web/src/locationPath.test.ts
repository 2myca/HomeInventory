import { describe, expect, it } from 'vitest'
import { locationPath } from './locationPath'
import type { LocalInventory } from './localApi'

const root: LocalInventory['Location'] = { id: 'root', groupId: 'fixture', version: 1, name: 'Garage', parentId: null }
const child: LocalInventory['Location'] = { ...root, id: 'child', name: 'Shelf', parentId: root.id }
describe('location paths', () => {
  it('distinguishes same-named shelves in different rooms', () => {
    const other = { ...root, id: 'other', name: 'Basement' }
    const second = { ...child, id: 'second', parentId: other.id }
    expect(locationPath(child.id, [root, child, other, second])).toBe('Garage / Shelf')
    expect(locationPath(second.id, [root, child, other, second])).toBe('Basement / Shelf')
  })
  it('reports missing parents and malformed cycles without inventing a root', () => {
    expect(locationPath(child.id, [child])).toBe('Location name unavailable / Shelf')
    expect(locationPath(root.id, [{ ...root, parentId: child.id }, child])).toContain('Hierarchy unavailable')
  })
})
