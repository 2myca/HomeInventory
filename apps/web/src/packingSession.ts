import type { LocalInventory } from './localApi'
import type { InventoryClient, PackingHistory } from './packingQuantity'

export type PackingSession = LocalInventory['PackingSession']
export type SessionBox = LocalInventory['PackingSessionBox']
export type PackingState = LocalInventory['PackingState']
export type SessionClient = Pick<InventoryClient, 'packingSession' | 'openPackingSessionBox' | 'setPackingSessionActiveBox' |
  'setPackingSessionArea' | 'closePackingSessionBox' | 'reopenPackingSessionBox' | 'finishPackingSession' |
  'containerPackingState' | 'containerPackingStates'>
export type SessionChange =
  | { kind: 'open' | 'active' | 'close' | 'reopen'; containerId: string }
  | { kind: 'area'; locationId: string | null }
  | { kind: 'finish'; closeBoxes: boolean }

export const emptySession = (): PackingSession => ({ sessionId: null, area: null, activeBoxId: null, boxes: [] })

export function sendSessionChange(client: SessionClient, change: SessionChange, expectedSessionId: string | null) {
  switch (change.kind) {
    case 'open': return client.openPackingSessionBox({ containerId: change.containerId, expectedSessionId })
    case 'active':
      if (!expectedSessionId) throw new Error('No packing session')
      return client.setPackingSessionActiveBox({ containerId: change.containerId, expectedSessionId })
    case 'area':
      if (!expectedSessionId) throw new Error('No packing session')
      return client.setPackingSessionArea({ locationId: change.locationId, expectedSessionId })
    case 'close': return client.closePackingSessionBox(change.containerId, { expectedSessionId })
    case 'reopen': return client.reopenPackingSessionBox(change.containerId, { expectedSessionId })
    case 'finish': return client.finishPackingSession({ expectedSessionId, closeBoxes: change.closeBoxes })
  }
}

/** CAS writes have no receipts. Only a fresh read may confirm an uncertain
 * transition. Never assume that a timeout means the write did not happen. */
export async function sessionChangePresent(client: SessionClient, session: PackingSession, change: SessionChange, expected: string | null) {
  const same = session.sessionId === expected
  switch (change.kind) {
    case 'open': return (!!session.sessionId && (!expected || same)) && session.activeBoxId === change.containerId && session.boxes.some(row => row.box.id === change.containerId)
    case 'active': return same && session.activeBoxId === change.containerId
    case 'area': return same && (session.area?.id ?? null) === change.locationId
    case 'close': return (same || !session.sessionId) && !session.boxes.some(row => row.box.id === change.containerId) &&
      (await client.containerPackingState(change.containerId)).data.state === 'closed'
    case 'reopen': return same && (await client.containerPackingState(change.containerId)).data.state !== 'closed'
    case 'finish': return !session.sessionId
  }
}

export function suggestedBox(history: readonly PackingHistory[], category: string | null, boxes: readonly SessionBox[], activeBoxId: string, sourceBoxId?: string | null) {
  const available = boxes.filter(row => row.box.id !== sourceBoxId)
  const ids = new Set(available.map(row => row.box.id))
  const match = history.find(row => (row.kind === 'acquire' || row.kind === 'transfer') &&
    !row.undoneAt && row.itemCategory === category && row.containerId && ids.has(row.containerId))
  return match?.containerId ?? (ids.has(activeBoxId) ? activeBoxId : available[0]?.box.id ?? activeBoxId)
}

export async function readPackingStates(client: Pick<SessionClient, 'containerPackingStates'>, ids: readonly string[]) {
  const unique = [...new Set(ids)]
  const result: PackingState[] = []
  for (let i = 0; i < unique.length; i += 100) {
    result.push(...(await client.containerPackingStates(unique.slice(i, i + 100))).data)
  }
  return result
}
