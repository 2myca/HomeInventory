import { defineStore } from 'pinia'
import { ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { PackingRequest } from '../packingRequest'
import type { InventoryClient } from '../packingQuantity'

type Container = LocalInventory['Container']
type ContinuationClient = Pick<InventoryClient, 'packingContinuation' | 'setPackingContinuation'>
type Expired = (cause: LocalApiError) => void

/** Device-local packing preferences for one session. The area only orders
 * search results and suggestions; it never changes what a save writes. */
type SessionPrefs = { areaId: string | null; createdItemIds: string[]; pending: PackingRequest | null; reviewRequired: boolean }
const storageKey = (scope: string) => 'comb.packing.session.v1:' + scope
const emptyPrefs = (): SessionPrefs => ({ areaId: null, createdItemIds: [], pending: null, reviewRequired: false })

function readPrefs(scope: string): SessionPrefs {
  try {
    const raw = globalThis.localStorage?.getItem(storageKey(scope))
    if (!raw) return emptyPrefs()
    const value = JSON.parse(raw) as Partial<SessionPrefs>
    const uuid = /^[0-9a-f-]{36}$/i
    const pending = value.pending
    const validPending = pending && ['create', 'acquire', 'transfer', 'undo'].includes(pending.kind) &&
      typeof pending.idempotencyKey === 'string' && typeof pending.label === 'string' &&
      Number.isFinite(pending.startedAt) && Array.isArray(pending.pathIds) &&
      pending.pathIds.length === (pending.kind === 'create' ? 0 : 1) &&
      pending.pathIds.every(id => typeof id === 'string' && uuid.test(id)) &&
      pending.body && typeof pending.body === 'object' &&
      (pending.kind === 'transfer' ? Number.isSafeInteger(pending.ifMatch) && pending.ifMatch > 0 : pending.ifMatch === null)
    return {
      pending: validPending ? pending : null,
      reviewRequired: value.reviewRequired === true || !!pending && !validPending,
      areaId: typeof value.areaId === 'string' && uuid.test(value.areaId) ? value.areaId : null,
      createdItemIds: Array.isArray(value.createdItemIds)
        ? value.createdItemIds.filter((id): id is string => typeof id === 'string' && uuid.test(id)).slice(-200) : [],
    }
  } catch { return emptyPrefs() }
}

function writePrefs(scope: string, prefs: SessionPrefs) {
  try { globalThis.localStorage?.setItem(storageKey(scope), JSON.stringify(prefs)) }
  catch { /* Storage may be full or unavailable; the preference stays in memory. */ }
}

export const usePackingStore = defineStore('packing', () => {
  // Server-held continuation (active box + session token), moved out of
  // LocalInventoryView. Semantics unchanged from local draft.11.
  const continuation = shallowRef<LocalInventory['PackingContinuation'] | null>(null)
  const busy = ref(false)
  const error = ref('')
  const switchTarget = shallowRef<Container | null>(null)
  let generation = 0
  const screenOpen = ref(false)
  const resumeRequested = ref(false)

  /** Drop all state and ignore responses that belong to an earlier view. */
  function reset() {
    ++generation
    continuation.value = null
    busy.value = false
    error.value = ''
    switchTarget.value = null
    screenOpen.value = false
    resumeRequested.value = false
    scope = ''
    pending.value = null
    reviewRequired.value = false
  }

  async function load(inventory: ContinuationClient, expired: Expired) {
    if (busy.value) return
    const request = ++generation
    busy.value = true
    error.value = ''
    try {
      const result = await inventory.packingContinuation()
      if (request === generation) continuation.value = result.data
    } catch (cause) {
      if (request !== generation) return
      if (cause instanceof LocalApiError && cause.status === 401) expired(cause)
      else error.value = 'Packing continuation unavailable. Refresh to retry.'
    } finally { if (request === generation) busy.value = false }
  }

  async function change(inventory: ContinuationClient, target: string | null, expired: Expired) {
    if (!continuation.value || busy.value) return false
    const request = ++generation
    busy.value = true
    error.value = ''
    try {
      const result = await inventory.setPackingContinuation({ containerId: target, expectedSessionId: continuation.value.sessionId })
      if (request !== generation) return false
      if (scope && result.data.sessionId !== continuation.value.sessionId) {
        try { globalThis.localStorage?.removeItem(storageKey(scope)) } catch { /* unavailable */ }
        scope = ''
        pending.value = null
        reviewRequired.value = false
      }
      continuation.value = result.data
      return true
    } catch (cause) {
      if (request !== generation) return false
      if (cause instanceof LocalApiError && cause.status === 401) expired(cause)
      else {
        continuation.value = null
        error.value = 'Packing change could not be confirmed. Refresh before continuing.'
      }
      return false
    } finally { if (request === generation) busy.value = false }
  }

  // Area and "created in this session" markers, per account + household +
  // session, persisted in localStorage on this device only.
  const areaId = ref<string | null>(null)
  const createdItemIds = ref<string[]>([])
  const pending = shallowRef<PackingRequest | null>(null)
  const reviewRequired = ref(false)
  let scope = ''
  function prune(accountId: string, groupId: string, keep: string) {
    try {
      const prefix = storageKey([accountId, groupId, ''].join(':'))
      const storage = globalThis.localStorage
      for (let i = storage.length - 1; i >= 0; i--) {
        const key = storage.key(i)
        if (key?.startsWith(prefix) && key !== storageKey(keep)) storage.removeItem(key)
      }
    } catch { /* unavailable */ }
  }
  function bindSession(accountId: string, groupId: string, sessionId: string | null) {
    const next = sessionId ? [accountId, groupId, sessionId].join(':') : ''
    prune(accountId, groupId, next)
    if (next === scope) return
    scope = next
    const prefs = next ? readPrefs(next) : emptyPrefs()
    areaId.value = prefs.areaId
    createdItemIds.value = prefs.createdItemIds
    pending.value = prefs.pending
    reviewRequired.value = prefs.reviewRequired
  }
  function persist() {
    if (scope) writePrefs(scope, { areaId: areaId.value, createdItemIds: createdItemIds.value, pending: pending.value, reviewRequired: reviewRequired.value })
  }
  function setPending(request: PackingRequest | null, review = false) {
    pending.value = request
    reviewRequired.value = review
    persist()
  }
  function setArea(id: string | null) {
    areaId.value = id
    persist()
  }
  function markCreated(itemId: string) {
    if (createdItemIds.value.includes(itemId)) return
    createdItemIds.value = [...createdItemIds.value, itemId].slice(-200)
    persist()
  }

  return { continuation, busy, error, switchTarget, screenOpen, resumeRequested, reset, load, change, pending, reviewRequired, setPending,
    areaId, createdItemIds, bindSession, setArea, markCreated }
})
