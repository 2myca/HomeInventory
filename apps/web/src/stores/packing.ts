import { defineStore } from 'pinia'
import { ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { InventoryClient } from '../packingQuantity'

type Container = LocalInventory['Container']
type ContinuationClient = Pick<InventoryClient, 'packingContinuation' | 'setPackingContinuation'>
type Expired = (cause: LocalApiError) => void

/** Device-local packing preferences for one session. The area only orders
 * search results and suggestions; it never changes what a save writes. */
type SessionPrefs = { areaId: string | null; createdItemIds: string[] }
const storageKey = (scope: string) => 'comb.packing.session.v1:' + scope
const emptyPrefs = (): SessionPrefs => ({ areaId: null, createdItemIds: [] })

function readPrefs(scope: string): SessionPrefs {
  try {
    const raw = globalThis.localStorage?.getItem(storageKey(scope))
    if (!raw) return emptyPrefs()
    const value = JSON.parse(raw) as Partial<SessionPrefs>
    const uuid = /^[0-9a-f-]{36}$/i
    return {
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

  /** Drop all state and ignore responses that belong to an earlier view. */
  function reset() {
    ++generation
    continuation.value = null
    busy.value = false
    error.value = ''
    switchTarget.value = null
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
  let scope = ''
  function bindSession(accountId: string, groupId: string, sessionId: string | null) {
    const next = sessionId ? [accountId, groupId, sessionId].join(':') : ''
    if (next === scope) return
    scope = next
    const prefs = next ? readPrefs(next) : emptyPrefs()
    areaId.value = prefs.areaId
    createdItemIds.value = prefs.createdItemIds
  }
  function persist() {
    if (scope) writePrefs(scope, { areaId: areaId.value, createdItemIds: createdItemIds.value })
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

  return { continuation, busy, error, switchTarget, reset, load, change,
    areaId, createdItemIds, bindSession, setArea, markCreated }
})
