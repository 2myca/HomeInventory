import { describe, expect, it } from 'vitest'
import type { LocalInventory } from './localApi'
import type { LocalInventory as V2 } from './generated/candidate-local-api'
import { buildCaptureRows, contentsSignature, groupBoxContents, rowWrite, stockMaximum, withinArea } from './packingRows'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const group = id(2)
const box: LocalInventory['Container'] = { id: id(3), groupId: group, number: 43, version: 1, label: 'Linen', description: null,
  locationId: id(30), moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null, storedFor: null, qrStatus: null, contentsStatus: null }
const other = { ...box, id: id(4), number: 12, label: 'Garage tote' }
const house: LocalInventory['Location'] = { id: id(30), groupId: group, version: 1, name: 'House', parentId: null }
const hall: LocalInventory['Location'] = { id: id(31), groupId: group, version: 1, name: 'Hall closet', parentId: house.id }
const shelf: LocalInventory['Location'] = { id: id(32), groupId: group, version: 1, name: 'Top shelf', parentId: hall.id }
const garage: LocalInventory['Location'] = { id: id(33), groupId: group, version: 1, name: 'Garage', parentId: null }
const locations = [house, hall, shelf, garage]
const lantern: LocalInventory['CatalogueItem'] = { id: id(5), groupId: group, version: 1, name: 'Lantern', upc: null, category: 'Camping' }
const blanket: LocalInventory['CatalogueItem'] = { id: id(6), groupId: group, version: 1, name: 'Wool blanket', upc: null, category: null }
let next = 100
function match(item: LocalInventory['CatalogueItem'], quantity: number, where: { container?: LocalInventory['Container']; location?: string }, note: string | null = null): LocalInventory['SearchMatch'] {
  return { item, container: where.container ?? null, effectiveLocationId: where.container ? where.container.locationId : where.location ?? null,
    placement: { id: id(next++), groupId: group, version: 3, itemId: item.id, containerId: where.container?.id ?? null,
      locationId: where.container ? null : where.location ?? null, locationNote: note, quantity, notes: null } }
}

describe('box contents grouping', () => {
  it('sums every placement of the same item in the box: lantern ×5 + ×1 → ×6', () => {
    const groups = groupBoxContents([match(lantern, 5, { container: box }), match(blanket, 2, { container: box }), match(lantern, 1, { container: box })], box.id)
    expect(groups.map(row => [row.item.name, row.quantity, row.placements])).toEqual([['Lantern', 6, 2], ['Wool blanket', 2, 1]])
  })
  it('skips zero quantities, other boxes and duplicate placement rows', () => {
    const packed = match(lantern, 2, { container: box })
    const groups = groupBoxContents([packed, packed, match(lantern, 0, { container: box }), match(lantern, 9, { container: other }),
      match(blanket, 4, { location: hall.id })], box.id)
    expect(groups).toHaveLength(1)
    expect(groups[0]!.quantity).toBe(2)
  })
  it('adds canonical measured amounts exactly without Number coercion', () => {
    const flour: V2['CatalogueItem'] = { id: id(7), groupId: group, version: 1, name: 'Flour', upc: null, category: null, quantityUnit: 'g' }
    const row = (amount: string, n: number): V2['SearchMatch'] => ({ item: flour, container: box, effectiveLocationId: box.locationId,
      placement: { id: id(n), groupId: group, version: 1, itemId: flour.id, containerId: box.id, locationId: null, locationNote: null, quantity: { amount, unit: 'g' }, notes: null } })
    const groups = groupBoxContents([row('0.100000', 70), row('999999999999.900001', 71)], box.id)
    expect(groups[0]!.quantity).toEqual({ amount: '1000000000000.000001', unit: 'g' })
  })
  it('changes the signature when someone else changes a quantity', () => {
    const before = contentsSignature(groupBoxContents([match(lantern, 5, { container: box })], box.id))
    const after = contentsSignature(groupBoxContents([match(lantern, 4, { container: box })], box.id))
    expect(before).not.toBe(after)
  })
})

describe('quick capture result rows', () => {
  const hallStock = match(blanket, 4, { location: hall.id }, 'blue')
  const shelfStock = match(blanket, 1, { location: shelf.id })
  const garageStock = match(blanket, 2, { container: other })
  const inActive = match(blanket, 3, { container: box })
  const empty = match(blanket, 0, { location: garage.id })

  it('lists stock rows, then one "add another" row per type, then "+ New item" last', () => {
    const rows = buildCaptureRows({ stock: [garageStock, hallStock], types: [blanket], typed: 'wool', activeBoxId: box.id, areaId: null, locations })
    expect(rows.map(row => row.kind)).toEqual(['stock', 'stock', 'type', 'new'])
    expect(rows[0]!.label).toBe('Wool blanket · Box 12 · Garage tote · House (2)')
    expect(rows[1]!.label).toBe('Wool blanket · blue · House / Hall closet (4)')
    expect(rows[2]!.label).toBe('Wool blanket · add another')
    expect(rows[3]!.label).toBe('+ New item: wool')
  })
  it('excludes the active box and zero quantities from stock rows', () => {
    const rows = buildCaptureRows({ stock: [inActive, empty, hallStock], types: [], typed: '', activeBoxId: box.id, areaId: null, locations })
    expect(rows.map(row => row.id)).toEqual(['stock:' + hallStock.placement.id])
  })
  it('offers no "+ New item" row until something is typed', () => {
    expect(buildCaptureRows({ stock: [], types: [blanket], typed: '  ', activeBoxId: box.id, areaId: null, locations }).map(row => row.kind)).toEqual(['type'])
  })
  it('the area only orders stock rows (area and its descendants first); the set of rows and their writes never change', () => {
    const input = { stock: [garageStock, shelfStock, hallStock], types: [blanket], typed: 'blanket', activeBoxId: box.id, locations }
    const without = buildCaptureRows({ ...input, areaId: null })
    const within = buildCaptureRows({ ...input, areaId: hall.id })
    expect(within.map(row => row.id)).toEqual(['stock:' + shelfStock.placement.id, 'stock:' + hallStock.placement.id, 'stock:' + garageStock.placement.id, 'type:' + blanket.id, 'new'])
    expect([...within.map(row => row.id)].sort()).toEqual([...without.map(row => row.id)].sort())
    for (const row of within) expect(rowWrite(row)).toBe(rowWrite(without.find(entry => entry.id === row.id)!))
    expect(withinArea(shelf.id, hall.id, locations)).toBe(true)
    expect(withinArea(garage.id, hall.id, locations)).toBe(false)
  })
  it('maps each row kind to its explicit write and limits a stock row to that placement', () => {
    const rows = buildCaptureRows({ stock: [hallStock], types: [blanket], typed: 'Throw', activeBoxId: box.id, areaId: null, locations })
    expect(rows.map(rowWrite)).toEqual(['transfer', 'acquire', 'create-acquire'])
    expect(rows.map(stockMaximum)).toEqual([4, null, null])
  })
})
