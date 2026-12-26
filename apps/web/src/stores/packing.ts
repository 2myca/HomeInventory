import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'
import { LocalApiError } from '../localApi'
import type { PackingRequest } from '../packingRequest'
import { readPackingStates, sendSessionChange, sessionChangePresent, type PackingSession, type SessionClient, type SessionChange } from '../packingSession'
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

function writePrefs(scope: string, prefs: Omit<SessionPrefs, 'areaId'> & { areaId?: string }) {
  try { globalThis.localStorage?.setItem(storageKey(scope), JSON.stringify(prefs)) }
  catch { /* Storage may be full or unavailable; the preference stays in memory. */ }
}

export function clearPackingAccount(accountId: string) {
  try {
    const prefix = storageKey(accountId + ':')
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const key = localStorage.key(i)
      if (key?.startsWith(prefix)) localStorage.removeItem(key)
    }
  } catch { /* unavailable */ }
}

export const usePackingStore = defineStore('packing', () => {
  const session = shallowRef<PackingSession | null>(null)
  const activeBox = computed(() => session.value?.boxes.find(row => row.box.id === session.value?.activeBoxId)?.box ?? null)
  const areaId = computed(() => session.value?.area?.id ?? null)
  const busy = ref(false)
  const error = ref('')
  let generation = 0
  let stateGeneration = 0
  const screenOpen = ref(false)
  const resumeRequested = ref(false)
  let account = ''
  let group = ''
  let legacyArea: string | null = null

  function reset() {
    ++generation
    session.value = null
    busy.value = false
    error.value = ''
    screenOpen.value = false
    resumeRequested.value = false
    scope = ''
    account = group = ''
    legacyArea = null
    pending.value = null
    reviewRequired.value = false
    createdItemIds.value = []
  }

  function apply(next: PackingSession) {
    session.value = next
    if (account && group) bindSession(account, group, next.sessionId)
    if (next.area && legacyArea) { legacyArea = null; persist() }
  }

  async function load(inventory: SessionClient, expired: Expired, accountId?: string, groupId?: string) {
    if (busy.value) return
    if (accountId && groupId) { account = accountId; group = groupId }
    const request = ++generation
    busy.value = true
    error.value = ''
    try {
      const result = await inventory.packingSession()
      if (request === generation) apply(result.data)
    } catch (cause) {
      if (request !== generation) return
      if (cause instanceof LocalApiError && cause.status === 401) expired(cause)
      else error.value = 'Packing session unavailable. Refresh to retry.'
    } finally { if (request === generation) busy.value = false }
    if (request === generation && legacyArea && session.value?.sessionId && !pending.value && !reviewRequired.value) {
      await change(inventory, { kind: 'area', locationId: legacyArea }, expired)
    }
  }

  async function change(inventory: SessionClient, operation: SessionChange, expired: Expired): Promise<boolean> {
    if (!session.value || busy.value || pending.value || reviewRequired.value) return false
    const expected = session.value.sessionId
    const request = ++generation
    busy.value = true
    error.value = ''
    try {
      const result = await sendSessionChange(inventory, operation, expected)
      if (request !== generation) return false
      apply(result.data)
      if (operation.kind === 'area') { legacyArea = null; persist() }
      return true
    } catch (cause) {
      if (request !== generation) return false
      if (cause instanceof LocalApiError && cause.status === 401) { expired(cause); return false }
      const status = cause instanceof LocalApiError ? cause.status : undefined
      if (status !== undefined && status < 500 && status !== 409) {
        error.value = "Couldn't confirm. Try again"
        return false
      }
      // No receipt or automatic POST replay. Refresh on uncertainty and
      // conflicts; only the intended observed state can confirm success.
      try {
        const next = (await inventory.packingSession()).data
        if (request !== generation) return false
        apply(next)
        const present = status !== 409 && await sessionChangePresent(inventory, next, operation, expected)
        if (request !== generation) return false
        if (present) {
          if (operation.kind === 'area') { legacyArea = null; persist() }
          return true
        }
      } catch (readError) {
        if (request !== generation) return false
        if (readError instanceof LocalApiError && readError.status === 401) { expired(readError); return false }
        // Do not continue writing against a session we could not reconcile.
        session.value = null
      }
      error.value = cause instanceof LocalApiError && cause.status === 409 && 'reason' in (cause.problem ?? {}) &&
        (cause.problem as { reason?: string }).reason === 'open_box_bound'
        ? 'Could not open another box. Close a box and try again.' : "Couldn't confirm. Try again"
      return false
    } finally { if (request === generation) busy.value = false }
  }

  async function refreshStates(inventory: SessionClient, expired: Expired, own = false) {
    const current = session.value
    if (!current?.boxes.length || busy.value || (!own && pending.value)) return false
    const request = generation
    const stateRequest = ++stateGeneration
    try {
      const states = await readPackingStates(inventory, current.boxes.map(row => row.box.id))
      if (request !== generation || stateRequest !== stateGeneration || session.value !== current || (!own && pending.value)) return false
      const byId = new Map(states.map(row => [row.containerId, row]))
      const boxes = current.boxes.map(row => {
        const state = byId.get(row.box.id)
        if (!state) return row
        const { containerId: _, ...projection } = state
        return { ...row, ...projection }
      })
      const changed = JSON.stringify(boxes) !== JSON.stringify(current.boxes)
      if (changed) session.value = { ...current, boxes }
      return changed
    } catch (cause) {
      if (request === generation && cause instanceof LocalApiError && cause.status === 401) expired(cause)
      return false
    }
  }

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
    account = accountId; group = groupId
    prune(accountId, groupId, next)
    if (next === scope) return
    scope = next
    const prefs = next ? readPrefs(next) : emptyPrefs()
    legacyArea = prefs.areaId
    createdItemIds.value = prefs.createdItemIds
    pending.value = prefs.pending
    reviewRequired.value = prefs.reviewRequired
  }
  function persist() {
    if (scope) writePrefs(scope, { ...(legacyArea ? { areaId: legacyArea } : {}), createdItemIds: createdItemIds.value, pending: pending.value, reviewRequired: reviewRequired.value })
  }
  function setPending(request: PackingRequest | null, review = false) {
    pending.value = request
    reviewRequired.value = review
    persist()
  }
  function markCreated(itemId: string) {
    if (createdItemIds.value.includes(itemId)) return
    createdItemIds.value = [...createdItemIds.value, itemId].slice(-200)
    persist()
  }

  return { session, activeBox, busy, error, screenOpen, resumeRequested, reset, load, change, refreshStates, pending, reviewRequired, setPending,
    areaId, createdItemIds, bindSession, markCreated }
})
