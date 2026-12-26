import type { LocalInventory as V1 } from './localApi'
import type { LocalInventory as V2 } from './generated/candidate-local-api'
import { isCandidate, type PackingClient } from './packingQuantity'

type Common = { idempotencyKey: string; label: string; startedAt: number }
export type PackingRequest = Common & (
  | { kind: 'create'; pathIds: []; body: V1['CreateCatalogueItem'] | V2['CreateCatalogueItem']; ifMatch: null }
  | { kind: 'acquire'; pathIds: [string]; body: V1['CreatePackedPlacement'] | V2['CreatePackedPlacement']; ifMatch: null }
  | { kind: 'transfer'; pathIds: [string]; body: V1['TransferPlacement'] | V2['TransferPlacement']; ifMatch: number }
  | { kind: 'undo'; pathIds: [string]; body: { packingSessionId: string }; ifMatch: null }
)
export const SAFE_RETRY_MS = 23 * 60 * 60 * 1000
export function canRetry(request: PackingRequest, now = Date.now()) {
  const age = now - request.startedAt
  return age >= 0 && age < SAFE_RETRY_MS
}

/** The session key is the storage boundary; incoming requests must also
 * still target the same session and active box before a replay is offered. */
export function inPackingSession(request: PackingRequest, sessionId: string | null, boxId: string, openBoxIds: readonly string[] = [boxId]) {
  if (!sessionId) return false
  if (request.kind === 'create') return true
  if (request.kind === 'undo') return request.body.packingSessionId === sessionId
  if (request.kind === 'acquire') return openBoxIds.includes(request.pathIds[0]) && request.body.packingSessionId === sessionId
  // Exact-version transfer replay is safe within the same session. The
  // server verifies that the original source or destination is open.
  const token = 'packingSessionId' in request.body ? request.body.packingSessionId : undefined
  if (token !== undefined) return token === sessionId
  return 'locationId' in request.body || 'containerId' in request.body && request.body.containerId !== boxId
}

/** Only known API operations, never a persisted arbitrary URL or closure.
 * The exact body, path ids, receipt key and version are replayed. */
export function sendPackingRequest(inventory: PackingClient, request: PackingRequest): Promise<unknown> {
  const key = request.idempotencyKey
  if (request.kind === 'undo') return inventory.undoPackingAddition(request.pathIds[0], request.body, key)
  if (isCandidate(inventory)) {
    switch (request.kind) {
      case 'create': return inventory.createCatalogueItem(request.body as V2['CreateCatalogueItem'], key)
      case 'acquire': return inventory.pack(request.pathIds[0], request.body as V2['CreatePackedPlacement'], key)
      case 'transfer': return inventory.transfer(request.pathIds[0], request.body as V2['TransferPlacement'], request.ifMatch, key)
    }
  }
  switch (request.kind) {
    case 'create': return inventory.createCatalogueItem(request.body as V1['CreateCatalogueItem'], key)
    case 'acquire': return inventory.pack(request.pathIds[0], request.body as V1['CreatePackedPlacement'], key)
    case 'transfer': return inventory.transfer(request.pathIds[0], request.body as V1['TransferPlacement'], request.ifMatch, key)
  }
}
