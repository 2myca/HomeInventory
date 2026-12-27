import { ref, shallowRef } from 'vue'
import { localRouteHash, type LocalRoute } from '../localRoutes'
import { usePackingStore } from '../stores/packing'
import type { useRouteStore } from '../stores/route'
import type { LocalInventory, LocalApiError } from '../localApi'
import type { InventoryClient } from '../packingQuantity'

type Box = LocalInventory['Container']
type Options = {
  inventory: InventoryClient; accountId: string; groupId: string
  expired: (cause: LocalApiError) => void; active: () => boolean
  selected: () => Box | null; route: ReturnType<typeof useRouteStore>
  packingRoute: (id: string) => void; start: (box: Box) => void
  refresh: () => Promise<void>; openBox: (id: string) => Promise<void>
}
/** Route actions around the server-held multi-box session. */
export function usePackingFlow(options: Options) {
  const store = usePackingStore()
  const placementBox = shallowRef<Box | null>(null)
  const anotherBox = ref<string | null>(null)
  function summaryAction(action: 'print' | 'place' | 'another' | 'done' | 'home', box: Box) {
    const groupId = options.groupId
    if (action === 'print') options.route.requestNavigation({ kind: 'task', action: 'box-action', operation: 'print-label', groupId, id: box.id })
    else if (action === 'place') {
      placementBox.value = box
      options.route.requestNavigation({ kind: 'task', action: 'place-box-first', groupId })
    } else {
      anotherBox.value = action === 'another' ? box.id : null
      options.route.requestNavigation({ kind: 'workspace', page: action === 'home' ? 'home' : 'pack' })
    }
  }
  function packingDetails(itemId: string, placementId?: string) {
    options.route.requestNavigation(placementId
      ? { kind: 'stock', groupId: options.groupId, itemId, placementId }
      : { kind: 'resource', groupId: options.groupId, resource: 'items', id: itemId })
  }
  async function continueAnother(id: string) {
    const box = options.selected()
    if (anotherBox.value && anotherBox.value !== id && box?.id === id && options.active()) {
      anotherBox.value = null
      await beginPacking(box)
    }
  }
  async function pickPackingBox(id: string) {
    await options.openBox(id)
    await continueAnother(id)
  }
  function routeChanged(route: LocalRoute | null) {
    const resume = store.resumeRequested
    store.resumeRequested = false
    if (!(route?.kind === 'task' && route.action === 'place-box-first')) placementBox.value = null
    if (!(route?.kind === 'workspace' && route.page === 'pack') && !(route?.kind === 'create' && route.resource === 'boxes')) anotherBox.value = null
    return resume
  }
  async function loadPacking() {
    await store.load(options.inventory, options.expired, options.accountId, options.groupId)
  }
  async function beginPacking(box: Box) {
    if (store.busy || !store.session || options.selected()?.id !== box.id) return
    options.packingRoute(box.id)
    const request = options.route.routeGeneration
    if (store.activeBox?.id !== box.id) {
      if (store.pending || store.reviewRequired) {
        store.error = 'Resume packing and review the earlier save before changing boxes.'
        return
      }
      if (!await store.change(options.inventory, {
        kind: store.session.boxes.some(row => row.box.id === box.id) ? 'active' : 'open', containerId: box.id,
      }, options.expired)) return
    }
    if (options.active() && options.route.isCurrent(request) && options.selected()?.id === box.id) options.start(box)
  }
  function resumePacking() {
    const box = store.activeBox
    if (!box || store.busy || !options.route.allowNavigation()) return
    store.resumeRequested = true
    const route = { kind: 'task', action: 'pack-box', groupId: options.groupId, id: box.id } as const
    if (options.route.acceptedHash === localRouteHash(route)) void options.route.restoreRoute(true)
    else options.route.requestNavigation(route)
  }
  return { loadPacking, beginPacking, resumePacking, placementBox, anotherBox, summaryAction, packingDetails, pickPackingBox, continueAnother, routeChanged }
}
