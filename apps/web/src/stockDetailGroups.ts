import { detailUnitText } from './unitText'
import type { LocalInventory as V1 } from './localApi'
import type { LocalInventory as V2 } from './generated/candidate-local-api'
import { assertPackingMatch, isCandidate, isCounted, positivePackingAmount, quantityText, sameQuantity,
  type InventoryClient, type PackingMatch, type PackingAmount } from './packingQuantity'
import { addQuantities } from './quantity'

export type Group = V1['DisplayGroup'] | V2['DisplayGroup']
export type Member = Omit<V1['GroupMember'], 'quantity' | 'version'> & {
  quantity: V1['GroupMember']['quantity'] | V2['GroupMember']['quantity']; version?: V1['GroupMember']['version']
}
export type Exact = V1['SegmentInformation'] | V2['SegmentInformation']
export type Change = Omit<V1['SetSegmentDetails'], 'quantity'>
export type Value = V1['SegmentDetailInput']['value']
export const memberPageSize = 50

// A page is still a page of segments. The server's opaque group key is used
// only to collapse repetition on that page, not as a route or record identity.
export function groupRows(rows: PackingMatch[]): PackingMatch[] {
  const seen = new Set<string>()
  return rows.filter(row => {
    const key = positivePackingAmount(row.placement.quantity) && row.displayGroup?.key
    if (!key) return true
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}
/** Format only recorded numeric splitting details, never arbitrary item names
 * or label text. If the structured details don't reproduce the server label,
 * retain that label rather than guessing at its contents. */
export function displayGroupLabel(row: PackingMatch): string {
  const label = row.displayGroup?.label ?? row.item.name
  const details = (row.details ?? []).filter(detail => detail.splitsDisplay && !detail.archived &&
    !(detail.kind === 'yes_no' && detail.value === false))
  const makeLabel = (format: (detail: typeof details[number]) => string) => {
    const shown = details.map(detail => detail.kind === 'yes_no' ? detail.label : format(detail))
    return row.item.name + (shown.length ? ' (' + shown.join(', ') + ')' : '')
  }
  return makeLabel(detail => detail.display) === label ? makeLabel(detailUnitText) : label
}
export function countAmount(amount: PackingAmount): number {
  if (!isCounted(amount)) throw new Error('Not counted stock')
  const n = typeof amount === 'number' ? amount : Number(amount.amount)
  if (!Number.isSafeInteger(n) || n < 0) throw new Error('Count outside supported range')
  return n
}
export function unitRows(members: Member[], limit: number) {
  const result: { member: Member; number: number }[] = []
  for (const member of members) {
    const count = countAmount(member.quantity)
    for (let i = 0; i < count && result.length < limit; i++)
      result.push({ member, number: result.length + 1 })
    if (result.length >= limit) break
  }
  return result
}
export function valueOf(row: PackingMatch, id: string): Value {
  return row.details?.find(detail => detail.definitionId === id)?.value ?? null
}
export function equalValue(a: Value, b: Value): boolean {
  return Array.isArray(a) && Array.isArray(b)
    ? JSON.stringify([...a].sort()) === JSON.stringify([...b].sort()) : a === b
}
export function detailPatch(row: PackingMatch, change: Change): Change {
  const patch: Change = {}
  const details = change.details?.filter(detail => !equalValue(valueOf(row, detail.definitionId), detail.value))
  if (details?.length) patch.details = details
  if (change.purchasedOn !== undefined && change.purchasedOn !== (row.purchasedOn ?? null)) patch.purchasedOn = change.purchasedOn
  if (change.purchaseStore !== undefined && change.purchaseStore !== (row.purchaseStore ?? null)) patch.purchaseStore = change.purchaseStore
  return patch
}

// The OpenAPI request requires at least one named change. Preserve that
// requirement in the generated union instead of asserting a looser type.
export function nonemptyChange(change: Change) {
  if (change.details?.length) return { ...change, details: change.details }
  if (change.purchasedOn !== undefined) return { ...change, purchasedOn: change.purchasedOn }
  if (change.purchaseStore !== undefined) return { ...change, purchaseStore: change.purchaseStore }
  throw new Error('No detail changes')
}
export class GroupChanged extends Error {}
function requireCurrent(test: unknown): asserts test {
  if (!test) throw new GroupChanged('Stock group changed')
}
function sameTotal(a: PackingAmount, b: PackingAmount) {
  return typeof a === 'number' || typeof b === 'number' ? a === b : a.unit === b.unit && a.amount === b.amount
}
export function sameGroup(a: Group | undefined, b: Group | undefined) {
  return !!a && !!b && a.key === b.key && a.label === b.label && sameTotal(a.quantity, b.quantity) &&
    sameTotal(a.byPurpose.household, b.byPurpose.household) && sameTotal(a.byPurpose.sale, b.byPurpose.sale) &&
    sameTotal(a.byPurpose.unassigned, b.byPurpose.unassigned)
}
export function validateMember(member: Member, anchor: PackingMatch) {
  requireCurrent(member.placementId && positivePackingAmount(member.quantity) &&
    [null, 'sale', 'household'].includes(member.purpose) &&
    (typeof member.quantity === 'number' ? typeof anchor.placement.quantity === 'number'
      : typeof anchor.placement.quantity !== 'number' && member.quantity.unit === anchor.placement.quantity.unit))
  if (member.version !== undefined) requireCurrent(Number.isInteger(member.version) && member.version > 0)
}
export function validateExact(row: Exact, anchor: PackingMatch, member: Member, inventory: InventoryClient) {
  assertPackingMatch(row, isCandidate(inventory))
  requireCurrent(row.placement.id === member.placementId &&
    row.placement.groupId === inventory.groupId && row.item.groupId === inventory.groupId &&
    row.item.id === anchor.item.id && row.placement.itemId === anchor.item.id &&
    row.placement.containerId === anchor.placement.containerId && row.effectiveLocationId === anchor.effectiveLocationId &&
    (row.container ? row.container.groupId === inventory.groupId && row.container.id === row.placement.containerId : !row.placement.containerId) &&
    sameQuantity(member.quantity, row.placement.quantity) && row.purpose === member.purpose &&
    (member.version === undefined || member.version === row.placement.version) &&
    sameGroup(anchor.displayGroup, row.displayGroup) && Array.isArray(row.details))
}
export async function exactAnchor(anchor: PackingMatch, inventory: InventoryClient): Promise<Exact> {
  const { data } = await inventory.placementInformation(anchor.placement.id)
  validateExact(data, anchor, { placementId: anchor.placement.id, quantity: anchor.placement.quantity,
    purpose: anchor.purpose ?? null, version: anchor.placement.version }, inventory)
  return data
}
export function initialMembers(exact: Exact): Member[] {
  const group = exact.displayGroup
  requireCurrent(group && group.members.length === Math.min(memberPageSize, group.memberCount) &&
    group.membersTruncated === (group.memberCount > group.members.length))
  const members = group.members
  checkMembers(members, exact)
  return members
}
function checkMembers(members: Member[], anchor: PackingMatch) {
  let previous = ''
  for (const member of members) {
    validateMember(member, anchor)
    requireCurrent(member.placementId > previous)
    previous = member.placementId
  }
}
export async function moreMembers(anchor: PackingMatch, inventory: InventoryClient, members: Member[], total: number) {
  requireCurrent(members.length % memberPageSize === 0 && members.length < total)
  const page = members.length / memberPageSize + 1
  const { data, meta } = await inventory.groupMembers(anchor.placement.id, { page, pageSize: memberPageSize })
  requireCurrent(meta.page === page && meta.pageSize === memberPageSize && meta.totalCount === total &&
    data.length === Math.min(memberPageSize, total - members.length))
  const result = [...members, ...data]
  checkMembers(result, anchor)
  // Recheck the opaque group, not a client-derived grouping.
  await exactAnchor(anchor, inventory)
  return result
}
export function checkCompleteMembers(anchor: PackingMatch, members: Member[]) {
  const group = anchor.displayGroup
  requireCurrent(group && members.some(m => m.placementId === anchor.placement.id))
  // Verify totals without deriving any grouping or rounding measured stock.
  for (const purpose of [undefined, null, 'sale', 'household'] as const) {
    const expected = purpose === undefined ? group.quantity : group.byPurpose[purpose ?? 'unassigned']
    const chosen = members.filter(m => purpose === undefined || m.purpose === purpose)
    if (typeof expected === 'number') {
      const total = chosen.reduce((n, m) => n + countAmount(m.quantity), 0)
      requireCurrent(Number.isSafeInteger(total) && total === expected)
    } else {
      let total: V2['TotalQuantity'] = expected.unit === 'count' ? { amount: '0', unit: 'count' as const }
        : { amount: '0.000000', unit: expected.unit }
      for (const member of chosen) {
        requireCurrent(typeof member.quantity !== 'number')
        total = addQuantities(total, member.quantity)
      }
      requireCurrent(quantityText(total, true) === quantityText(expected, true))
    }
  }
}
