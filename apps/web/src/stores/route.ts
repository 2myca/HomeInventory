import { defineStore } from 'pinia'
import { ref, shallowRef } from 'vue'
import { localRouteHash, parseLocalRoute, type LocalRoute } from '../localRoutes'

type NavigationLock = {
  form: unknown
  movement: unknown
  scanPlacement: unknown
  boxItemEditor: unknown
  managerEditing: boolean
  barcodeCreating: boolean
  preferencesSaving: boolean
  packingSwitch: unknown
  packingBusy: boolean
  packing: unknown
}

type ApplyRoute = (route: LocalRoute | null, request: number, hash: string) => void | Promise<void>

// The authenticated view supplies its live workflow state and renders accepted
// routes. The store owns history, route parsing and the existing navigation lock.
export const useRouteStore = defineStore('local-route', () => {
  const currentRoute = shallowRef<LocalRoute | null>(null)
  const acceptedHash = ref('')
  const routeNotice = ref('')
  const routeGeneration = ref(0)
  let applyRoute: ApplyRoute | undefined
  let readLock: (() => NavigationLock) | undefined

  function invalidate() { return ++routeGeneration.value }
  function isCurrent(request: number) { return request === routeGeneration.value }

  function blockedNavigation() {
    const lock = readLock?.()
    if (!lock) return false
    return !!lock.form || !!lock.movement || !!lock.scanPlacement || !!lock.boxItemEditor || lock.managerEditing || lock.barcodeCreating ||
      lock.preferencesSaving || !!lock.packingSwitch || (lock.packingBusy && lock.packing !== null) ||
      !!document.querySelector('dialog[open][data-close-blocked="true"]')
  }

  // Internal transitions intentionally do not check the lock: the caller
  // already checks it where needed, and closing an action must remain possible.
  function setRoute(route: LocalRoute, replace = false) {
    const hash = localRouteHash(route)
    if (window.location.hash !== hash) {
      if (replace) window.history.replaceState(null, '', hash)
      else window.history.pushState(null, '', hash)
    }
    acceptedHash.value = hash
    currentRoute.value = parseLocalRoute(hash)
    routeNotice.value = ''
  }

  // User-initiated links must use the same lock as browser history, unlike
  // internal setRoute transitions which may be closing the locked action.
  function requestNavigation(route: LocalRoute) {
    if (blockedNavigation()) {
      routeNotice.value = 'Finish or cancel the current action before navigating.'
      return
    }
    const hash = localRouteHash(route)
    if (window.location.hash !== hash) window.history.pushState(null, '', hash)
    void restoreRoute()
  }

  async function restoreRoute(force = false) {
    const hash = window.location.hash
    if (!force && hash === acceptedHash.value) return
    if (!force && blockedNavigation()) {
      // The previous history entry may be another route. Return to the
      // accepted view without discarding an in-memory action or replay key.
      window.history.pushState(null, '', acceptedHash.value || localRouteHash({ kind: 'workspace', page: 'home' }))
      routeNotice.value = 'Finish or cancel the current action before navigating.'
      return
    }
    acceptedHash.value = hash
    const route = parseLocalRoute(hash)
    currentRoute.value = route
    const request = invalidate()
    routeNotice.value = ''
    await applyRoute?.(route, request, hash)
  }

  function historyChanged() { void restoreRoute() }
  function beforeUnload(event: BeforeUnloadEvent) {
    if (blockedNavigation()) { event.preventDefault(); event.returnValue = '' }
  }

  function start(render: ApplyRoute, lock: () => NavigationLock) {
    applyRoute = render
    readLock = lock
    acceptedHash.value = ''
    currentRoute.value = null
    routeNotice.value = ''
    void restoreRoute(true)
    window.addEventListener('popstate', historyChanged)
    window.addEventListener('hashchange', historyChanged)
    window.addEventListener('beforeunload', beforeUnload)
  }

  function stop() {
    window.removeEventListener('popstate', historyChanged)
    window.removeEventListener('hashchange', historyChanged)
    window.removeEventListener('beforeunload', beforeUnload)
    invalidate()
    applyRoute = undefined
    readLock = undefined
    acceptedHash.value = ''
    currentRoute.value = null
    routeNotice.value = ''
  }

  return { currentRoute, acceptedHash, routeNotice, routeGeneration, invalidate, isCurrent,
    blockedNavigation, setRoute, requestNavigation, restoreRoute, start, stop }
})
