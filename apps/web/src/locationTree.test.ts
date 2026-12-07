import { describe, expect, it } from 'vitest'
import { locationTree } from './locationTree'
import type { LocalInventory } from './localApi'
const row = (id: string, parentId: string | null): LocalInventory['Location'] => ({ id, parentId, name: id, groupId: 'group', version: 1 })
describe('location hierarchy', () => {
  it('does not treat an omitted parent as an explicit root', () => {
    const omitted = { ...row('unknown', null), parentId: undefined }
    const result = locationTree([omitted, row('root', null)])
    expect(result.map(r => [r.location.id, r.incomplete])).toEqual([['root', false], ['unknown', true]])
  })
  it('orders parents before children and identifies partial or cyclic paths', () => {
    const rows = locationTree([row('child', 'root'), row('root', null), row('orphan', 'missing'), row('a', 'b'), row('b', 'a')])
    expect(rows.map(r => r.location.id)).toEqual(['root', 'child', 'orphan', 'a', 'b'])
    expect(rows.map(r => r.depth)).toEqual([0, 1, 0, 0, 0])
    expect(rows.map(r => r.incomplete)).toEqual([false, false, true, true, true])
  })
})
