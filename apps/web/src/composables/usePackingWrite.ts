import { ref, shallowRef } from 'vue'
import { LocalApiError } from '../localApi'
import { canRetry, sendPackingRequest, type PackingRequest } from '../packingRequest'
import type { PackingClient } from '../packingQuantity'
import { useRouteStore } from '../stores/route'
import { usePackingStore } from '../stores/packing'

export type PackingOperation = Omit<Extract<PackingRequest, { kind: 'create' }>, 'startedAt'> |
  Omit<Extract<PackingRequest, { kind: 'acquire' }>, 'startedAt'> |
  Omit<Extract<PackingRequest, { kind: 'transfer' }>, 'startedAt'> |
  Omit<Extract<PackingRequest, { kind: 'undo' }>, 'startedAt'>
export type WriteOutcome<T = unknown> =
  | { status: 'done'; result: T; label: string }
  | { status: 'uncertain' | 'conflict' | 'rejected' | 'invalid' | 'blocked' | 'busy' | 'expired' | 'inactive'; httpStatus?: number }

export const uncertainMessage = 'The outcome could not be confirmed. Retry the exact same request or review current inventory.'
export const conflictMessage = 'The inventory changed or the request conflicts. Review current inventory before repeating it.'
export const expiredMessage = 'The safe retry window ended. Review current inventory before repeating this action.'

/** Persist before dispatch, and never clear the descriptor from a stale view. */
export function usePackingWrite(options: { isActive: () => boolean; inventory: () => PackingClient; conflict?: (status: number) => string }) {
  const store = usePackingStore()
  const route = useRouteStore()
  const routeRequest = route.routeGeneration
  const isActive = () => options.isActive() && route.isCurrent(routeRequest)
  const pending = shallowRef<PackingRequest | null>(null)
  const busy = ref(false)
  const blocked = ref(false)
  const error = ref('')

  async function run(make?: () => PackingOperation, replay?: PackingRequest): Promise<WriteOutcome> {
    if (!isActive()) return { status: 'inactive' }
    if (busy.value || blocked.value) return { status: 'busy' }
    error.value = ''
    const priorUncertain = !!pending.value || !!replay
    if (replay) pending.value = replay
    if (pending.value) {
      if (!canRetry(pending.value)) {
        blocked.value = true
        error.value = expiredMessage
        return { status: 'blocked' }
      }
    } else {
      if (!make || store.pending || store.reviewRequired) return { status: 'invalid' }
      try { pending.value = { ...make(), startedAt: Date.now() } }
      catch (cause) {
        error.value = cause instanceof Error ? cause.message : 'Check item and quantity.'
        return { status: 'invalid' }
      }
    }
    const operation = pending.value
    store.setPending(operation)
    busy.value = true
    try {
      const result = await sendPackingRequest(options.inventory(), operation)
      if (!isActive()) return { status: 'inactive' }
      pending.value = null
      store.setPending(null)
      return { status: 'done', result, label: operation.label }
    } catch (cause) {
      if (!isActive()) return { status: 'inactive' }
      const status = cause instanceof LocalApiError ? cause.status : undefined
      if (status === 401) return { status: 'expired', httpStatus: 401 }
      if (status === 409 || status === 412 || status === 428) {
        blocked.value = true
        store.setPending(operation, true)
        error.value = options.conflict?.(status) ?? conflictMessage
        return { status: 'conflict', httpStatus: status }
      }
      if (priorUncertain || status === undefined || status >= 500) {
        error.value = uncertainMessage
        return { status: 'uncertain', httpStatus: status }
      }
      pending.value = null
      store.setPending(null)
      error.value = cause instanceof LocalApiError ? cause.message : 'Unable to save.'
      return { status: 'rejected', httpStatus: status }
    } finally { if (isActive()) busy.value = false }
  }
  function discard() {
    pending.value = null
    blocked.value = false
    error.value = ''
    store.setPending(null)
  }
  return { pending, busy, blocked, error, run, discard }
}
