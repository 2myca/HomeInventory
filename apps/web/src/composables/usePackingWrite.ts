import { ref, shallowRef } from 'vue'
import { LocalApiError } from '../localApi'

/** One logical packing write: its own idempotency key is captured inside
 * `send`, so a retry repeats the exact same request (docs/PACKING.md). */
export type PackingOperation<T = unknown> = { send: () => Promise<T>; label: string }
type Pending = PackingOperation & { started: number; attempted: boolean }
export type WriteOutcome<T> =
  | { status: 'done'; result: T; label: string }
  | { status: 'uncertain' | 'conflict' | 'rejected' | 'invalid' | 'blocked' | 'busy' | 'expired' | 'inactive'; httpStatus?: number }

const SAFE_RETRY_MS = 23 * 60 * 60 * 1000
export const uncertainMessage = 'The outcome could not be confirmed. Retry the exact same request or review current inventory.'
export const conflictMessage = 'The inventory changed or the request conflicts. Review current inventory before repeating it.'

/** Shared write runner for the packing screen and quick capture. It keeps
 * the existing safeguards: one key per logical write, exact same-key retry
 * only within the safe window after an uncertain outcome, conflicts stop
 * for review, and a definite rejection clears the retry key. */
export function usePackingWrite(options: { isActive: () => boolean; conflict?: (status: number) => string }) {
  const pending = shallowRef<Pending | null>(null)
  const busy = ref(false)
  const blocked = ref(false)
  const error = ref('')

  async function run<T>(make?: () => PackingOperation<T>): Promise<WriteOutcome<T>> {
    if (busy.value || blocked.value) return { status: 'busy' }
    error.value = ''
    const priorUncertain = !!pending.value?.attempted
    if (pending.value) {
      const elapsed = Date.now() - pending.value.started
      if (elapsed < 0 || elapsed >= SAFE_RETRY_MS) {
        blocked.value = true
        error.value = 'The safe retry window ended. Review current inventory before repeating this action.'
        return { status: 'blocked' }
      }
    } else {
      if (!make) return { status: 'invalid' }
      try { pending.value = { ...make(), started: Date.now(), attempted: false } }
      catch (cause) {
        error.value = cause instanceof Error ? cause.message : 'Check item and quantity.'
        return { status: 'invalid' }
      }
    }
    const operation = pending.value as Pending
    busy.value = true
    try {
      operation.attempted = true
      const result = await operation.send() as T
      if (!options.isActive()) return { status: 'inactive' }
      pending.value = null
      return { status: 'done', result, label: operation.label }
    } catch (cause) {
      if (!options.isActive()) return { status: 'inactive' }
      const status = cause instanceof LocalApiError ? cause.status : undefined
      if (status === 401) return { status: 'expired', httpStatus: 401 }
      if (status === 409 || status === 412 || status === 428) {
        blocked.value = true
        error.value = options.conflict?.(status) ?? conflictMessage
        return { status: 'conflict', httpStatus: status }
      }
      if (priorUncertain || status === undefined || status >= 500) {
        error.value = uncertainMessage
        return { status: 'uncertain', httpStatus: status }
      }
      pending.value = null
      error.value = cause instanceof LocalApiError ? cause.message : 'Unable to save.'
      return { status: 'rejected', httpStatus: status }
    } finally { if (options.isActive()) busy.value = false }
  }

  /** Forget the retry key, e.g. after a definite conflict the caller handles
   * itself or when the user chooses to review current inventory. */
  function discard() {
    pending.value = null
    blocked.value = false
    error.value = ''
  }

  return { pending, busy, blocked, error, run, discard }
}
