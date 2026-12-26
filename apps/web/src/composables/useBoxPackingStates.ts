import { onBeforeUnmount, shallowRef, watch } from 'vue'
import { LocalApiError } from '../localApi'
import { readPackingStates, type PackingState, type SessionClient } from '../packingSession'

/** Page-local presence only; no mutation of versioned box representations. */
export function useBoxPackingStates(inventory: () => Pick<SessionClient, 'containerPackingStates'>,
  ids: () => readonly string[], expired: () => void) {
  const states = shallowRef<Record<string, PackingState>>({})
  let generation = 0
  watch(ids, async values => {
    const request = ++generation
    states.value = {}
    if (!values.length) return
    try {
      const rows = await readPackingStates(inventory(), values)
      if (request === generation) states.value = Object.fromEntries(rows.map(row => [row.containerId, row]))
    } catch (cause) {
      if (request === generation && cause instanceof LocalApiError && cause.status === 401) expired()
    }
  }, { immediate: true })
  onBeforeUnmount(() => { ++generation })
  return states
}
