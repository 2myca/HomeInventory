import { describe, expect, it } from 'vitest'
import { locationTree } from './locationTree'
import type { LocalInventory } from './localApi'
const row = (id: string, parentId: string | null): LocalInventory['Location'] => ({ id, parentId, name: id, groupId: 'group', version: 1 })
describe('location hierarchy', () => {
  it('orders parents before children and identifies partial or cyclic paths', () => {
    const rows = locationTree([row('child', 'root'), row('root', null), row('orphan', 'missing'), row('a', 'b'), row('b', 'a')])
    expect(rows.map(r => r.location.id)).toEqual(['root', 'child', 'orphan', 'a', 'b'])
    expect(rows.map(r => r.depth)).toEqual([0, 1, 0, 0, 0])
    expect(rows.map(r => r.incomplete)).toEqual([false, false, true, true, true])
  })
})
