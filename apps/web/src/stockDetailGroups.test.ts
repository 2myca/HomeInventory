import { describe, expect, it } from 'vitest'
import { groupRows, detailPatch, unitRows } from './stockDetailGroups'
import type { LocalInventory as V1 } from './localApi'
const item = { id: 'type', groupId: 'group', name: 'Cable', version: 1 }
const group = { key: 'group-key', label: "Cable (3', White, Braided)", quantity: 4,
  byPurpose: { household: 3, sale: 1, unassigned: 0 } }
function row(id: string, quantity: number): V1['SearchMatch'] {
  return { item, placement: { id, groupId: 'group', itemId: item.id, version: 1, quantity,
    containerId: null, locationId: null, locationNote: null, notes: null },
    effectiveLocationId: null, purpose: 'household', displayGroup: group, purchaseStore: 'Shop', details: [] }
}
describe('stock detail groups', () => {
  it('uses the server identity and label, preserving used-up segments', () => {
    const rows = groupRows([row('a', 3), row('b', 1), row('c', 0)])
    expect(rows.map(r => r.placement.id)).toEqual(['a', 'c'])
    expect(rows[0]?.displayGroup?.label).toBe("Cable (3', White, Braided)")
  })
  it('indexes real segments by unit without allocating an unbounded list', () => {
    expect(unitRows([{ placementId: 'a', quantity: 3, purpose: null },
      { placementId: 'b', quantity: 1000000, purpose: 'sale' }], 4).map(v => [v.member.placementId, v.number]))
      .toEqual([['a', 1], ['a', 2], ['a', 3], ['b', 4]])
  })
  it('sends only changed values including explicit clears, never untouched mixed fields', () => {
    expect(detailPatch(row('a', 3), { details: [{ definitionId: 'empty', value: null }], purchaseStore: 'Shop' })).toEqual({})
    expect(detailPatch(row('a', 3), { purchaseStore: null, purchasedOn: '2026-01-01' }))
      .toEqual({ purchaseStore: null, purchasedOn: '2026-01-01' })
  })
})
