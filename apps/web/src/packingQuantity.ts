/** Narrow shared component boundary, never adapt v2 amounts to numeric v1. */
import type { createLocalApi, LocalInventory as V1 } from './localApi'
import type { createCandidateV2Api, LocalInventory as V2 } from './generated/candidate-local-api'
import { entryUnits, formatQuantity, parseQuantityEntry, compareQuantities, type CanonicalQuantity, type QuantityBasis } from './quantity'

export type LegacyInventoryClient = ReturnType<ReturnType<typeof createLocalApi>['forSession']>
export type CandidateInventoryClient = ReturnType<ReturnType<typeof createCandidateV2Api>['forSession']>
export type InventoryClient = LegacyInventoryClient | CandidateInventoryClient
type Legacy = LegacyInventoryClient
type Candidate = CandidateInventoryClient
type PackingMethods = 'groupId' | 'catalogue' | 'catalogueByBarcode' | 'lookUpBarcode' | 'containerStock' |
  'itemPlacements' | 'resolveLabel' | 'packingAdditions' | 'undoPackingAddition' |
  'createCatalogueItem' | 'pack' | 'transfer' | 'mediaImage' | 'mediaGallery' | 'changeMedia' | 'mediaLibrary' | 'search' | 'containers' | 'container' | 'packingSession' | 'openPackingSessionBox' | 'setPackingSessionActiveBox' |
  'setPackingSessionArea' | 'closePackingSessionBox' | 'reopenPackingSessionBox' | 'finishPackingSession' |
  'containerPackingState' | 'containerPackingStates' | 'createContainer' | 'updateContainer' | 'locations' | 'createLocation'
export type PackingClient = Pick<Legacy, PackingMethods> | Pick<Candidate, PackingMethods | 'quantityContract'>
export type CatalogueCreateClient = Pick<Legacy, 'groupId' | 'createCatalogueItem'> |
  Pick<Candidate, 'groupId' | 'createCatalogueItem' | 'quantityContract'>
export type PackingItem = V1['CatalogueItem'] | V2['CatalogueItem']
export type PackingMatch = V1['SearchMatch'] | V2['SearchMatch']
export type PackingHistory = V1['PackingAddition'] | V2['PackingAddition']
export type PackingAmount = number | CanonicalQuantity

export function isCandidate<T extends CatalogueCreateClient>(client: T): client is Extract<T, { quantityContract: 2 }> {
  return 'quantityContract' in client && client.quantityContract === 2
}

export function catalogueBasis(item: PackingItem): QuantityBasis {
  if (!('quantityUnit' in item) || !Object.hasOwn(entryUnits, item.quantityUnit))
    throw new Error('Catalogue measurement basis unavailable.')
  return item.quantityUnit
}

export function assertPackingItem(item: PackingItem, candidate: boolean) {
  if (candidate) catalogueBasis(item)
  else if ('quantityUnit' in item) throw new Error('Unexpected quantity contract.')
}

export function assertPackingMatch(match: PackingMatch, candidate: boolean) {
  assertPackingItem(match.item, candidate)
  const amount = match.placement.quantity
  if (candidate) {
    if (typeof amount === 'number' || amount.unit !== catalogueBasis(match.item))
      throw new Error('Stock quantity basis does not match catalogue.')
    formatQuantity(amount)
  } else if (typeof amount !== 'number' || !Number.isSafeInteger(amount) || amount < 0)
    throw new Error('Unexpected counted quantity.')
}

export function positivePackingAmount(amount: PackingAmount): boolean {
  if (typeof amount === 'number') return Number.isSafeInteger(amount) && amount > 0
  try { parseQuantityEntry(amount.amount, amount.unit, amount.unit); return true }
  catch { return false }
}

export function packingAmountText(amount: PackingAmount) {
  return typeof amount === 'number' ? String(amount) : formatQuantity(amount)
}

export function packingItemText(amount: PackingAmount, name: string) {
  return name + ' ' + stockQuantitySuffix(amount)
}


/** Contract-specific row validation, with no object identity or Number
 * comparisons for canonical amounts. Aggregates have their own wider bound. */
export type ItemInformation = V1['ItemInformation'] | V2['ItemInformation']
export type StockDetails = V1['StockDetailsState'] | V2['StockDetailsState']
export function quantityText(amount: number | V2['TotalQuantity'], aggregate = false): string {
  return typeof amount === 'number' ? amount.toLocaleString() : formatQuantity(amount, amount.unit, aggregate)
}
export function stockQuantityText(amount: number | V2['TotalQuantity'], aggregate = false): string {
  return (typeof amount === 'number' || amount.unit === 'count' ? '×' : '') + quantityText(amount, aggregate)
}
/** Quantity alongside an item name; standalone amounts do not need a dot. */
export function stockQuantitySuffix(amount: number | V2['TotalQuantity'], aggregate = false): string {
  return (typeof amount === 'number' || amount.unit === 'count' ? '' : '· ') + stockQuantityText(amount, aggregate)
}
export function sameQuantity(a: PackingAmount, b: PackingAmount): boolean {
  if (typeof a === 'number' || typeof b === 'number') return typeof a === 'number' && typeof b === 'number' && a === b
  try { return compareQuantities(a, b) === 0 }
  catch { return false }
}
/** Individual records are count-only, including when v2 represents one as an object. */
export function eligibleAssetCount(amount: PackingAmount, candidate: boolean): boolean {
  return (candidate ? typeof amount !== 'number' : typeof amount === 'number') &&
    isCounted(amount) && positivePackingAmount(amount)
}
export function countedOne(amount: PackingAmount): boolean {
  return typeof amount === 'number' ? amount === 1 : amount.unit === 'count' && amount.amount === '1'
}
export function countedMultiple(amount: PackingAmount): boolean {
  return typeof amount === 'number' ? amount > 1 : amount.unit === 'count' && positivePackingAmount(amount) && !countedOne(amount)
}
export function isCounted(amount: PackingAmount): boolean {
  return typeof amount === 'number' || amount.unit === 'count'
}
export function assertItemInformation(info: ItemInformation, candidate: boolean) {
  assertPackingItem(info.item, candidate)
  const amount = info.recordedQuantity
  if (candidate) {
    if (typeof amount === 'number' || amount.unit !== catalogueBasis(info.item)) throw new Error('Unexpected total basis')
    quantityText(amount, true)
  } else if (typeof amount !== 'number' || !Number.isSafeInteger(amount) || amount < 0) {
    throw new Error('Unexpected counted total')
  }
}
export function legacyMatch(row: PackingMatch | null): V1['SearchMatch'] | null {
  if (row && typeof row.placement.quantity === 'number' && !('quantityUnit' in row.item)) return row as V1['SearchMatch']
  return null
}
