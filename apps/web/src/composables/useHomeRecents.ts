import { onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { assertPackingItem, isCandidate, type InventoryClient, type PackingItem } from '../packingQuantity'

// Authenticated Home activity survives route changes but never account changes.
export function useHomeRecents(inventory: InventoryClient, groupId: string, expired: (cause: LocalApiError) => void) {
  const recentBoxes = shallowRef<LocalInventory['Container'][]>([])
  const recentLocations = shallowRef<LocalInventory['Location'][]>([])
  const recentItems = shallowRef<PackingItem[]>([])
  const recentUnavailable = ref(false)
  const recentLoading = ref(true)
  // Display-only session ordering. The API supplies per-kind ordering but no
  // timestamps or cross-kind ranks. Never persist or infer historical timestamps.
  const observedRecentOrder = shallowRef<string[]>([])
  let active = true
  let recentQueue: Promise<void> = Promise.resolve()
  function apply(data: LocalInventory['RecentViews'] | V2['RecentViews']) {
    if (isCandidate(inventory)) {
      for (const row of data.items) {
        if (row.groupId !== groupId) throw new Error('Unexpected item scope')
        assertPackingItem(row, true)
      }
      if ([...data.boxes, ...data.locations].some(row => row.groupId !== groupId)) throw new Error('Unexpected recent scope')
    }
    recentBoxes.value = data.boxes
    recentLocations.value = data.locations
    recentItems.value = data.items
    recentUnavailable.value = false
  }
  function queueRecent(body?: LocalInventory['RecentViewInput']) {
    recentQueue = recentQueue.then(async () => {
      if (!active) return
      try {
        const result = body ? await inventory.recordRecentView(body) : await inventory.recentViews()
        if (active) {
          apply(result.data)
          const present = new Set([
            ...result.data.boxes.map(row => 'container:' + row.id),
            ...result.data.locations.map(row => 'location:' + row.id),
            ...result.data.items.map(row => 'catalogue:' + row.id),
          ])
          const key = body ? body.kind + ':' + body.resourceId : null
          observedRecentOrder.value = [
            ...(key && present.has(key) ? [key] : []),
            ...observedRecentOrder.value.filter(row => row !== key && present.has(row)),
          ]
        }
      } catch (cause) {
        if (!active) return
        if (cause instanceof LocalApiError && cause.status === 401) expired(cause)
        else recentUnavailable.value = true
      } finally {
        if (active) recentLoading.value = false
      }
    })
  }
  function clearRecents() {
    active = false
    recentBoxes.value = []
    recentLocations.value = []
    recentItems.value = []
    observedRecentOrder.value = []
  }
  onBeforeUnmount(clearRecents)
  return { recentBoxes, recentLocations, recentItems, recentUnavailable, recentLoading, queueRecent, clearRecents, observedRecentOrder }
}
