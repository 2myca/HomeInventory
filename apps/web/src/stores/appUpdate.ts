import { defineStore } from 'pinia'
import { writeInFlight } from '../localTransport'
import { usePackingStore } from './packing'
import { useRouteStore } from './route'
import { useToastStore } from './toasts'
import { useWorkStore } from './workInProgress'

/** Offers a reload when a file of this page's build could not be loaded (#248).
 * It never reloads by itself: only the person knows what they would lose.
 */
export const useAppUpdateStore = defineStore('app-update', () => {
  const toasts = useToastStore()
  const route = useRouteStore()
  const packing = usePackingStore()
  const work = useWorkStore()
  // The store lives as long as the page, so this means once per page load.
  let reported = false

  function busy() {
    return route.navigationLocked || packing.busy || packing.pending !== null ||
      work.active || writeInFlight.value
  }

  function report() {
    if (reported) return
    reported = true
    toasts.show({ message: 'Comb was updated.', persistent: true, hold: busy,
      action: { label: 'Reload', handler: () => window.location.reload() } })
  }

  return { report }
})
