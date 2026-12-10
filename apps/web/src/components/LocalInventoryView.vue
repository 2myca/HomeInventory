<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, provide, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, assertPackingItem, assertPackingMatch, catalogueBasis, quantityText, stockQuantityText,
  positivePackingAmount, type InventoryClient, type PackingItem, type PackingMatch } from '../packingQuantity'
import LocalPageNav from './LocalPageNav.vue'
import LocalIcon from './LocalIcon.vue'
import LocalContainerForm from './LocalContainerForm.vue'
import LocalReferenceManager from './LocalReferenceManager.vue'
import LocalMovementForm from './LocalMovementForm.vue'
import LocalQuickPack from './LocalQuickPack.vue'
import LocalPackingItemCreate from './LocalPackingItemCreate.vue'
import { isStoredBarcode } from '../productBarcode'
import LocalConfirmationStatus from './LocalConfirmationStatus.vue'
import LocalLabelPreview from './LocalLabelPreview.vue'
import LocalLabelLookup from './LocalLabelLookup.vue'
import LocalScanPlacement from './LocalScanPlacement.vue'
import LocalFindDashboard from './LocalFindDashboard.vue'
import LocalStockView from './LocalStockView.vue'
import LocalProductionWorkspace from './LocalProductionWorkspace.vue'
import { createFindArtwork, findArtworkKey } from '../findArtwork'
import LocalWorkspaceSettings from './LocalWorkspaceSettings.vue'
import LocalWarrantyPolicies from './LocalWarrantyPolicies.vue'
import LocalBoxActivity from './LocalBoxActivity.vue'
import LocalMediaGallery from './LocalMediaGallery.vue'
import LocalModal from './LocalModal.vue'
import { locationPath } from '../locationPath'
import { labelCode } from '../labelCode'
import { localRouteHash, parseLocalRoute, type BoxAction, type ItemSection, type LocalRoute, type ReferenceAction, type Resource, type StockAction, type StockViewRoute, type ProductionRoute, type Workspace, type WarrantyPolicyRoute } from '../localRoutes'

type Container = LocalInventory['Container']
type Location = LocalInventory['Location']
type CatalogueItem = PackingItem
type Placement = LocalInventory['Placement'] | V2['Placement']
const candidate = computed(() => isCandidate(props.inventory))
const legacy = computed(() => isCandidate(props.inventory) ? null : props.inventory)

const props = defineProps<{ inventory: InventoryClient; groupId: string }>()
const emit = defineEmits<{ expired: [] }>()
const dev = import.meta.env.DEV
const findArtwork = createFindArtwork()
provide(findArtworkKey, findArtwork)
const preferences = shallowRef<LocalInventory['WorkspacePreferences'] | null>(null)
const preferencesLoading = ref(false)
const preferencesSaving = ref(false)
const preferencesError = ref('')
async function loadPreferences() {
  if (preferencesLoading.value || preferencesSaving.value) return
  preferencesLoading.value = true
  preferencesError.value = ''
  try {
    const result = await props.inventory.workspacePreferences()
    if (active) preferences.value = result.data
  } catch (cause) {
    if (active && cause instanceof LocalApiError && cause.status === 401) failed(cause)
    else if (active) preferencesError.value = 'Workspace preferences unavailable.'
  } finally { if (active) preferencesLoading.value = false }
}
async function savePreferences(body: LocalInventory['WorkspacePreferences']) {
  if (preferencesSaving.value || preferencesLoading.value) return
  preferencesSaving.value = true
  preferencesError.value = ''
  try {
    const result = await props.inventory.saveWorkspacePreferences(body)
    if (active) preferences.value = result.data
  } catch (cause) {
    if (active && cause instanceof LocalApiError && cause.status === 401) failed(cause)
    else if (active) preferencesError.value = 'Save could not be confirmed. Retry or reload preferences.'
  } finally { if (active) preferencesSaving.value = false }
}
const packing = shallowRef<LocalInventory['PackingContinuation'] | null>(null)
const packingBusy = ref(false)
const packingError = ref('')
async function loadPacking() {
  if (packingBusy.value) return
  packingBusy.value = true
  packingError.value = ''
  try {
    const result = await props.inventory.packingContinuation()
    if (active) packing.value = result.data
  } catch (cause) {
    if (active && cause instanceof LocalApiError && cause.status === 401) failed(cause)
    else if (active) packingError.value = 'Packing continuation unavailable. Refresh to retry.'
  } finally { if (active) packingBusy.value = false }
}
async function changePacking(target: string | null) {
  if (!packing.value || packingBusy.value) return false
  packingBusy.value = true
  packingError.value = ''
  try {
    const result = await props.inventory.setPackingContinuation({ containerId: target, expectedSessionId: packing.value.sessionId })
    if (!active) return false
    packing.value = result.data
    return true
  } catch (cause) {
    if (!active) return false
    if (cause instanceof LocalApiError && cause.status === 401) failed(cause)
    else {
      packing.value = null
      packingError.value = 'Packing change could not be confirmed. Refresh before continuing.'
    }
    return false
  } finally { if (active) packingBusy.value = false }
}
async function beginPacking(box: Container) {
  if (packingBusy.value || !packing.value || selected.value?.id !== box.id) return
  packingRoute(box.id)
  if (packing.value.box && packing.value.box.id !== box.id) {
    // A different active target requires an explicit switch, not a silent replacement.
    packingSwitch.value = box
    return
  }
  if (packing.value.box?.id !== box.id && !await changePacking(box.id)) return
  if (active && selected.value?.id === box.id) startMovement({ kind: 'pack', box })
}
const packingSwitch = shallowRef<Container | null>(null)
async function switchPacking() {
  const target = packingSwitch.value
  packingSwitch.value = null
  if (target && await changePacking(target.id) && active && selected.value?.id === target.id) startMovement({ kind: 'pack', box: target })
}
async function resumePacking() {
  if (packingBusy.value) return
  await loadPacking()
  const box = packing.value?.box
  if (!box || packingError.value || !active || task.value !== 'find') return
  task.value = 'pack'
  await openBox(box.id)
  if (active && selected.value?.id === box.id) {
    packingRoute(box.id)
    startMovement({ kind: 'pack', box: selected.value })
  }
}
async function finishPacking() {
  if (await changePacking(null) && movement.value?.kind === 'pack') await refreshMovement()
}
const activityOpen = ref(false)
const recentBoxes = shallowRef<Container[]>([])
const recentLocations = shallowRef<Location[]>([])
const recentItems = shallowRef<CatalogueItem[]>([])
const recentUnavailable = ref(false)
const recentLoading = ref(true)
let recentQueue: Promise<void> = Promise.resolve()
function applyRecents(data: LocalInventory['RecentViews'] | V2['RecentViews']) {
  if (candidate.value) {
    for (const row of data.items) validateItem(row)
    if ([...data.boxes, ...data.locations].some(row => row.groupId !== props.groupId)) throw new Error('Unexpected recent scope')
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
      const result = body ? await props.inventory.recordRecentView(body) : await props.inventory.recentViews()
      if (active) applyRecents(result.data)
    } catch (cause) {
      if (!active) return
      if (cause instanceof LocalApiError && cause.status === 401) failed(cause)
      else recentUnavailable.value = true
    } finally {
      if (active) recentLoading.value = false
    }
  })
}
function rememberLocation(record: Location) {
  queueRecent({ kind: 'location', resourceId: record.id })
}
const query = ref('')
const packQuery = ref('')
const boxFilter = ref('')
const searchTerm = computed({
  get: () => task.value === 'pack' ? packQuery.value : query.value,
  set: value => { if (task.value === 'pack') packQuery.value = value; else query.value = value },
})
function submitSearch() {
  if (task.value === 'pack') {
    const term = packQuery.value.trim()
    if (term.length > 200) { error.value = 'Search must be 200 characters or fewer.'; return }
    boxFilter.value = term
    void browse()
  } else void search()
}
const searchScanner = ref(false)
const scannerAutoStart = ref(false)
const searchInput = ref<HTMLInputElement | null>(null)
const searchTrigger = ref<HTMLButtonElement | null>(null)
function openSearchScanner() {
  if (blockedNavigation() || (task.value !== 'find' && task.value !== 'pack')) return
  searchTrigger.value?.focus()
  ++routeGeneration
  setRoute({ kind: 'scanner', groupId: props.groupId, page: task.value })
  scannerAutoStart.value = true
  searchScanner.value = true
}
function closeSearchScanner() {
  if (!searchScanner.value) return
  searchScanner.value = false
  scannerAutoStart.value = false
  if (task.value === 'find' && barcodeCode.value) setRoute({ kind: 'barcode', groupId: props.groupId, code: barcodeCode.value })
  else if (task.value === 'find' || task.value === 'pack') workspace(task.value)
}
function focusSearch(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k' && searchInput.value && !document.querySelector('dialog[open]')) {
    event.preventDefault()
    searchInput.value.focus()
  }
}
function searchResolved(value: LocalInventory['LabelResolution']) {
  closeSearchScanner()
  if (value.kind === 'container') {
    if (task.value === 'pack') void openBox(value.container.id)
    else openLabelBox(value.container.id)
  }
  else openManager('locations', null, value.location)
}
function barcodeScanned(code: string) {
  if (task.value !== 'find' || !searchScanner.value || !isStoredBarcode(code)) return
  void searchBarcode(code)
}
const submitted = ref('')
const barcodeCode = ref('')
const barcodeDefinitions = shallowRef<LocalInventory['CatalogueItemPage'] | V2['CatalogueItemPage'] | null>(null)
const barcodeCreating = ref(false)
const view = ref<'boxes' | 'search'>('boxes')
const boxes = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const matches = shallowRef<LocalInventory['SearchMatchPage'] | V2['SearchMatchPage'] | null>(null)
const described = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const selected = shallowRef<Container | null>(null)
const placements = shallowRef<LocalInventory['PlacementPage'] | V2['PlacementPage'] | null>(null)
const locations = shallowRef<Location[]>([])
const catalogue = shallowRef<CatalogueItem[]>([])
const lookupLimited = ref(false)
const loading = ref(false)
const detailLoading = ref(false)
const error = ref('')
const lookupError = ref('')
const form = shallowRef<{ container: Container | null } | null>(null)
const lookupLoading = ref(true)
const manager = ref<'locations' | 'catalogue' | null>(null)
const managerEditing = ref(false)
const task = ref<'find' | 'pack' | 'labels' | 'settings'>('find')
const warrantyRoute = shallowRef<WarrantyPolicyRoute | null>(null)
const stockViewRoute = shallowRef<StockViewRoute | null>(null)
const productionRoute = shallowRef<ProductionRoute | null>(null)
const returnStockView = shallowRef<StockViewRoute | null>(null)
const initialLocation = shallowRef<Location | null>(null)
const scanPlacement = ref<'box' | 'location' | null>(null)
const packingEntry = ref(false)
const boxAction = ref<BoxAction | null>(null)
const editingItem = shallowRef<CatalogueItem | null>(null)
const boxItemEditor = shallowRef<CatalogueItem | null>(null)
const initialItemDetails = ref(false)
const initialItemId = ref('')
const initialStockId = ref('')
const initialItemSection = ref<ItemSection>('stock')
const initialStockAction = ref<StockAction | undefined>()
const initialReferenceAction = ref<ReferenceAction | undefined>()
const initialCreate = ref(false)
let referenceReturn: LocalRoute | null = null
const managerInstance = ref(0)
const routeError = ref('')
const routeLoading = ref(false)
const routeNotice = ref('')
let acceptedHash = ''
let routeGeneration = 0

function blockedNavigation() {
  return !!form.value || !!movement.value || !!scanPlacement.value || !!boxItemEditor.value || managerEditing.value || barcodeCreating.value ||
    preferencesSaving.value || !!packingSwitch.value || (packingBusy.value && packing.value !== null) ||
    !!document.querySelector('dialog[open][data-close-blocked="true"]')
}
function setRoute(route: LocalRoute, replace = false) {
  const hash = localRouteHash(route)
  if (window.location.hash !== hash) {
    if (replace) window.history.replaceState(null, '', hash)
    else window.history.pushState(null, '', hash)
  }
  acceptedHash = hash
  routeNotice.value = ''
}
function workspace(page: Workspace) {
  productionRoute.value = null
  stockViewRoute.value = null
  returnStockView.value = null
  warrantyRoute.value = null
  referenceReturn = null
  boxAction.value = null
  packingEntry.value = false
  ++routeGeneration
  routeError.value = ''
  routeLoading.value = false
  setRoute({ kind: 'workspace', page })
}
function resource(kind: Resource, id: string) {
  activityOpen.value = false
  referenceReturn = null
  boxAction.value = null
  packingEntry.value = false
  ++routeGeneration
  routeError.value = ''
  routeLoading.value = false
  setRoute({ kind: 'resource', groupId: props.groupId, resource: kind, id })
}
function packingLink(id: string) {
  return localRouteHash({ kind: 'task', action: 'pack-box', groupId: props.groupId, id })
}
function packingRoute(id: string) {
  activityOpen.value = false
  boxAction.value = null
  ++routeGeneration
  routeError.value = ''
  routeLoading.value = false
  packingEntry.value = true
  task.value = 'pack'
  setRoute({ kind: 'task', action: 'pack-box', groupId: props.groupId, id })
}
function boxActionRoute(id: string, operation: BoxAction) {
  ++routeGeneration
  routeError.value = ''
  routeLoading.value = false
  packingEntry.value = false
  boxAction.value = operation
  setRoute({ kind: 'task', action: 'box-action', operation, groupId: props.groupId, id })
}
function closeBoxAction() {
  if (!boxAction.value || !selected.value) return
  if (activityOpen.value) boxActivityRoute(selected.value.id)
  else resource('boxes', selected.value.id)
}
function labelOpenChanged(open: boolean) {
  if (open && selected.value && !blockedNavigation()) boxActionRoute(selected.value.id, 'print-label')
  else if (!open && boxAction.value === 'print-label') closeBoxAction()
}
function startPlacement(order: 'box' | 'location', syncRoute = true) {
  if (blockedNavigation()) return
  if (syncRoute) {
    ++routeGeneration
    setRoute({ kind: 'task', action: order === 'box' ? 'place-box-first' : 'place-location-first', groupId: props.groupId })
  }
  scanPlacement.value = order
}
function referenceActionRoute(kind: 'locations' | 'catalogue', id: string, operation: ReferenceAction) {
  const route: LocalRoute | null = kind === 'locations'
    ? operation === 'edit' || operation === 'print-label'
      ? { kind: 'task', action: 'location-action', groupId: props.groupId, id, operation } : null
    : operation === 'edit' || operation === 'edit-text'
      ? { kind: 'task', action: 'item-action', groupId: props.groupId, id, operation } : null
  if (!route) return
  if (!referenceReturn) {
    const previous = parseLocalRoute(acceptedHash)
    referenceReturn = previous && localRouteHash(previous) !== localRouteHash(route)
      ? previous : { kind: 'resource', resource: kind === 'locations' ? 'locations' : 'items', groupId: props.groupId, id }
  }
  setRoute(route)
}
function creationRoute(resource: Resource) {
  ++routeGeneration
  const route: LocalRoute = { kind: 'create', groupId: props.groupId, resource }
  if (!referenceReturn) {
    const previous = parseLocalRoute(acceptedHash)
    referenceReturn = previous && localRouteHash(previous) !== localRouteHash(route)
      ? previous : { kind: 'workspace', page: resource === 'boxes' ? 'pack' : resource }
  }
  setRoute(route)
}
function referenceCreate(kind: 'locations' | 'catalogue') {
  creationRoute(kind === 'locations' ? 'locations' : 'items')
}
function closeReferenceAction() {
  initialCreate.value = false
  initialStockAction.value = undefined
  initialReferenceAction.value = undefined
  const previous = referenceReturn
  referenceReturn = null
  if (previous) setRoute(previous)
}
function stockActionRoute(itemId: string, placementId: string, operation: StockAction) {
  const route: LocalRoute = { kind: 'stock', groupId: props.groupId, itemId, placementId, operation }
  if (!referenceReturn) {
    const previous = parseLocalRoute(acceptedHash)
    referenceReturn = previous && localRouteHash(previous) !== localRouteHash(route)
      ? previous : { kind: 'stock', groupId: props.groupId, itemId, placementId }
  }
  setRoute(route)
}
function itemSectionRoute(itemId: string, section: ItemSection) {
  initialItemSection.value = section
  initialStockId.value = ''
  initialStockAction.value = undefined
  if (section === 'stock') resource('items', itemId)
  else setRoute({ kind: 'section', groupId: props.groupId, resource: 'items', id: itemId, section })
}
function boxActivityRoute(id: string) {
  ++routeGeneration
  packingEntry.value = false
  boxAction.value = null
  activityOpen.value = true
  setRoute({ kind: 'section', groupId: props.groupId, resource: 'boxes', id, section: 'activity' })
}
function selectBoxSection(open: boolean) {
  const box = selected.value
  if (!box || blockedNavigation()) return
  if (open) boxActivityRoute(box.id)
  else resource('boxes', box.id)
}
async function refreshBoxInSection(id: string, activity: boolean) {
  const hash = acceptedHash
  await openBox(id, 1, !activity)
  if (activity && active && acceptedHash === hash && selected.value?.id === id && !routeError.value) {
    activityOpen.value = true
  }
}
function stockRoute(itemId: string, placementId: string) {
  initialItemSection.value = 'stock'
  if (placementId) setRoute({ kind: 'stock', groupId: props.groupId, itemId, placementId })
  else {
    initialStockId.value = ''
    resource('items', itemId)
  }
}
function managerRoute(id: string) {
  initialItemSection.value = 'stock'
  initialStockAction.value = undefined
  initialStockId.value = ''
  initialReferenceAction.value = undefined
  if (manager.value === 'catalogue') {
    if (id) resource('items', id)
    else workspace('items')
  } else if (manager.value === 'locations') {
    if (id) resource('locations', id)
    else workspace('locations')
  }
}
async function restoreRoute(force = false) {
  const hash = window.location.hash
  if (!force && hash === acceptedHash) return
  if (!force && blockedNavigation()) {
    // The previous history entry may be another route. Return to the
    // accepted view without discarding an in-memory action or replay key.
    window.history.pushState(null, '', acceptedHash || '#/find')
    routeNotice.value = 'Finish or cancel the current action before navigating.'
    return
  }
  acceptedHash = hash
  referenceReturn = null
  const route = parseLocalRoute(hash)
  const request = ++routeGeneration
  routeError.value = ''
  routeNotice.value = ''
  routeLoading.value = false
  packingEntry.value = false
  boxAction.value = null
  searchScanner.value = false
  scannerAutoStart.value = false
  ++viewGeneration
  loading.value = false
  closeManager(false, false)
  closeBox()
  task.value = 'find'
  productionRoute.value = null
  stockViewRoute.value = null
  returnStockView.value = null
  warrantyRoute.value = null
  query.value = ''
  packQuery.value = ''
  boxFilter.value = ''
  submitted.value = ''
  barcodeCode.value = ''
  barcodeDefinitions.value = null
  barcodeCreating.value = false
  boxes.value = null
  matches.value = null
  described.value = null
  if (!route) {
    routeError.value = 'This BoxTrack link is not valid.'
    return
  }
  if (route.kind === 'workspace') {
    setRoute(route, true)
    if (route.page === 'pack') { task.value = 'pack'; void browse() }
    else if (route.page === 'locations') openManager('locations', null, null, false, false)
    else if (route.page === 'items') openManager('catalogue', null, null, false, false)
    else if (route.page === 'labels' || route.page === 'settings') task.value = route.page
    return
  }
  if (route.groupId !== props.groupId) {
    routeError.value = 'This link belongs to a different household.'
    return
  }
  if (route.kind === 'production') { productionRoute.value = route; return }
  if (route.kind === 'stock-view') { stockViewRoute.value = route; return }
  if (route.kind === 'barcode') {
    void searchBarcode(route.code, 1, 1, !!route.create)
    return
  }
  if (route.kind === 'warranty-policy') {
    task.value = 'settings'
    warrantyRoute.value = route
    return
  }
  if (route.kind === 'scanner') {
    task.value = route.page
    scannerAutoStart.value = false
    searchScanner.value = true
    if (route.page === 'pack') void browse()
    return
  }
  if (route.kind === 'section') {
    if (route.resource === 'items') {
      openManager('catalogue', null, null, true, false, route.id,
        undefined, '', undefined, false, route.section)
    } else {
      await openBox(route.id, 1, false)
      if (active && request === routeGeneration && selected.value?.id === route.id && !routeError.value) activityOpen.value = true
    }
    return
  }
  if (route.kind === 'create') {
    if (route.resource === 'boxes') {
      task.value = 'pack'
      await browse()
      if (active && request === routeGeneration && acceptedHash === hash && !blockedNavigation()) startForm(null)
    } else {
      openManager(route.resource === 'locations' ? 'locations' : 'catalogue',
        null, null, false, false, '', undefined, '', undefined, true)
    }
    return
  }
  if (route.kind === 'stock') {
    if (route.operation) referenceReturn = { kind: 'stock', groupId: props.groupId, itemId: route.itemId, placementId: route.placementId }
    openManager('catalogue', null, null, true, false, route.itemId, undefined, route.placementId, route.operation)
    return
  }
  if (route.kind === 'task') {
    if (route.action === 'pack-box') {
      task.value = 'pack'
      packingEntry.value = true
      void openBox(route.id, 1, false)
    } else if (route.action === 'box-action') {
      await openBox(route.id, 1, false)
      if (!active || request !== routeGeneration || selected.value?.id !== route.id || routeError.value) return
      const box = selected.value
      boxAction.value = route.operation
      if (route.operation === 'edit') startForm(box)
      else if (route.operation === 'move') startMovement({ kind: 'relocate', box })
      // Printing opens a preview only. Confirmation entry deliberately
      // requires the existing fresh-status gate before opening its form.
    } else if (route.action === 'item-action') {
      referenceReturn = { kind: 'resource', resource: 'items', groupId: props.groupId, id: route.id }
      openManager('catalogue', null, null, true, false, route.id, route.operation)
    } else if (route.action === 'location-action') {
      routeLoading.value = true
      try {
        const result = await props.inventory.resolveLabel(labelCode('location', { groupId: props.groupId, id: route.id }))
        if (!active || request !== routeGeneration) return
        if (result.data.kind !== 'location' || result.data.location.id !== route.id ||
            result.data.location.groupId !== props.groupId) throw new Error('Unexpected location')
        referenceReturn = { kind: 'resource', resource: 'locations', groupId: props.groupId, id: route.id }
        openManager('locations', null, result.data.location, false, false, '', route.operation)
      } catch (cause) {
        if (active && cause instanceof LocalApiError && cause.status === 401) failed(cause)
        else if (active && request === routeGeneration) routeError.value = 'Location could not be opened. It may be unavailable or inaccessible.'
      } finally {
        if (active && request === routeGeneration) routeLoading.value = false
      }
    } else {
      openManager('locations', null, null, false, false)
      startPlacement(route.action === 'place-box-first' ? 'box' : 'location', false)
    }
    return
  }
  if (route.resource === 'boxes') { void openBox(route.id, 1, false); return }
  if (route.resource === 'items') {
    openManager('catalogue', null, null, true, false, route.id)
    return
  }
  // Resolve the exact location using the existing authorized identity
  // lookup, not a potentially incomplete paginated name cache.
  routeLoading.value = true
  try {
    const result = await props.inventory.resolveLabel(labelCode('location', { groupId: props.groupId, id: route.id }))
    if (!active || request !== routeGeneration) return
    if (result.data.kind !== 'location' || result.data.location.id !== route.id ||
        result.data.location.groupId !== props.groupId) throw new Error('Unexpected location')
    openManager('locations', null, result.data.location, false, false)
  } catch (cause) {
    if (active && cause instanceof LocalApiError && cause.status === 401) failed(cause)
    else if (active && request === routeGeneration) routeError.value = 'Location could not be opened. It may be unavailable or inaccessible.'
  } finally {
    if (active && request === routeGeneration) routeLoading.value = false
  }
}
function historyChanged() { void restoreRoute() }
function beforeUnload(event: BeforeUnloadEvent) {
  if (blockedNavigation()) { event.preventDefault(); event.returnValue = '' }
}
const returnBoxId = ref<string | null>(null)
const returnSearch = ref<string | null>(null)
const returnBarcode = ref<string | null>(null)
const movement = shallowRef<{ kind: 'pack'; box: Container } | { kind: 'relocate'; box: Container } | { kind: 'confirm'; box: Container } | { kind: 'transfer'; placement: Placement; itemName: string } | null>(null)
let lookupGeneration = 0
let active = true
let viewGeneration = 0
let detailGeneration = 0

function failed(cause: unknown) {
  if (!active) return
  if (cause instanceof LocalApiError && cause.status === 401) {
    // Invalidate every outstanding request, not just the failed request.
    active = false
    form.value = null
    manager.value = null
    movement.value = null
    scanPlacement.value = null
    boxes.value = null
    matches.value = null
    described.value = null
    packing.value = null
    packingSwitch.value = null
    preferences.value = null
    recentBoxes.value = []
    recentLocations.value = []
    recentItems.value = []
    selected.value = null
    placements.value = null
    locations.value = []
    catalogue.value = []
    query.value = ''
    submitted.value = ''
    barcodeCode.value = ''
    barcodeDefinitions.value = null
    barcodeCreating.value = false
    emit('expired')
  } else {
    error.value = cause instanceof LocalApiError ? cause.message : 'Inventory could not be loaded. Try again.'
  }
}

function locationName(id: string | null | undefined) {
  if (!id) return 'Location not assigned'
  return locationPath(id, locations.value)
}
function validateItem(row: PackingItem) {
  if (row.groupId !== props.groupId) throw new Error('Unexpected item scope')
  assertPackingItem(row, candidate.value)
}
function validateMatch(row: PackingMatch) {
  validateItem(row.item)
  assertPackingMatch(row, candidate.value)
  if (row.placement.groupId !== props.groupId || row.placement.itemId !== row.item.id ||
      (row.container ? row.container.groupId !== props.groupId || row.container.id !== row.placement.containerId : !!row.placement.containerId))
    throw new Error('Unexpected stock scope')
}
function validateBoxPlacement(row: Placement, boxId: string) {
  if (row.groupId !== props.groupId || row.containerId !== boxId || typeof row.quantity === 'number')
    throw new Error('Unexpected candidate box stock')
  quantityText(row.quantity)
  const item = catalogue.value.find(entry => entry.id === row.itemId)
  if (item && catalogueBasis(item) !== row.quantity.unit) throw new Error('Unexpected stock basis')
}
function itemName(id: string) {
  return catalogue.value.find(item => item.id === id)?.name ?? 'Item name unavailable'
}
function physicalDescription(box: Container) {
  return [box.size, box.containerType, box.bodyColor, box.lidColor ? box.lidColor + ' lid' : null].filter(Boolean).join(' · ')
}
function contentsDescription(box: Container) {
  return box.contentsStatus === null ? 'Contents status not recorded' : ({ unknown: 'Contents unknown', summary: 'Summary only', partial: 'Partially itemized', itemized: 'Itemized' } as const)[box.contentsStatus]
}
function qrDescription(box: Container) {
  return box.qrStatus === 'labelled' ? 'Labelled' : box.qrStatus === 'unlabelled' ? 'Unlabelled' : 'Label status not recorded'
}

// No individual location/catalogue lookup API yet. Read bounded pages for
// display names, separately from authoritative result pagination. Never
// call an absent name an absent record or an empty box.
async function lookupNames<T>(read: (page: { page: number; pageSize: number }) =>
  Promise<{ data: T[]; meta: LocalInventory['PageMeta'] }>): Promise<T[]> {
  const records: T[] = []
  for (let page = 1; page <= 100 && active; page++) {
    const result = await read({ page, pageSize: 200 })
    if (!active) return []
    records.push(...result.data)
    if (result.meta.page * result.meta.pageSize >= result.meta.totalCount) return records
    if (page === 100) lookupLimited.value = true
  }
  return records
}
async function loadLookups() {
  findArtwork.clearItemPlaces()
  const request = ++lookupGeneration
  lookupLoading.value = true
  lookupError.value = ''
  lookupLimited.value = false
  try {
    const [rooms, items] = await Promise.all([
      lookupNames(props.inventory.locations), lookupNames<CatalogueItem>(props.inventory.catalogue),
    ])
    if (!active || request !== lookupGeneration) return
    if (candidate.value) {
      for (const row of items) validateItem(row)
      if (rooms.some(row => row.groupId !== props.groupId)) throw new Error('Unexpected location scope')
    }
    locations.value = rooms
    catalogue.value = items
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) failed(cause)
    else if (request === lookupGeneration) lookupError.value = 'Some location or item names could not be loaded. Refresh the page to retry.'
  } finally {
    if (active && request === lookupGeneration) lookupLoading.value = false
  }
}

function contentsPage(page: number) {
  if (selected.value) void openBox(selected.value.id, page)
}
function itemResultsPage(page: number) {
  if (barcodeCode.value) void searchBarcode(barcodeCode.value, page, barcodeDefinitions.value?.meta.page ?? 1)
  else if (described.value) void search(page, described.value.meta.page, submitted.value)
}
function boxResultsPage(page: number) {
  if (matches.value) void search(matches.value.meta.page, page, submitted.value)
}

function openManager(kind: 'locations' | 'catalogue', item: CatalogueItem | null = null, location: Location | null = null, details = false, syncRoute = true, detailId = '', action?: ReferenceAction, stockId = '', stockAction?: StockAction, create = false, itemSection: ItemSection = 'stock') {
  if (form.value || movement.value || scanPlacement.value || managerEditing.value || packingBusy.value && packing.value !== null) return
  ++viewGeneration
  returnBoxId.value = item || detailId ? selected.value?.id ?? null : null
  returnSearch.value = (item || detailId) && view.value === 'search' ? submitted.value : null
  returnBarcode.value = returnSearch.value && barcodeCode.value ? barcodeCode.value : null
  closeBox()
  loading.value = false
  if (location) rememberLocation(location)
  editingItem.value = item
  initialItemDetails.value = details
  initialItemId.value = details ? item?.id ?? detailId : ''
  initialStockId.value = stockId
  initialItemSection.value = itemSection
  initialStockAction.value = stockAction
  initialReferenceAction.value = action
  initialCreate.value = create
  initialLocation.value = location
  manager.value = kind
  ++managerInstance.value
  if (syncRoute) {
    if (location) resource('locations', location.id)
    else if (details && initialItemId.value && stockId) stockRoute(initialItemId.value, stockId)
    else if (details && initialItemId.value) resource('items', initialItemId.value)
    else workspace(kind === 'catalogue' ? 'items' : 'locations')
  }
}
function openStockView(view: StockViewRoute['view'] = 'all', itemId?: string) {
  if (blockedNavigation()) return
  productionRoute.value = null
  if (manager.value) closeManager(false, false)
  closeBox()
  task.value = 'find'
  submitted.value = ''
  query.value = ''
  barcodeCode.value = ''
  barcodeDefinitions.value = null
  returnStockView.value = null
  stockViewRoute.value = { kind: 'stock-view', groupId: props.groupId, view, ...(itemId ? { itemId } : {}) }
  setRoute(stockViewRoute.value)
}
function changeStockView(route: StockViewRoute) {
  if (route.groupId !== props.groupId || blockedNavigation()) return
  stockViewRoute.value = route
  setRoute(route)
}
function openStockViewItem(itemId: string, placementId: string) {
  if (blockedNavigation() || !stockViewRoute.value) return
  returnStockView.value = stockViewRoute.value
  stockViewRoute.value = null
  viewItem(itemId, placementId)
}
function viewItem(itemId: string, placementId: string) {
  openManager('catalogue', null, null, true, true, itemId, undefined, placementId)
}
function editItem(id: string) {
  const item = catalogue.value.find(record => record.id === id)
  if (item && !blockedNavigation()) boxItemEditor.value = item
}
async function refreshEditedBoxItem() {
  const id = selected.value?.id
  const generation = detailGeneration
  closeReferenceAction()
  boxItemEditor.value = null
  await loadLookups()
  if (active && id && !boxItemEditor.value && generation === detailGeneration && selected.value?.id === id) await openBox(id)
}
function closeBoxItemEditor() {
  closeReferenceAction()
  boxItemEditor.value = null
}
function closeManager(restore = true, refresh = true) {
  const id = returnBoxId.value
  const term = returnSearch.value
  const code = returnBarcode.value
  manager.value = null
  editingItem.value = null
  initialItemDetails.value = false
  initialItemId.value = ''
  initialStockId.value = ''
  initialItemSection.value = 'stock'
  initialStockAction.value = undefined
  initialReferenceAction.value = undefined
  initialCreate.value = false
  initialLocation.value = null
  managerEditing.value = false
  returnBoxId.value = null
  returnSearch.value = null
  returnBarcode.value = null
  if (refresh) void loadLookups()
  if (restore && returnStockView.value) {
    stockViewRoute.value = returnStockView.value
    returnStockView.value = null
    setRoute(stockViewRoute.value)
    return
  }
  if (!restore) returnStockView.value = null
  if (restore) {
    if (!id) workspace(task.value === 'pack' ? 'pack' : 'find')
    if (code) void searchBarcode(code)
    else if (term) void search(1, 1, term)
    else void browse()
    if (id) void openBox(id)
  }
}
function openWarrantyPolicies(policyId?: string, operation?: 'new' | 'edit') {
  const route: WarrantyPolicyRoute = { kind: 'warranty-policy', groupId: props.groupId, ...(policyId ? { policyId } : {}), ...(operation ? { operation } : {}) }
  task.value = 'settings'
  warrantyRoute.value = route
  setRoute(route)
}
function openProduction(route: ProductionRoute) {
  if (route.groupId !== props.groupId) return
  productionRoute.value = route
  stockViewRoute.value = null
  returnStockView.value = null
  task.value = 'find'
  setRoute(route)
}
function navigate(destination: 'search' | 'boxes' | 'locations' | 'catalogue' | 'labels' | 'settings') {
  if (blockedNavigation()) return
  productionRoute.value = null
  stockViewRoute.value = null
  returnStockView.value = null
  searchScanner.value = false
  if (barcodeCode.value) {
    ++viewGeneration
    loading.value = false
  }
  barcodeCode.value = ''
  barcodeDefinitions.value = null
  if (manager.value) closeManager(false)
  if (destination === 'locations' || destination === 'catalogue') openManager(destination)
  else if (destination === 'settings') { workspace('settings'); closeBox(); task.value = 'settings'; void loadPreferences() }
  else if (destination === 'labels') { workspace('labels'); closeBox(); task.value = 'labels' }
  else if (destination === 'boxes') { workspace('pack'); task.value = 'pack'; packQuery.value = ''; boxFilter.value = ''; void browse() }
  else {
    workspace('find')
    task.value = 'find'
    closeBox()
    view.value = 'search'
    // Show the find workspace even before a search is submitted.
    if (query.value.trim()) void search()
    else {
      ++viewGeneration
      loading.value = false
      boxes.value = null
      matches.value = null
      described.value = null
      submitted.value = ''
    }
  }
}

function openLocationBox(id: string) { closeManager(false); openLabelBox(id) }
function openLabelBox(id: string) { task.value = 'find'; void openBox(id) }
function finishPlacement() {
  scanPlacement.value = null
  closeManager(false, false)
  openManager('locations')
  void loadLookups()
}
function startMovement(action: NonNullable<typeof movement.value>) {
  if (action.kind === 'relocate' || action.kind === 'confirm') {
    boxActionRoute(action.box.id, action.kind === 'relocate' ? 'move' : 'confirm-location')
  } else if (action.kind === 'transfer') {
    stockActionRoute(action.placement.itemId, action.placement.id, 'move')
  }
  ++viewGeneration
  ++detailGeneration
  loading.value = false
  detailLoading.value = false
  error.value = ''
  movement.value = action
}
async function reviewPacking() {
  await loadPacking()
  await refreshMovement()
}
async function refreshMovement() {
  const current = movement.value
  const detailId = selected.value?.id
  const term = submitted.value
  const wasSearch = view.value === 'search'
  const wasActivity = activityOpen.value
  movement.value = null
  if (!active || !current) return
  if (current.kind === 'transfer') closeReferenceAction()
  if (detailId && (current.kind === 'pack' || current.kind === 'relocate' || current.kind === 'confirm')) {
    if (wasActivity && current.kind !== 'pack') boxActivityRoute(detailId)
    else resource('boxes', detailId)
  }
  // Replay snapshots are historical, not necessarily the current state.
  // Read current records instead of treating mutation response as a list.
  const refresh = wasSearch ? (barcodeCode.value ? searchBarcode(barcodeCode.value) : search(1, 1, term)) : browse()
  const request = viewGeneration
  const detail = detailGeneration
  await refresh
  if (active && !movement.value && !manager.value && !form.value && request === viewGeneration && detail === detailGeneration && detailId) {
    await refreshBoxInSection(detailId, wasActivity && current.kind !== 'pack')
  }
}
function cancelMovement() {
  if (movement.value?.kind === 'transfer') closeReferenceAction()
  movement.value = null
  closeBoxAction()
}

function startForm(container: Container | null) {
  if (container) boxActionRoute(container.id, 'edit')
  else creationRoute('boxes')
  ++viewGeneration
  ++detailGeneration
  loading.value = false
  detailLoading.value = false
  error.value = ''
  form.value = { container }
}

async function saved(box: Container) {
  if (!active) return
  const wasActivity = activityOpen.value
  if (form.value && !form.value.container) closeReferenceAction()
  form.value = null
  closeBoxAction()
  // Refresh browse data and then display the authoritative record.
  const refreshing = browse()
  const request = viewGeneration
  const detail = detailGeneration
  await refreshing
  if (active && !form.value && request === viewGeneration && detail === detailGeneration) await refreshBoxInSection(box.id, wasActivity)
}
function cancelForm() {
  if (form.value && !form.value.container) closeReferenceAction()
  form.value = null
  closeBoxAction()
  if (!selected.value && !boxes.value && !matches.value) void browse()
}
async function review(id: string | null) {
  if (form.value && !form.value.container) closeReferenceAction()
  form.value = null
  closeBoxAction()
  if (id) await openBox(id)
  else await browse()
}

function boxPhotoChanged(before: number, after: number) {
  if (!selected.value) return
  if (selected.value.version === before) selected.value = { ...selected.value, version: after }
  else void openBox(selected.value.id)
  void loadLookups()
}

function closeBox() {
  packingSwitch.value = null
  activityOpen.value = false
  ++detailGeneration
  selected.value = null
  placements.value = null
  detailLoading.value = false
  error.value = ''
}

async function browse(page = 1) {
  closeBox()
  const request = ++viewGeneration
  view.value = 'boxes'
  submitted.value = ''
  barcodeCode.value = ''
  barcodeDefinitions.value = null
  matches.value = null
  described.value = null
  boxes.value = null
  loading.value = true
  try {
    const result = await props.inventory.containers({ page, pageSize: 24, ...(task.value === 'pack' && boxFilter.value ? { q: boxFilter.value } : {}) })
    if (active && request === viewGeneration) {
      if (candidate.value && result.data.some(row => row.groupId !== props.groupId)) throw new Error('Unexpected box scope')
      boxes.value = result
    }
  } catch (cause) {
    if (active && (request === viewGeneration || cause instanceof LocalApiError && cause.status === 401)) failed(cause)
  } finally {
    if (active && request === viewGeneration) loading.value = false
  }
}

async function search(itemPage = 1, boxPage = 1, term = query.value.trim()) {
  closeSearchScanner()
  if (barcodeCode.value) workspace('find')
  barcodeCode.value = ''
  barcodeDefinitions.value = null
  if (!term) { await browse(); return }
  if (term.length > 200) { error.value = 'Search must be 200 characters or fewer.'; return }
  closeBox()
  const request = ++viewGeneration
  submitted.value = term
  view.value = 'search'
  matches.value = null
  described.value = null
  boxes.value = null
  loading.value = true
  try {
    const [items, containers] = await Promise.all([
      props.inventory.search({ q: term, page: itemPage, pageSize: 24 }),
      props.inventory.containers({ q: term, page: boxPage, pageSize: 24 }),
    ])
    if (active && request === viewGeneration) {
      if (candidate.value) {
        for (const row of items.data) validateMatch(row)
        if (containers.data.some(row => row.groupId !== props.groupId)) throw new Error('Unexpected box scope')
      }
      matches.value = items
      described.value = containers
    }
  } catch (cause) {
    if (active && (request === viewGeneration || cause instanceof LocalApiError && cause.status === 401)) failed(cause)
  } finally {
    if (active && request === viewGeneration) loading.value = false
  }
}

async function searchBarcode(code: string, stockPage = 1, definitionPage = 1, create = false) {
  if (!isStoredBarcode(code) || !active) return
  closeSearchScanner()
  closeBox()
  task.value = 'find'
  const request = ++viewGeneration
  ++routeGeneration
  setRoute({ kind: 'barcode', groupId: props.groupId, code, ...(create ? { create: true as const } : {}) })
  query.value = code
  submitted.value = code
  barcodeCode.value = code
  barcodeDefinitions.value = null
  barcodeCreating.value = false
  view.value = 'search'
  matches.value = null
  described.value = null
  boxes.value = null
  loading.value = true
  try {
    const [stock, definitions] = await Promise.all([
      props.inventory.stockByBarcode({ q: code, page: stockPage, pageSize: 24 }),
      props.inventory.catalogueByBarcode({ q: code, page: definitionPage, pageSize: 24 }),
    ])
    if (active && request === viewGeneration) {
      if (candidate.value) {
        for (const row of definitions.data) validateItem(row)
        for (const row of stock.data) validateMatch(row)
      }
      if (definitions.data.some(row => row.groupId !== props.groupId || row.upc !== code) ||
          stock.data.some(row => row.item.groupId !== props.groupId || row.item.upc !== code ||
            row.placement.groupId !== props.groupId || row.placement.itemId !== row.item.id ||
            !positivePackingAmount(row.placement.quantity) || (row.container && row.container.groupId !== props.groupId))) {
        throw new Error('Unexpected barcode matches')
      }
      matches.value = stock
      barcodeDefinitions.value = definitions
      if (create) {
        if (definitions.meta.totalCount === 0 && stock.meta.totalCount === 0) barcodeCreating.value = true
        else {
          setRoute({ kind: 'barcode', groupId: props.groupId, code })
          routeNotice.value = 'This barcode already has matching records. Choose an existing item.'
        }
      }
    }
  } catch (cause) {
    if (active && (request === viewGeneration || cause instanceof LocalApiError && cause.status === 401)) failed(cause)
  } finally {
    if (active && request === viewGeneration) loading.value = false
  }
}
function createBarcodeItem() {
  if (blockedNavigation() || !barcodeCode.value || barcodeDefinitions.value?.meta.totalCount !== 0 ||
      matches.value?.meta.totalCount !== 0) return
  setRoute({ kind: 'barcode', groupId: props.groupId, code: barcodeCode.value, create: true })
  barcodeCreating.value = true
}
function closeBarcodeCreation() {
  barcodeCreating.value = false
  if (barcodeCode.value) setRoute({ kind: 'barcode', groupId: props.groupId, code: barcodeCode.value })
}
function createdBarcodeItem(record: CatalogueItem) {
  if (!active || !barcodeCreating.value) return
  closeBarcodeCreation()
  if (record.groupId !== props.groupId || record.upc !== barcodeCode.value) {
    error.value = 'Creation response did not match this code. Review existing records before repeating.'
    return
  }
  openManager('catalogue', record, null, true)
}
function reviewBarcodeCreation() {
  closeBarcodeCreation()
  if (barcodeCode.value) void searchBarcode(barcodeCode.value)
}

async function openBox(id: string, page = 1, syncRoute = true) {
  if (syncRoute && !((packingEntry.value || boxAction.value || activityOpen.value) && selected.value?.id === id)) resource('boxes', id)
  const request = ++detailGeneration
  selected.value = null
  placements.value = null
  detailLoading.value = true
  error.value = ''
  try {
    const [box, contents] = await Promise.all([
      props.inventory.container(id), props.inventory.placements(id, { page, pageSize: 24 }),
    ])
    if (active && request === detailGeneration) {
      if (box.data.id !== id || box.data.groupId !== props.groupId) throw new Error('Unexpected box')
      if (candidate.value) for (const row of contents.data) validateBoxPlacement(row, id)
      selected.value = box.data
      if (page === 1) queueRecent({ kind: 'container', resourceId: box.data.id })
      placements.value = contents
    }
  } catch (cause) {
    if (active && cause instanceof LocalApiError && cause.status === 401) failed(cause)
    else if (active && request === detailGeneration) {
      routeError.value = 'Box could not be opened. It may be unavailable or inaccessible.'
    }
  } finally {
    if (active && request === detailGeneration) detailLoading.value = false
  }
}

function backToResults() {
  closeBox()
  if (task.value === 'find' && barcodeCode.value) void searchBarcode(barcodeCode.value)
  else workspace(task.value === 'pack' ? 'pack' : 'find')
  if (task.value === 'pack' && !boxes.value) void browse()
}
onMounted(() => {
  void restoreRoute(true)
  void loadPacking(); void loadPreferences(); queueRecent(); void loadLookups()
  window.addEventListener('keydown', focusSearch)
  window.addEventListener('popstate', historyChanged)
  window.addEventListener('hashchange', historyChanged)
  window.addEventListener('beforeunload', beforeUnload)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', focusSearch)
  window.removeEventListener('popstate', historyChanged)
  window.removeEventListener('hashchange', historyChanged)
  window.removeEventListener('beforeunload', beforeUnload)
  active = false; ++viewGeneration; ++detailGeneration; ++routeGeneration
})
</script>

<template>
  <div class="app-layout">
    <aside class="sidebar">
      <div class="logo"><div class="logo-icon"><LocalIcon name="brand" /></div><span>BoxTrack</span></div>
      <nav aria-label="Main navigation" class="nav">
        <button class="nav-link" :class="{ active: !manager && task === 'find' }"
          :aria-current="!manager && task === 'find' ? 'page' : undefined"
          :disabled="!!form || !!movement || !!scanPlacement || !!boxItemEditor || managerEditing" type="button" @click="navigate('search')">
          <LocalIcon name="search" /> Find</button>
        <button class="nav-link" :class="{ active: manager === 'locations' }"
          :aria-current="manager === 'locations' ? 'page' : undefined"
          :disabled="!!form || !!movement || !!scanPlacement || !!boxItemEditor || managerEditing" type="button" @click="navigate('locations')">
          <LocalIcon name="location" /> Locations</button>
        <button class="nav-link" :class="{ active: !manager && task === 'pack' }"
          :aria-current="!manager && task === 'pack' ? 'page' : undefined"
          :disabled="!!form || !!movement || !!scanPlacement || !!boxItemEditor || managerEditing" type="button" @click="navigate('boxes')">
          <LocalIcon name="box" /> Pack</button>
        <button class="nav-link" :class="{ active: !manager && task === 'labels' }"
          :aria-current="!manager && task === 'labels' ? 'page' : undefined"
          :disabled="!!form || !!movement || !!scanPlacement || !!boxItemEditor || managerEditing" type="button" @click="navigate('labels')">
          <LocalIcon name="box" /> Labels</button>
        <button class="nav-link" :class="{ active: manager === 'catalogue' }"
          :aria-current="manager === 'catalogue' ? 'page' : undefined"
          :disabled="!!form || !!movement || !!scanPlacement || !!boxItemEditor || managerEditing" type="button" @click="navigate('catalogue')">
          <LocalIcon name="items" /> Items</button>
        <button class="nav-link" :class="{ active: !manager && task === 'settings' }" :aria-current="!manager && task === 'settings' ? 'page' : undefined" :disabled="!!form || !!movement || !!scanPlacement || !!boxItemEditor || managerEditing || preferencesSaving" type="button" @click="navigate('settings')"><LocalIcon name="settings" /> Settings</button>
      </nav>
      <p v-if="form || movement || scanPlacement || boxItemEditor || managerEditing" class="local-nav-note">Finish or cancel the current action to switch sections.</p>
      <div v-if="dev" class="sidebar-foot"><span class="sidebar-label">CONNECTED TO</span>
        <strong>Authenticated local API</strong><span>Authenticated interface preview</span></div>
    </aside>
    <main class="main">
      <div class="local-main-chrome"><slot name="account" /></div>
      <p v-if="routeNotice" role="status">{{ routeNotice }}</p>
      <section v-if="routeError" aria-label="Link unavailable" class="detail">
        <p role="alert">{{ routeError }}</p>
        <button type="button" class="small-action" @click="navigate('search')">Open Find</button>
        <button type="button" class="small-action" @click="restoreRoute(true)">Retry link</button>
      </section>
      <p v-else-if="routeLoading" role="status">Opening shared link…</p>
      <LocalScanPlacement v-else-if="scanPlacement" :order="scanPlacement" :inventory="inventory" :locations="locations"
        :lookup-warning="lookupLoading || lookupLimited || !!lookupError" @done="finishPlacement" @expired="failed(new LocalApiError(401, undefined, null))" />
      <LocalReferenceManager v-else-if="manager" :key="managerInstance" :kind="manager" :inventory="inventory"
        :locations="locations" :location-warning="lookupLoading || lookupLimited || !!lookupError"
         :initial-item="editingItem" :initial-item-details="initialItemDetails" :initial-item-id="initialItemId" :initial-stock-id="initialStockId" :return-label="returnStockView ? 'Back to stock list' : returnBoxId ? 'Back to box' : returnSearch ? 'Back to search results' : undefined" :initial-stock-action="initialStockAction" :initial-item-section="initialItemSection" @item-section="itemSectionRoute" @stock-selection="stockRoute" @stock-action="stockActionRoute" :initial-location="initialLocation" :initial-action="initialReferenceAction" :initial-create="initialCreate" :group-id="groupId" @route-create="referenceCreate" @route-action="referenceActionRoute" @action-closed="closeReferenceAction" @route-selection="managerRoute" @location-viewed="rememberLocation" @item-viewed="queueRecent({ kind: 'catalogue', resourceId: $event.id })" @box="openLocationBox" @editing="managerEditing = $event"
        @stock-list="openStockView('all', $event)" @close="task = 'find'; closeManager()" @changed="loadLookups" @expired="failed(new LocalApiError(401, undefined, null))">
        <template #location-actions>
          <div class="local-form-actions">
            <button type="button" class="local-scan-action" @click="startPlacement('box')">Place box — box first</button>
            <button type="button" class="local-scan-action" @click="startPlacement('location')">Place boxes — location first</button>
          </div>
        </template>
      </LocalReferenceManager>
      <LocalProductionWorkspace v-else-if="productionRoute && legacy" :key="localRouteHash(productionRoute)" :route="productionRoute" :inventory="legacy" :locations="locations"
        @navigate="openProduction" @back="openStockView('all')" @editing="managerEditing = $event" @expired="failed(new LocalApiError(401, undefined, null))" />
      <section v-else-if="productionRoute" class="detail" aria-label="Production unavailable">
        <h2>Production</h2><p role="status">Recipe and production screens are not yet available in the isolated measured candidate.</p>
        <button type="button" class="small-action" @click="openStockView('all')">Back to recorded stock</button>
      </section>
      <LocalStockView v-else-if="stockViewRoute" :route="stockViewRoute" :inventory="inventory" :locations="locations"
        @change="changeStockView" @open="openStockViewItem" @production="openProduction({ kind: 'production', groupId, view: $event })" @producer="openProduction({ kind: 'production', groupId, view: 'events', lotId: $event })" @back="navigate('search')" @expired="failed(new LocalApiError(401, undefined, null))" />
      <LocalWarrantyPolicies v-else-if="task === 'settings' && warrantyRoute" :key="localRouteHash(warrantyRoute)" :route="warrantyRoute" :inventory="inventory" @navigate="openWarrantyPolicies" @back="navigate('settings')" @editing="managerEditing = $event" @expired="failed(new LocalApiError(401, undefined, null))" />
      <LocalWorkspaceSettings v-else-if="task === 'settings'" :preferences="preferences" :loading="preferencesLoading" :saving="preferencesSaving" :error="preferencesError" @save="savePreferences" @retry="loadPreferences" @warranty="openWarrantyPolicies()" />
      <section v-else-if="task === 'labels'" aria-label="Labels">
        <h2>Labels</h2>
        <p>Find an existing QR label to open its box or location. Preview and print labels from the corresponding record.</p>
        <LocalLabelLookup :inventory="inventory" :locations="locations" open-locations @box="openLabelBox"
          @location="openManager('locations', null, $event)" @expired="failed(new LocalApiError(401, undefined, null))" />
      </section>
      <template v-else>
      <template v-if="movement?.kind !== 'pack'">
      <div v-if="(task === 'find' || task === 'pack') && !selected && !detailLoading" class="local-search-banner">
        <div class="welcome">
          <h1>{{ task === 'pack' ? 'Find a box to pack' : 'Find anything in BoxTrack' }}</h1>
          <p>{{ task === 'pack' ? 'Search or scan a box label, then choose Add items to box.' : 'Your stuff, food, projects, inventory, and more — all in one place.' }}</p>
        </div>
        <form class="search-form" role="search" @submit.prevent="submitSearch">
        <label for="modern-search" class="sr-only">Search your inventory</label>
        <button type="submit" class="search-submit" aria-label="Search inventory"><LocalIcon name="search" /></button>
        <input ref="searchInput" id="modern-search" v-model="searchTerm" type="search" maxlength="200" autocomplete="off"
          :placeholder="task === 'pack' ? 'Search boxes by name, number or description…' : 'Search across your inventory by item, barcode, box or description…'" />
        <button ref="searchTrigger" type="button" class="search-qr" aria-label="Scan QR to search" :title="task === 'pack' ? 'Scan box QR' : 'Scan QR or product barcode'" :aria-expanded="searchScanner" @click="openSearchScanner"><LocalIcon name="qr" /></button>
        <button type="button" class="search-shortcut" aria-label="Focus search" @click="searchInput?.focus()">⌘ K</button>
      </form>
      </div>
      <LocalModal v-if="searchScanner && (task === 'find' || task === 'pack') && !selected && !detailLoading" :title="task === 'pack' ? 'Scan box QR code' : 'Scan QR or product barcode'" @close="closeSearchScanner">
        <LocalLabelLookup :inventory="inventory" :locations="locations" search-mode hide-close :auto-start-camera="scannerAutoStart" :selection-kind="task === 'pack' ? 'container' : undefined" :product-codes="task === 'find'" @barcode="barcodeScanned" @selected="searchResolved" @close="closeSearchScanner" @expired="failed(new LocalApiError(401, undefined, null))" />
      </LocalModal>
      <LocalFindDashboard v-if="task === 'find' && !submitted && !selected && !detailLoading"
        :inventory="inventory" @expired="failed(new LocalApiError(401, undefined, null))" :packing="packing" :packing-busy="packingBusy" :packing-error="packingError" @resume-packing="resumePacking" @retry-packing="loadPacking" :preferences="preferences" @settings="navigate('settings')" :boxes="recentBoxes" :locations="recentLocations" :all-locations="locations" :items="recentItems" :loading="recentLoading" :unavailable="recentUnavailable" @retry="queueRecent()"
        @box="openBox" @location="openManager('locations', null, $event)" @item="openManager('catalogue', $event, null, true)"
        @pack="navigate('boxes')" @locations="navigate('locations')" @items="navigate('catalogue')" @workspace="openStockView($event)" />
      <div v-if="task === 'pack' && !selected && !detailLoading" class="local-workspace-bar">
        <span class="local-workspace"><LocalIcon name="box" /> Storage</span>
        <button class="local-primary" type="button" @click="startForm(null)">+ Add a box</button>
      </div>
      <p v-if="error" role="alert" class="alert">{{ error }} <button v-if="barcodeCode && !loading && !selected && !detailLoading" type="button" class="small-action" @click="searchBarcode(barcodeCode)">Retry exact lookup</button></p>
      <p v-if="lookupError || lookupLimited" class="subtle" role="status">{{ lookupError || 'Some names are beyond the current lookup limit.' }}</p>
      <p v-if="detailLoading" class="loading-card" role="status">Opening box…</p>
      <section v-else-if="selected && placements" class="detail box-information" aria-label="Selected box details">
        <div class="item-detail-toolbar">
          <button type="button" class="text-button back" @click="backToResults">← Back to results</button>
          <div class="item-detail-tools">
            <button type="button" class="small-action" @click="startForm(selected)">Edit details</button>
            <a v-if="!packingEntry" class="text-button" :href="packingLink(selected.id)" aria-label="Open packing link">Packing link</a>
          </div>
        </div>
        <section v-if="packingEntry" aria-label="Packing entry" class="local-packing-status">
          <strong>Pack this box</strong>
          <p class="subtle">This link selects a box only. Choose Add items to box to start or resume packing with your own account.</p>
        </section>
        <section v-if="boxAction === 'confirm-location'" aria-label="Confirmation entry" class="local-packing-status">
          <strong>Confirm this box's location</strong>
          <p class="subtle">Only confirm if you can physically see this box at its current expected location. Check the status below before opening confirmation.</p>
          <button type="button" class="small-action" @click="closeBoxAction">Return to box details</button>
        </section>
        <p v-if="packingError" role="alert">{{ packingError }} <button type="button" class="small-action" @click="loadPacking">Refresh packing status</button></p>
        <div v-if="packing?.box?.id === selected.id" class="local-packing-status"><strong>Packing in progress</strong><button type="button" class="small-action" :disabled="packingBusy" @click="finishPacking">Finish packing</button></div>
        <LocalModal v-if="packingSwitch" title="Switch packing box?" :close-blocked="packingBusy" @close="packingSwitch = null">
          <p>Your active packing box will change to Box {{ packingSwitch.number }}. Previously saved items remain in their boxes.</p>
          <button type="button" class="local-primary" :disabled="packingBusy" @click="switchPacking">Switch packing box</button>
          <button type="button" class="small-action" :disabled="packingBusy" @click="packingSwitch = null">Cancel</button>
        </LocalModal>
        <div class="box-overview" :class="{ 'box-overview-activity': activityOpen }">
          <div class="box-overview-details">
            <div class="detail-heading">
              <div class="box-number-large" aria-label="Box number">{{ selected.number }}</div>
              <div>
                <div class="item-detail-kicker">Box {{ selected.number }}</div>
                <h2>{{ selected.label || 'Untitled box' }}</h2>
                <p>{{ selected.description || 'No summary recorded.' }}</p>
              </div>
            </div>
            <div v-if="!activityOpen" class="detail-meta item-field-grid item-context-fields" aria-label="Recorded box information">
              <div><span>Expected location</span><strong class="item-location-value"><LocalIcon name="location" />{{ locationName(selected.locationId) }}</strong></div>
              <div><span>Recorded placements</span><strong class="item-quantity-value">{{ placements.meta.totalCount.toLocaleString() }}</strong></div>
              <div><span>Physical description</span><strong>{{ physicalDescription(selected) || 'Not recorded' }}</strong></div>
              <div><span>Stored for</span><strong>{{ selected.storedFor || 'Not recorded' }}</strong></div>
              <div><span>Label</span><strong>{{ qrDescription(selected) }}</strong></div>
              <div><span>Contents knowledge</span><strong>{{ contentsDescription(selected) }}</strong></div>
            </div>
            <div class="item-stock-actions box-detail-actions" aria-label="Box actions">
              <button type="button" class="local-scan-action item-action-card box-pack-action" :disabled="packingBusy || !packing" @click="selected && beginPacking(selected)"><LocalIcon name="items" /><span>Add items to box</span></button>
              <button type="button" class="small-action item-action-card" @click="selected && startMovement({ kind: 'relocate', box: selected })"><LocalIcon name="move" /><span>Move box</span></button>
              <LocalLabelPreview v-if="!activityOpen" :key="selected.id" kind="container" :record="selected"
                :route-controlled="true" :route-open="boxAction === 'print-label'" @open-change="labelOpenChanged"
                :heading="'BOX ' + selected.number" :description="[selected.label, selected.description].filter(Boolean).join(' · ')" />
            </div>
          </div>
          <div v-if="!activityOpen" class="box-detail-media item-detail-media">
            <LocalMediaGallery :key="selected.id" kind="box" :resource-id="selected.id" :resource-title="selected.label || 'Box ' + selected.number"
              :inventory="inventory" @changed="boxPhotoChanged" @expired="failed(new LocalApiError(401, undefined, null))" />
          </div>
        </div>
        <div class="local-detail-tabs item-tab-bar" aria-label="Box detail sections">
          <button type="button" :aria-pressed="!activityOpen" @click="selectBoxSection(false)">Details &amp; contents</button>
          <button type="button" :aria-pressed="activityOpen" @click="selectBoxSection(true)">Activity</button>
        </div>
        <LocalBoxActivity v-if="activityOpen" :key="selected.id + ':' + selected.version" :box-id="selected.id" :inventory="inventory" @expired="failed(new LocalApiError(401, undefined, null))" />
        <template v-else>
        <LocalConfirmationStatus :key="selected.id + ':' + selected.version" :box="selected" :locations="locations" :inventory="inventory"
          @confirm="selected && startMovement({ kind: 'confirm', box: selected })"
          @refresh="selected && openBox(selected.id)" @expired="failed(new LocalApiError(401, undefined, null))" />
        <div class="local-contents-heading"><h3>Contents</h3><button type="button" class="text-button" @click="navigate('search')">Find existing items to move</button></div>
        <p class="subtle">Add items not yet recorded, move items between locations, or edit shared item details.</p>
        <p v-if="!placements.data.length" class="empty-note">No recorded contents on this page. This does not establish that the box is empty.</p>
        <ul v-else class="content-list box-content-list">
          <li v-for="placement in placements.data" :key="placement.id">
            <div class="box-content-main">
              <span class="item-mark"><LocalIcon name="items" /></span>
              <div class="item-info"><button type="button" class="text-button physical-item-link" @click="viewItem(placement.itemId, placement.id)">{{ itemName(placement.itemId) }}</button><span v-if="placement.notes">{{ placement.notes }}</span></div>
              <span class="quantity">{{ stockQuantityText(placement.quantity) }}</span>
            </div>
            <div class="item-stock-row-actions">
              <button v-if="positivePackingAmount(placement.quantity)" type="button" class="small-action" @click="startMovement({ kind: 'transfer', placement, itemName: itemName(placement.itemId) })">Move items</button>
              <button v-if="catalogue.some(item => item.id === placement.itemId)" type="button" class="small-action" @click="editItem(placement.itemId)">Edit shared product details</button>
              <button type="button" class="small-action" @click="viewItem(placement.itemId, placement.id)">View item</button>
            </div>
          </li>
        </ul>
        <LocalPageNav :meta="placements.meta" label="Contents" @page="contentsPage" />
        </template>
      </section>
      <template v-else>
        <p v-if="loading" class="loading-card" role="status">Loading inventory…</p>
        <template v-else-if="view === 'search' && matches && (described || barcodeDefinitions)">
          <section aria-label="Item results">
            <div class="section-heading"><h2>{{ barcodeCode ? 'Stock with exact barcode ' + barcodeCode : 'Items matching “' + submitted + '”' }}</h2><span class="subtle">{{ matches.meta.totalCount }} matches</span></div>
            <p v-if="!matches.data.length" class="empty-note">No recorded item placements matched.</p>
            <ul v-else class="results-list">
              <li v-for="match in matches.data" :key="match.placement.id">
                <span class="result-symbol"><LocalIcon name="items" /></span>
                <div class="result-info"><button type="button" class="text-button physical-item-link" @click="viewItem(match.item.id, match.placement.id)">{{ match.item.name }}</button>
                  <span>{{ match.container ? 'Box ' + match.container.number + ' · ' : '' }}{{ locationName(match.effectiveLocationId) }}</span>
                </div>
                <span class="quantity">{{ stockQuantityText(match.placement.quantity) }}</span>
                <button v-if="match.container" type="button" class="small-action" @click="match.container && openBox(match.container.id)">Open box</button>
                <button v-if="positivePackingAmount(match.placement.quantity)" type="button" class="small-action" @click="startMovement({ kind: 'transfer', placement: match.placement, itemName: match.item.name })">Move items</button>
                <button type="button" class="small-action" @click="openManager('catalogue', match.item)">Edit shared product details</button>
                <button type="button" class="small-action" @click="viewItem(match.item.id, match.placement.id)">View item</button>
              </li>
            </ul>
            <LocalPageNav :meta="matches.meta" label="Item results" @page="itemResultsPage" />
          </section>
          <section v-if="barcodeDefinitions" class="local-result-section" aria-label="Exact barcode product matches">
            <div class="section-heading"><h2>Matching catalogue items</h2><span class="subtle">{{ barcodeDefinitions.meta.totalCount }} matches</span></div>
            <p class="subtle">These are shared product definitions, including items with no current stock. Open one to see all owned copies.</p>
            <p v-if="!barcodeDefinitions.data.length" class="empty-note">No catalogue items match this exact barcode.</p>
            <ul v-else class="results-list">
              <li v-for="record in barcodeDefinitions.data" :key="record.id">
                <span class="result-symbol"><LocalIcon name="items" /></span>
                <div class="result-info"><button type="button" class="text-button" @click="openManager('catalogue', record, null, true)">{{ record.name }}</button><span>{{ record.upc }}{{ record.category ? ' · ' + record.category : '' }}</span></div>
                <button type="button" class="small-action" @click="openManager('catalogue', record, null, true)">View all owned copies</button>
              </li>
            </ul>
            <LocalPageNav :meta="barcodeDefinitions.meta" label="Barcode product results" @page="searchBarcode(barcodeCode, matches?.meta.page ?? 1, $event)" />
            <button v-if="barcodeDefinitions.meta.totalCount === 0 && matches.meta.totalCount === 0" type="button" class="local-primary" @click="createBarcodeItem">+ New item</button>
            <LocalPackingItemCreate v-if="barcodeCreating" :inventory="inventory" initial-name="" :initial-upc="barcodeCode" lock-upc
              @created="createdBarcodeItem" @cancel="closeBarcodeCreation" @review="reviewBarcodeCreation" @expired="failed(new LocalApiError(401, undefined, null))" />
          </section>
          <section v-if="described" class="local-result-section" aria-label="Descriptive box results">
            <div class="section-heading"><h2>Matching boxes</h2><span class="subtle">{{ described.meta.totalCount }} matches</span></div>
            <p v-if="!described.data.length" class="empty-note">No descriptive boxes matched.</p>
            <div v-else class="box-grid">
              <button v-for="box in described.data" :key="box.id" class="box-card" type="button" @click="openBox(box.id)">
                <span class="box-card-icon"><LocalIcon name="box" /></span><span class="box-card-num">BOX {{ box.number }}</span>
                <strong>{{ box.label || 'Untitled box' }}</strong>
                <span class="box-location">{{ box.description || physicalDescription(box) }}</span>
                <span class="box-location">{{ locationName(box.locationId) }}</span>
                <span class="box-card-open">{{ qrDescription(box) }} · {{ contentsDescription(box) }}</span>
              </button>
            </div>
            <LocalPageNav :meta="described.meta" label="Box results" @page="boxResultsPage" />
          </section>
        </template>
        <section v-else-if="task === 'pack' && boxes" aria-label="Inventory boxes">
          <div class="section-heading"><h2>{{ boxFilter ? 'Matching boxes' : 'All boxes' }}</h2><span class="subtle">{{ boxes.meta.totalCount }} boxes</span></div>
          <p v-if="!boxes.data.length" class="empty-note">No boxes on this page.</p>
          <div v-else class="box-grid">
            <button v-for="box in boxes.data" :key="box.id" class="box-card" type="button" @click="openBox(box.id)">
              <span class="box-card-icon"><LocalIcon name="box" /></span><span class="box-card-num">BOX {{ box.number }}</span>
              <strong>{{ box.label || 'Untitled box' }}</strong>
              <span class="box-location">{{ locationName(box.locationId) }}</span>
              <span class="box-location">{{ physicalDescription(box) }}</span>
              <span class="box-card-open">{{ qrDescription(box) }} · {{ contentsDescription(box) }}</span>
            </button>
          </div>
          <LocalPageNav :meta="boxes.meta" label="All boxes" @page="browse($event)" />
        </section>
        <p v-else-if="view === 'search' && submitted" class="empty-note">Search for an item or box to get started. Choose Move items to transfer recorded stock.</p>
      </template>
      </template>
      <LocalQuickPack v-else-if="movement?.kind === 'pack'" :box="movement.box" :session-id="packing?.sessionId ?? null" :inventory="inventory" :locations="locations"
        :finishing="packingBusy" :packing-error="packingError" @catalogue-changed="loadLookups" @cancel="refreshMovement" @review="reviewPacking" @finish="finishPacking"
        @expired="failed(new LocalApiError(401, undefined, null))" />
      <LocalMovementForm v-if="movement && movement.kind !== 'pack'" :action="movement" :inventory="inventory"
        :locations="locations" :catalogue="catalogue" :lookup-warning="lookupLoading || lookupLimited || !!lookupError"
        @saved="refreshMovement" @review="refreshMovement" @cancel="cancelMovement"
        @expired="failed(new LocalApiError(401, undefined, null))" />
      <LocalContainerForm v-if="form" :container="form.container" :inventory="inventory"
        :locations="locations" :location-warning="lookupLoading || lookupLimited || !!lookupError"
        @saved="saved" @cancel="cancelForm" @review="review"
        @expired="failed(new LocalApiError(401, undefined, null))" />
      <LocalReferenceManager v-if="boxItemEditor" kind="catalogue" editor-only :initial-item="boxItemEditor"
        :inventory="inventory" :locations="locations" :location-warning="lookupLoading || lookupLimited || !!lookupError"
        @route-action="referenceActionRoute" @action-closed="closeReferenceAction" @changed="refreshEditedBoxItem" @close="closeBoxItemEditor" @expired="failed(new LocalApiError(401, undefined, null))" />
      </template>
      <footer v-if="dev" class="page-foot">BoxTrack · Authenticated local preview</footer>
    </main>
  </div>
</template>
