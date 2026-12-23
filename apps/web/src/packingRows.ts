/** Packing screen presentation rules (Phase 3a-1). Pure functions only:
 * the tapped row decides the write, never a hidden default (#190). */
import type { LocalInventory } from './localApi'
import type { LocalInventory as V2 } from './generated/candidate-local-api'
import { addQuantities, type CanonicalQuantity } from './quantity'
import { locationPath } from './locationPath'
import { packingAmountText, positivePackingAmount, type PackingAmount, type PackingItem, type PackingMatch } from './packingQuantity'

type Location = LocalInventory['Location']
export type GroupedAmount = number | V2['TotalQuantity']
export type ContentGroup = { itemId: string; item: PackingItem; quantity: GroupedAmount; placements: number; sources: PackingMatch[] }

function total(amount: CanonicalQuantity): V2['TotalQuantity'] {
  return addQuantities(amount, amount.unit === 'count' ? { amount: '0', unit: 'count' } : { amount: '0.000000', unit: amount.unit })
}

/** One row per catalogue item: quantities of that item's placements in this
 * box are summed (lantern ×5 + ×1 → ×6). Zero and foreign rows are skipped. */
export function groupBoxContents(rows: readonly PackingMatch[], boxId: string): ContentGroup[] {
  const groups = new Map<string, ContentGroup>()
  const seen = new Set<string>()
  for (const row of rows) {
    const amount = row.placement.quantity
    if (row.placement.containerId !== boxId || row.placement.itemId !== row.item.id ||
        seen.has(row.placement.id) || !positivePackingAmount(amount)) continue
    seen.add(row.placement.id)
    const existing = groups.get(row.item.id)
    if (!existing) {
      groups.set(row.item.id, { itemId: row.item.id, item: row.item, placements: 1, sources: [row],
        quantity: typeof amount === 'number' ? amount : total(amount) })
      continue
    }
    const current = existing.quantity
    if (typeof current === 'number' && typeof amount === 'number') existing.quantity = current + amount
    else if (typeof current !== 'number' && typeof amount !== 'number') existing.quantity = addQuantities(current, amount)
    else throw new Error('Mixed quantity contracts in one box.')
    existing.placements += 1
    existing.sources.push(row)
  }
  return [...groups.values()].sort((a, b) => a.item.name.localeCompare(b.item.name) || a.itemId.localeCompare(b.itemId))
}

/** Stable identity of what the box shows; used to spot someone else's change. */
export function contentsSignature(groups: readonly ContentGroup[]): string {
  return groups.map(group => group.itemId + '=' + (typeof group.quantity === 'number'
    ? group.quantity : group.quantity.amount + group.quantity.unit)).join('|')
}

/** True when the location is the area itself or one of its descendants. */
export function withinArea(locationId: string | null | undefined, areaId: string | null | undefined, locations: readonly Location[]): boolean {
  if (!locationId || !areaId) return false
  const byId = new Map(locations.map(location => [location.id, location]))
  const visited = new Set<string>()
  let current: string | null | undefined = locationId
  while (current && !visited.has(current)) {
    if (current === areaId) return true
    visited.add(current)
    current = byId.get(current)?.parentId
  }
  return false
}

export function placeText(match: PackingMatch, locations: readonly Location[]): string {
  const path = match.effectiveLocationId ? locationPath(match.effectiveLocationId, [...locations]) : 'Location not recorded'
  return match.container
    ? 'Box ' + match.container.number + (match.container.label ? ' · ' + match.container.label : '') + ' · ' + path
    : path
}

export function keyDetails(match: PackingMatch): string {
  return [match.item.category, match.placement.locationNote].filter(Boolean).join(' · ')
}

export function stockLabel(match: PackingMatch, locations: readonly Location[]): string {
  return [match.item.name, keyDetails(match), placeText(match, locations)].filter(Boolean).join(' · ') +
    ' (' + packingAmountText(match.placement.quantity) + ')'
}

export type CaptureRow =
  | { kind: 'stock'; id: string; match: PackingMatch; label: string; inArea: boolean }
  | { kind: 'type'; id: string; item: PackingItem; label: string }
  | { kind: 'new'; id: 'new'; name: string; label: string }

/** Rows for "What is it?", in this order: stock rows (area first), one
 * "add another" row per catalogue item, then always "+ New item: …". */
export function buildCaptureRows(input: {
  stock: readonly PackingMatch[]; types: readonly PackingItem[]; typed: string
  activeBoxId: string; areaId: string | null; locations: readonly Location[]
}): CaptureRow[] {
  const seen = new Set<string>()
  const stock: { row: Extract<CaptureRow, { kind: 'stock' }>; index: number }[] = []
  for (const [index, match] of input.stock.entries()) {
    if (match.placement.containerId === input.activeBoxId || match.placement.itemId !== match.item.id ||
        !positivePackingAmount(match.placement.quantity) || seen.has(match.placement.id)) continue
    seen.add(match.placement.id)
    stock.push({ index, row: { kind: 'stock', id: 'stock:' + match.placement.id, match,
      label: stockLabel(match, input.locations), inArea: withinArea(match.effectiveLocationId, input.areaId, input.locations) } })
  }
  stock.sort((a, b) => Number(b.row.inArea) - Number(a.row.inArea) || a.index - b.index)
  const types = new Map<string, Extract<CaptureRow, { kind: 'type' }>>()
  for (const item of input.types) {
    if (!types.has(item.id)) types.set(item.id, { kind: 'type', id: 'type:' + item.id, item, label: item.name + ' · add another' })
  }
  const rows: CaptureRow[] = [...stock.map(entry => entry.row), ...types.values()]
  const name = input.typed.trim()
  if (name) rows.push({ kind: 'new', id: 'new', name, label: '+ New item: ' + name })
  return rows
}

export type CaptureStart = 'add' | 'scan'
export type CaptureSaved = { kind: 'acquire' | 'transfer'; item: PackingItem; amount: PackingAmount; photo: string | null; created: boolean; boxId: string; wasClosed: boolean }
export type RowSaved = { label: string; kind: 'transfer' | 'transfer_out'; itemId: string; amount: PackingAmount; historyBoxId: string; rememberArea?: string; reopenedBoxNumber?: number }

export type CaptureWrite = 'transfer' | 'acquire' | 'create-acquire'
export function rowWrite(row: CaptureRow): CaptureWrite {
  return row.kind === 'stock' ? 'transfer' : row.kind === 'type' ? 'acquire' : 'create-acquire'
}

export function rowEffect(row: CaptureRow): string {
  return row.kind === 'stock' ? 'Moves it from there into this box'
    : row.kind === 'type' ? 'Adds a new one to this box' : 'Creates the item, then adds it to this box'
}

/** A stock row can move at most what that placement holds. */
export function stockMaximum(row: CaptureRow): PackingAmount | null {
  return row.kind === 'stock' ? row.match.placement.quantity : null
}
