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
/** One continuation; route actions are coordinated here, not in the view. */
export function usePackingFlow(options: Options) {
  const store = usePackingStore()
  const placementBox = shallowRef<Box | null>(null)
  const anotherBox = ref<string | null>(null)
  function summaryAction(action: 'print' | 'place' | 'another' | 'done', box: Box) {
    const groupId = options.groupId
    if (action === 'print') options.route.requestNavigation({ kind: 'task', action: 'box-action', operation: 'print-label', groupId, id: box.id })
    else if (action === 'place') {
      placementBox.value = box
      options.route.requestNavigation({ kind: 'task', action: 'place-box-first', groupId })
    } else {
      anotherBox.value = action === 'another' ? box.id : null
      options.route.requestNavigation({ kind: 'workspace', page: 'pack' })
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
    await store.load(options.inventory, options.expired)
    if (options.active() && store.continuation)
      store.bindSession(options.accountId, options.groupId, store.continuation.sessionId)
  }
  async function change(target: string | null) {
    if (store.pending || store.reviewRequired) {
      store.error = 'Resume packing and review the earlier save before changing boxes.'
      return false
    }
    const result = await store.change(options.inventory, target, options.expired)
    if (result && store.continuation) store.bindSession(options.accountId, options.groupId, store.continuation.sessionId)
    return result
  }
  async function beginPacking(box: Box) {
    if (store.busy || !store.continuation || options.selected()?.id !== box.id) return
    options.packingRoute(box.id)
    const request = options.route.routeGeneration
    if (store.continuation.box && store.continuation.box.id !== box.id) {
      store.switchTarget = box
      return
    }
    if (store.continuation.box?.id !== box.id && !await change(box.id)) return
    if (options.active() && options.route.isCurrent(request) && options.selected()?.id === box.id) options.start(box)
  }
  async function switchPacking() {
    const target = store.switchTarget
    store.switchTarget = null
    const request = options.route.routeGeneration
    if (target && await change(target.id) && options.active() && options.route.isCurrent(request) && options.selected()?.id === target.id)
      options.start(target)
  }
  function resumePacking() {
    const box = store.continuation?.box
    if (!box || store.busy || !options.route.allowNavigation()) return
    store.resumeRequested = true
    const route = { kind: 'task', action: 'pack-box', groupId: options.groupId, id: box.id } as const
    if (options.route.acceptedHash === localRouteHash(route)) void options.route.restoreRoute(true)
    else options.route.requestNavigation(route)
  }
  async function finishPacking(keepScreen = false) {
    const request = options.route.routeGeneration
    if (await change(null) && options.active() && options.route.isCurrent(request) && !keepScreen) await options.refresh()
  }
  return { loadPacking, beginPacking, switchPacking, resumePacking, finishPacking, placementBox, anotherBox, summaryAction, packingDetails, pickPackingBox, continueAnother, routeChanged }
}
