/** Narrow shared component boundary, never adapt v2 amounts to numeric v1. */
import type { createLocalApi, LocalInventory as V1 } from './localApi'
import type { createCandidateV2Api, LocalInventory as V2 } from './generated/candidate-local-api'
import { entryUnits, formatQuantity, parseQuantityEntry, type CanonicalQuantity, type QuantityBasis } from './quantity'

type Legacy = ReturnType<ReturnType<typeof createLocalApi>['forSession']>
type Candidate = ReturnType<ReturnType<typeof createCandidateV2Api>['forSession']>
type PackingMethods = 'groupId' | 'catalogue' | 'catalogueByBarcode' | 'containerStock' |
  'itemPlacements' | 'resolveLabel' | 'packingAdditions' | 'undoPackingAddition' |
  'createCatalogueItem' | 'pack' | 'transfer' | 'mediaImage' | 'mediaGallery' | 'changeMedia' | 'mediaLibrary'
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
  return typeof amount === 'number' || amount.unit === 'count'
    ? packingAmountText(amount) + ' × ' + name : packingAmountText(amount) + ' · ' + name
}
