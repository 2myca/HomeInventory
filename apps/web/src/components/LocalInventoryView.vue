<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, provide, ref, shallowRef, watch } from 'vue'
import { moduleStates, moduleStatesKey, workspaceRouteEnabled } from '../workspaces'
import { storeToRefs } from 'pinia'
import { useRouteStore } from '../stores/route'
import { usePackingFlow } from '../composables/usePackingFlow'
import { usePackingStore } from '../stores/packing'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, assertPackingItem, assertPackingMatch, catalogueBasis, quantityText, stockQuantitySuffix,
  positivePackingAmount, type InventoryClient, type PackingItem, type PackingMatch } from '../packingQuantity'
import LocalPageNav from './LocalPageNav.vue'
import LocalIcon from './LocalIcon.vue'
import AppShell from './AppShell.vue'
import LocalPackingItemCreate from './LocalPackingItemCreate.vue'
import BarcodeSuggestionCard from './BarcodeSuggestionCard.vue'
import { lookupMatches, suggestionName, useBarcodeSuggestions, type Suggestion } from '../barcodeSuggestions'
import { isStoredBarcode, hasTypeBarcode } from '../productBarcode'
import LocalLabelLookup from './LocalLabelLookup.vue'
import HomeView from './views/HomeView.vue'
import FindLanding from './views/FindLanding.vue'
import { useHomeRecents } from '../composables/useHomeRecents'
import LocalProductionWorkspace from './LocalProductionWorkspace.vue'
import { createFindArtwork, findArtworkKey } from '../findArtwork'
import SettingsView from './views/SettingsView.vue'
import LabelsView from './views/LabelsView.vue'
import LocationsView from './views/LocationsView.vue'
import ItemsView from './views/ItemsView.vue'
import BoxView from './views/BoxView.vue'
import PackView from './views/PackView.vue'
import BoxPackingBadges from './BoxPackingBadges.vue'
import { useBoxPackingStates } from '../composables/useBoxPackingStates'
import LocalModal from './LocalModal.vue'
import { locationPath } from '../locationPath'
import { labelCode } from '../labelCode'
import { defaultSettingsTab, itemStockFilters, type ItemStockFilters, localRouteHash, type BoxAction, type ItemSection, type LocalRoute, type ReferenceAction, type Resource, type StockAction, type StockViewRoute, type ProductionRoute, type Workspace } from '../localRoutes'

type Container = LocalInventory['Container']
type Location = LocalInventory['Location']
type CatalogueItem = PackingItem
type Placement = LocalInventory['Placement'] | V2['Placement']
const candidate = computed(() => isCandidate(props.inventory))

const props = defineProps<{ inventory: InventoryClient; groupId: string; accountId?: string }>()
const emit = defineEmits<{ expired: []; signOut: [] }>()
const findArtwork = createFindArtwork()
provide(findArtworkKey, findArtwork)
const preferences = shallowRef<LocalInventory['WorkspacePreferences'] | null>(null)
const modules = computed(() => moduleStates(preferences.value))
provide(moduleStatesKey, modules)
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
// Session state lives in stores/packing.ts.
const packingStore = usePackingStore()
const { session: packing, activeBox: packingBox, busy: packingBusy, error: packingError } = storeToRefs(packingStore)
const activityOpen = ref(false)
const { recentBoxes, recentLocations, recentItems, recentUnavailable, recentLoading, queueRecent, clearRecents, observedRecentOrder } = useHomeRecents(props.inventory, props.groupId, failed)
function rememberLocation(record: Location) { queueRecent({ kind: 'location', resourceId: record.id }) }
const query = ref('')
const packQuery = ref('')
const boxFilter = ref('')
const searchForBoxes = computed(() => task.value === 'pack' && movement.value?.kind !== 'pack' && !manager.value && !scanPlacement.value)
const searchTerm = computed({ get: () => searchForBoxes.value ? packQuery.value : query.value,
  set: value => { if (searchForBoxes.value) packQuery.value = value; else query.value = value } })
function submitSearch() {
  if (!routeStore.allowNavigation()) return
  if (searchForBoxes.value) {
    const term = packQuery.value.trim()
    if (term.length > 200) { error.value = 'Search must be 200 characters or fewer.'; return }
    if (currentRoute.value?.kind !== 'workspace' || currentRoute.value.page !== 'pack') workspace('pack'); boxFilter.value = term; void browse()
  } else if (isStoredBarcode(query.value.trim())) void searchBarcode(query.value.trim())
  else if (currentRoute.value?.kind !== 'workspace' || currentRoute.value.page !== 'find') navigate('search')
  else void search()
}
const searchScanner = ref(false)
const scannerAutoStart = ref(false)
const shell = ref<InstanceType<typeof AppShell> | null>(null)
const searchInput = ref<HTMLInputElement | null>(null)
function openSearchScanner(event?: MouseEvent) {
  if (!routeStore.allowNavigation()) return
  if (event?.currentTarget instanceof HTMLElement) event.currentTarget.focus()
  if (selected.value || movement.value || manager.value || stockViewRoute.value || productionRoute.value || routeLoading.value || routeError.value || (task.value !== 'find' && task.value !== 'pack')) {
    routeStore.requestNavigation({ kind: 'scanner', groupId: props.groupId, page: searchForBoxes.value ? 'pack' : 'find' }); scannerAutoStart.value = true; return
  }
  routeStore.invalidate()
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
    shell.value?.focusSearch()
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
const barcodeInitialName = ref('')
const barcodeLookup = useBarcodeSuggestions()
const { loading: barcodeLookingUp, cards: barcodeCards } = barcodeLookup
const householdBarcodeTypes = shallowRef<CatalogueItem[]>([])
const householdBarcodeCount = ref(0)
function clearBarcodeLookup() {
  barcodeLookup.cancel()
  householdBarcodeTypes.value = []
  householdBarcodeCount.value = 0
}
watch(barcodeCode, clearBarcodeLookup, { flush: 'sync' })
watch(query, value => { if (barcodeCode.value && value !== barcodeCode.value) barcodeLookup.cancel() }, { flush: 'sync' })
const view = ref<'boxes' | 'search'>('boxes')
const boxes = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const matches = shallowRef<LocalInventory['SearchMatchPage'] | V2['SearchMatchPage'] | null>(null)
const described = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const searchBoxStates = useBoxPackingStates(() => props.inventory, () => (described.value?.data ?? []).map(row => row.id), () => failed(new LocalApiError(401, undefined, null)))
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
const stockFilters = shallowRef<ItemStockFilters>({})
const initialStockId = ref('')
const initialItemSection = ref<ItemSection>('stock')
const initialStockAction = ref<StockAction | undefined>()
const initialReferenceAction = ref<ReferenceAction | undefined>()
const initialCreate = ref(false)
let referenceReturn: LocalRoute | null = null
const managerInstance = ref(0)
const routeError = ref('')
const routeLoading = ref(false)
const routeStore = useRouteStore()
const { routeNotice, currentRoute } = storeToRefs(routeStore)
const { blockedNavigation, setRoute, restoreRoute } = routeStore
const packingFlow = usePackingFlow({
  inventory: props.inventory, groupId: props.groupId, accountId: props.accountId || 'local',
  expired: failed, active: () => active, selected: () => selected.value, route: routeStore,
  packingRoute, start: box => startMovement({ kind: 'pack', box }), refresh: refreshMovement, openBox,
})
const { loadPacking, beginPacking, resumePacking, placementBox, anotherBox,
  summaryAction, packingDetails, pickPackingBox, continueAnother, routeChanged } = packingFlow
const isHome = computed(() => currentRoute.value?.kind === 'workspace' && currentRoute.value.page === 'home')
const landingBindings = computed(() => ({ inventory: props.inventory, disabled: routeStore.navigationLocked, packingBusy: packingBusy.value, packingError: packingError.value,
  boxes: recentBoxes.value, locations: recentLocations.value, items: recentItems.value, allLocations: locations.value, observedOrder: observedRecentOrder.value, loading: recentLoading.value, unavailable: recentUnavailable.value,
  onBox: openBox, onLocation: (record: Location) => openManager('locations', null, record), onItem: (record: CatalogueItem) => openManager('catalogue', record, null, true),
  onLocations: () => navigate('locations'), onRetry: () => queueRecent(), onExpired: () => failed(new LocalApiError(401, undefined, null)) }))
function focusFind() { void nextTick(() => { if (currentRoute.value?.kind === 'workspace' && currentRoute.value.page === 'find') shell.value?.focusSearch() }) }
watch(currentRoute, (route, previous) => {
  if (route?.kind === 'workspace' && route.page === 'find' && previous?.kind !== 'scanner' && window.innerWidth > 700) focusFind()
}, { flush: 'post' })
function scanFromNavigation() {
  if (!routeStore.allowNavigation()) return
  routeStore.requestNavigation({ kind: 'scanner', groupId: props.groupId, page: 'find' })
  scannerAutoStart.value = true
}
function navigationLock() {
  return {
    form: form.value, movement: movement.value, scanPlacement: scanPlacement.value,
    boxItemEditor: boxItemEditor.value, managerEditing: managerEditing.value,
    barcodeCreating: barcodeCreating.value, preferencesSaving: preferencesSaving.value,
  }
}
function workspace(page: Workspace) {
  productionRoute.value = null
  stockViewRoute.value = null
  returnStockView.value = null
  referenceReturn = null
  boxAction.value = null
  packingEntry.value = false
  routeStore.invalidate()
  routeError.value = ''
  routeLoading.value = false
  setRoute({ kind: 'workspace', page })
}
function resource(kind: Resource, id: string, filters: ItemStockFilters = {}) {
  activityOpen.value = false
  referenceReturn = null
  boxAction.value = null
  packingEntry.value = false
  routeStore.invalidate()
  routeError.value = ''
  routeLoading.value = false
  setRoute({ kind: 'resource', groupId: props.groupId, resource: kind, id, ...(kind === 'items' ? filters : {}) })
}
function packingLink(id: string) {
  return localRouteHash({ kind: 'task', action: 'pack-box', groupId: props.groupId, id })
}
function packingRoute(id: string) {
  activityOpen.value = false
  boxAction.value = null
  routeStore.invalidate()
  routeError.value = ''
  routeLoading.value = false
  packingEntry.value = true
  task.value = 'pack'
  setRoute({ kind: 'task', action: 'pack-box', groupId: props.groupId, id })
}
function boxActionRoute(id: string, operation: BoxAction) {
  routeStore.invalidate()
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
    routeStore.invalidate()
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
    const previous = routeStore.currentRoute
    referenceReturn = previous && localRouteHash(previous) !== localRouteHash(route)
      ? previous : { kind: 'resource', resource: kind === 'locations' ? 'locations' : 'items', groupId: props.groupId, id }
  }
  setRoute(route)
}
function creationRoute(resource: Resource) {
  routeStore.invalidate()
  const route: LocalRoute = { kind: 'create', groupId: props.groupId, resource }
  if (!referenceReturn) {
    const previous = routeStore.currentRoute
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
    const previous = routeStore.currentRoute
    referenceReturn = previous && localRouteHash(previous) !== localRouteHash(route)
      ? previous : { kind: 'stock', groupId: props.groupId, itemId, placementId }
  }
  setRoute(route)
}
function changeItemStockFilters(itemId: string, filters: ItemStockFilters) {
  if (manager.value !== 'catalogue' || initialItemId.value !== itemId || !routeStore.allowNavigation()) return
  stockFilters.value = itemStockFilters(filters)
  setRoute({ kind: 'resource', resource: 'items', groupId: props.groupId, id: itemId, ...stockFilters.value })
}
function itemSectionRoute(itemId: string, section: ItemSection) {
  stockFilters.value = {}
  initialItemSection.value = section
  initialStockId.value = ''
  initialStockAction.value = undefined
  if (section === 'stock') resource('items', itemId)
  else setRoute({ kind: 'section', groupId: props.groupId, resource: 'items', id: itemId, section })
}
function boxActivityRoute(id: string) {
  routeStore.invalidate()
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
  const hash = routeStore.acceptedHash
  await openBox(id, 1, !activity)
  if (activity && active && routeStore.acceptedHash === hash && selected.value?.id === id && !routeError.value) {
    activityOpen.value = true
  }
}
function stockRoute(itemId: string, placementId: string) {
  initialItemSection.value = 'stock'
  initialStockId.value = placementId
  if (placementId) setRoute({ kind: 'stock', groupId: props.groupId, itemId, placementId })
  else {
    initialStockId.value = ''
    resource('items', itemId, stockFilters.value)
  }
}
function managerRoute(id: string) {
  initialItemSection.value = 'stock'
  initialStockAction.value = undefined
  initialStockId.value = ''
  initialReferenceAction.value = undefined
  if (manager.value === 'catalogue') {
    initialItemId.value = id
    stockFilters.value = {}
    if (id) resource('items', id)
    else workspace('items')
  } else if (manager.value === 'locations') {
    if (id) resource('locations', id)
    else workspace('locations')
  }
}
async function applyRoute(route: LocalRoute | null, request: number, hash: string) {
  // Replace the obsolete item-scoped stock URL rather than adding a
  // redirect entry to browser history. Never canonicalize another household.
  if (route?.kind === 'stock-view' && route.groupId === props.groupId && route.view === 'all' && route.itemId) {
    route = { kind: 'resource', resource: 'items', groupId: route.groupId, id: route.itemId, ...itemStockFilters(route) }
    setRoute(route, true)
  }
  // Back/Forward between filters on the same open list must not remount the
  // item, discard its return context, or refetch its definition.
  if (route?.kind === 'resource' && route.resource === 'items' && route.groupId === props.groupId &&
      manager.value === 'catalogue' && initialItemId.value === route.id && !initialStockId.value &&
      initialItemSection.value === 'stock' && !initialReferenceAction.value) {
    stockFilters.value = itemStockFilters(route)
    return
  }
  const resume = routeChanged(route)
  if (movement.value?.kind === 'pack') movement.value = null
  referenceReturn = null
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
    routeError.value = 'This Comb link is not valid.'
    return
  }
  if (route.kind === 'workspace') {
    setRoute(route, true)
    if (route.page === 'pack') { task.value = 'pack'; void browse() }
    else if (route.page === 'locations') openManager('locations', null, null, false, false)
    else if (route.page === 'items') openManager('catalogue', null, null, false, false)
    else if (route.page === 'settings') {
      task.value = 'settings'
      setRoute({ kind: 'settings', groupId: props.groupId, tab: defaultSettingsTab() }, true)
    } else if (route.page === 'labels') task.value = route.page
    return
  }
  if (route.groupId !== props.groupId) {
    routeError.value = 'This link belongs to a different household.'
    return
  }
  if (!workspaceRouteEnabled(modules.value, route)) { routeError.value = 'This workspace is unavailable.'; return }
  if (route.kind === 'production') { productionRoute.value = route; return }
  if (route.kind === 'stock-view') { stockViewRoute.value = route; return }
  if (route.kind === 'barcode') {
    void searchBarcode(route.code, 1, 1, !!route.create)
    return
  }
  if (route.kind === 'settings' || route.kind === 'warranty-policy') {
    task.value = 'settings'
    if (route.kind === 'settings' && route.tab && localRouteHash(route) !== window.location.hash)
      setRoute(route, true)
    if (route.kind === 'settings' && !route.tab && window.innerWidth > 700)
      setRoute({ ...route, tab: defaultSettingsTab() }, true)
    if (route.kind === 'settings' && route.tab === 'workspaces') void loadPreferences()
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
      if (active && routeStore.isCurrent(request) && selected.value?.id === route.id && !routeError.value) activityOpen.value = true
    }
    return
  }
  if (route.kind === 'create') {
    if (route.resource === 'boxes') {
      task.value = 'pack'
      await browse()
      if (active && routeStore.isCurrent(request) && routeStore.acceptedHash === hash && !blockedNavigation()) startForm(null)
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
      await openBox(route.id, 1, false)
      if (resume && active && routeStore.isCurrent(request) && selected.value?.id === route.id && packingBox.value?.id === route.id)
        startMovement({ kind: 'pack', box: selected.value })
    } else if (route.action === 'box-action') {
      await openBox(route.id, 1, false)
      if (!active || !routeStore.isCurrent(request) || selected.value?.id !== route.id || routeError.value) return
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
        if (!active || !routeStore.isCurrent(request)) return
        if (result.data.kind !== 'location' || result.data.location.id !== route.id ||
            result.data.location.groupId !== props.groupId) throw new Error('Unexpected location')
        referenceReturn = { kind: 'resource', resource: 'locations', groupId: props.groupId, id: route.id }
        openManager('locations', null, result.data.location, false, false, '', route.operation)
      } catch (cause) {
        if (active && cause instanceof LocalApiError && cause.status === 401) failed(cause)
        else if (active && routeStore.isCurrent(request)) routeError.value = 'Location could not be opened. It may be unavailable or inaccessible.'
      } finally {
        if (active && routeStore.isCurrent(request)) routeLoading.value = false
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
    stockFilters.value = itemStockFilters(route)
    return
  }
  // Resolve the exact location using the existing authorized identity
  // lookup, not a potentially incomplete paginated name cache.
  routeLoading.value = true
  try {
    const result = await props.inventory.resolveLabel(labelCode('location', { groupId: props.groupId, id: route.id }))
    if (!active || !routeStore.isCurrent(request)) return
    if (result.data.kind !== 'location' || result.data.location.id !== route.id ||
        result.data.location.groupId !== props.groupId) throw new Error('Unexpected location')
    openManager('locations', null, result.data.location, false, false)
  } catch (cause) {
    if (active && cause instanceof LocalApiError && cause.status === 401) failed(cause)
    else if (active && routeStore.isCurrent(request)) routeError.value = 'Location could not be opened. It may be unavailable or inaccessible.'
  } finally {
    if (active && routeStore.isCurrent(request)) routeLoading.value = false
  }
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
    packingStore.reset()
    preferences.value = null
    clearRecents()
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
  if (form.value || movement.value || scanPlacement.value || managerEditing.value) return
  ++viewGeneration
  returnBoxId.value = item || detailId ? selected.value?.id ?? null : null
  returnSearch.value = (item || detailId) && view.value === 'search' ? submitted.value : null
  returnBarcode.value = returnSearch.value && barcodeCode.value ? barcodeCode.value : null
  closeBox()
  loading.value = false
  if (location) rememberLocation(location)
  editingItem.value = item
  stockFilters.value = {}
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
  if (!workspaceRouteEnabled(modules.value, { kind: 'stock-view', groupId: props.groupId, view })) return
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
  if (route.groupId !== props.groupId || blockedNavigation() || !workspaceRouteEnabled(modules.value, route)) return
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
  stockFilters.value = {}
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
function openProduction(route: ProductionRoute) {
  if (route.groupId !== props.groupId || !workspaceRouteEnabled(modules.value, route)) return
  productionRoute.value = route
  stockViewRoute.value = null
  returnStockView.value = null
  task.value = 'find'
  setRoute(route)
}
function navigate(destination: 'search' | 'boxes' | 'locations' | 'catalogue' | 'labels' | 'settings', tapped = false) {
  if (!routeStore.allowNavigation()) return
  if (movement.value?.kind === 'pack') movement.value = null
  anotherBox.value = null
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
  else if (destination === 'settings') { routeStore.requestNavigation({ kind: 'settings', groupId: props.groupId, tab: defaultSettingsTab() }) }
  else if (destination === 'labels') { workspace('labels'); closeBox(); task.value = 'labels' }
  else if (destination === 'boxes') { workspace('pack'); task.value = 'pack'; packQuery.value = ''; boxFilter.value = ''; void browse() }
  else {
    workspace('find')
    task.value = 'find'
    closeBox()
    view.value = 'search'
    if (tapped) focusFind()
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
  placementBox.value = null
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
  const detailId = current?.kind === 'pack' ? packingBox.value?.id ?? selected.value?.id : selected.value?.id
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
  if (active && !form.value && request === viewGeneration && detail === detailGeneration) {
    await refreshBoxInSection(box.id, wasActivity)
    await continueAnother(box.id)
  }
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
  clearBarcodeLookup()
  closeSearchScanner()
  closeBox()
  task.value = 'find'
  const request = ++viewGeneration
  routeStore.invalidate()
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
      if (definitions.data.some(row => row.groupId !== props.groupId || !hasTypeBarcode(row, code)) ||
          stock.data.some(row => row.item.groupId !== props.groupId ||
            row.placement.groupId !== props.groupId || row.placement.itemId !== row.item.id ||
            !positivePackingAmount(row.placement.quantity) || (row.container && row.container.groupId !== props.groupId))) {
        throw new Error('Unexpected barcode matches')
      }
      // SearchMatch carries only CatalogueItem, not TypeRecord. Verify
      // secondary codes using the matching Type (or its exact barcode read
      // if that Type is outside this page), retaining scope/version checks.
      const verified = new Map<string, number>()
      for (const row of stock.data) {
        if (hasTypeBarcode(row.item, code) || verified.get(row.item.id) === row.item.version) continue
        const definition = definitions.data.find(item => item.id === row.item.id && item.version === row.item.version)
        if (definition) {
          if (!hasTypeBarcode(definition, code)) throw new Error('Unexpected barcode match')
        } else {
          const { data } = await props.inventory.typeBarcodes(row.item.id)
          if (!active || request !== viewGeneration) return
          if (data.itemId !== row.item.id || data.version !== row.item.version || !data.barcodes.includes(code))
            throw new Error('Unexpected barcode match')
        }
        verified.set(row.item.id, row.item.version)
      }
      matches.value = stock
      barcodeDefinitions.value = definitions
      if (definitions.meta.totalCount === 0 && stock.meta.totalCount === 0) {
        barcodeInitialName.value = ''
        loading.value = false
        if (query.value !== code) return
        const answer = await barcodeLookup.lookup(props.inventory, code)
        if (!active || request !== viewGeneration || query.value !== code || barcodeCreating.value) return
        if (answer && (answer.household.typeCount || answer.household.types.length)) {
          const found = answer.household.types
          for (const row of found) {
            validateItem(row)
            if (!lookupMatches(row, code)) throw new Error('Unexpected barcode match')
          }
          householdBarcodeTypes.value = found
          householdBarcodeCount.value = Math.max(answer.household.typeCount, found.length)
        }
        if (create && !householdBarcodeCount.value) {
          barcodeInitialName.value = barcodeCards.value[0] ? suggestionName(barcodeCards.value[0]) : ''
          barcodeCreating.value = true
        }
      }
      if (create && (definitions.meta.totalCount || stock.meta.totalCount || householdBarcodeCount.value)) {
        setRoute({ kind: 'barcode', groupId: props.groupId, code })
        routeNotice.value = 'This barcode already has matching records. Choose an existing item.'
      }
    }
  } catch (cause) {
    if (active && (request === viewGeneration || cause instanceof LocalApiError && cause.status === 401)) failed(cause)
  } finally {
    if (active && request === viewGeneration) loading.value = false
  }
}
function createBarcodeItem(suggestion?: Suggestion) {
  if (blockedNavigation() || !barcodeCode.value || query.value !== barcodeCode.value || barcodeDefinitions.value?.meta.totalCount !== 0 ||
      matches.value?.meta.totalCount !== 0 || householdBarcodeCount.value) return
  barcodeInitialName.value = suggestion ? suggestionName(suggestion) : ''
  if (barcodeLookingUp.value) barcodeLookup.cancel()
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
  packingStore.reset()
  routeStore.start(applyRoute, navigationLock)
  void loadPacking(); void loadPreferences(); queueRecent(); void loadLookups()
  window.addEventListener('keydown', focusSearch)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', focusSearch)
  active = false; ++viewGeneration; ++detailGeneration
  packingStore.reset()
  routeStore.stop()
})
</script>

<template>
  <AppShell ref="shell" :group-id="groupId" @navigate="navigate($event, true)" @scan="scanFromNavigation">
    <template #account><slot name="account" /></template>
    <template #search>
      <form class="search-form" role="search" @submit.prevent="submitSearch">
        <label for="modern-search" class="sr-only">Search your inventory</label>
        <button type="submit" class="search-submit" :disabled="routeStore.navigationLocked" aria-label="Search inventory"><LocalIcon name="search" /></button>
        <input ref="searchInput" id="modern-search" v-model="searchTerm" type="search" maxlength="200" autocomplete="off"
          :placeholder="searchForBoxes ? 'Search boxes' : 'Search everything'" />
        <button type="button" class="search-shortcut" aria-label="Focus search" @click="searchInput?.focus()">⌘ K</button>
        <button type="button" class="search-qr" :disabled="routeStore.navigationLocked" aria-label="Scan label or barcode" :title="searchForBoxes ? 'Scan box label' : 'Scan label or barcode'" :aria-expanded="searchScanner" @click="openSearchScanner"><LocalIcon name="qr" /></button>
      </form>
    </template>
      <p v-if="routeNotice" role="status">{{ routeNotice }}</p>
      <section v-if="routeError" aria-label="Link unavailable" class="detail">
        <h1 class="comb-visually-hidden">Link unavailable</h1><p role="alert">{{ routeError }}</p>
        <button type="button" class="small-action" @click="navigate('search')">Open Find</button>
        <button type="button" class="small-action" @click="restoreRoute(true)">Retry link</button>
      </section>
      <div v-else-if="routeLoading"><h1 class="comb-visually-hidden">Opening shared link</h1><p role="status">Opening shared link…</p></div>
      <LocationsView v-else-if="scanPlacement || manager === 'locations'" :inventory="inventory" :group-id="groupId"
        :locations="locations" :location-warning="lookupLoading || lookupLimited || !!lookupError" :manager-instance="managerInstance"
        :scan-placement="scanPlacement" :initial-box="placementBox" :initial-location="initialLocation" :initial-action="initialReferenceAction" :initial-create="initialCreate"
        @start-placement="startPlacement" @done="finishPlacement" @route-create="referenceCreate" @route-action="referenceActionRoute"
        @action-closed="closeReferenceAction" @route-selection="managerRoute" @location-viewed="rememberLocation" @box="openLocationBox"
        @editing="managerEditing = $event" @close="task = 'find'; closeManager()" @changed="loadLookups" @expired="failed(new LocalApiError(401, undefined, null))" />
      <ItemsView v-else-if="manager === 'catalogue'" :inventory="inventory" :group-id="groupId" :locations="locations"
        :location-warning="lookupLoading || lookupLimited || !!lookupError" :manager-instance="managerInstance"
        :initial-item="editingItem" :initial-item-details="initialItemDetails" :initial-item-id="initialItemId" :initial-stock-id="initialStockId"
        :return-label="returnStockView ? 'Back to stock list' : returnBoxId ? 'Back to box' : returnSearch ? 'Back to search results' : undefined"
        :stock-filters="stockFilters" :initial-stock-action="initialStockAction" :initial-item-section="initialItemSection" :initial-action="initialReferenceAction" :initial-create="initialCreate"
        @stock-filters="changeItemStockFilters" @item-section="itemSectionRoute" @stock-selection="stockRoute" @stock-action="stockActionRoute" @route-create="referenceCreate" @route-action="referenceActionRoute"
        @action-closed="closeReferenceAction" @route-selection="managerRoute" @item-viewed="queueRecent({ kind: 'catalogue', resourceId: $event.id })" @box="openLocationBox"
        @editing="managerEditing = $event" @stock-list="openStockView('all', $event)" @close="task = 'find'; closeManager()" @changed="loadLookups" @expired="failed(new LocalApiError(401, undefined, null))" />
      <LocalProductionWorkspace v-else-if="productionRoute" :key="localRouteHash(productionRoute)" :route="productionRoute" :inventory="inventory" :locations="locations"
        @navigate="openProduction" @back="openStockView('all')" @editing="managerEditing = $event" @expired="failed(new LocalApiError(401, undefined, null))" />
      <ItemsView v-else-if="stockViewRoute" :stock-view-route="stockViewRoute" :inventory="inventory" :group-id="groupId" :locations="locations"
        @stock-change="changeStockView" @stock-open="openStockViewItem" @production="openProduction({ kind: 'production', groupId, view: $event })" @producer="openProduction({ kind: 'production', groupId, view: 'events', lotId: $event })" @back="navigate('search')" @expired="failed(new LocalApiError(401, undefined, null))" />
      <SettingsView v-else-if="currentRoute?.kind === 'warranty-policy' || currentRoute?.kind === 'settings'"
        :route="currentRoute" :inventory="inventory" :group-id="groupId"
        :preferences="preferences" :loading="preferencesLoading" :saving="preferencesSaving" :error="preferencesError"
        @save="savePreferences" @retry="loadPreferences" @editing="managerEditing = $event" @expired="failed(new LocalApiError(401, undefined, null))" />
      <LabelsView v-else-if="currentRoute?.kind === 'workspace' && currentRoute.page === 'labels'" :inventory="inventory" :locations="locations"
        @box="openLabelBox" @location="openManager('locations', null, $event)" @expired="failed(new LocalApiError(401, undefined, null))" />
      <template v-else>
      <h1 class="comb-visually-hidden">{{ isHome ? 'Home' : movement?.kind === 'pack' || selected || task === 'pack' ? 'Pack' : 'Find' }}</h1>
      <template v-if="movement?.kind !== 'pack'">
      <LocalModal v-if="searchScanner && (task === 'find' || task === 'pack') && !selected && !detailLoading" fullscreen-on-phone :title="task === 'pack' ? 'Scan box label' : 'Scan label or barcode'" @close="closeSearchScanner">
        <LocalLabelLookup :inventory="inventory" :locations="locations" search-mode hide-close :auto-start-camera="scannerAutoStart" :selection-kind="task === 'pack' ? 'container' : undefined" :product-codes="task === 'find'" @barcode="barcodeScanned" @selected="searchResolved" @close="closeSearchScanner" @expired="failed(new LocalApiError(401, undefined, null))" />
      </LocalModal>
      <HomeView v-if="isHome && !submitted && !selected && !detailLoading" v-bind="landingBindings" :preferences="preferences" :lookup-loading="lookupLoading" :lookup-error="lookupError"
        @retry-packing="loadPacking" @settings="navigate('settings')" @resume-packing="resumePacking" @pack="navigate('boxes')" @items="navigate('catalogue')" @workspace="openStockView($event)" />
      <PackView v-if="task === 'pack' && !selected && !detailLoading" mode="toolbar" :inventory="inventory" :locations="locations" :location-name="locationName"
        :physical-description="physicalDescription" :qr-description="qrDescription" :contents-description="contentsDescription" @start-form="startForm" />
      <p v-if="error" role="alert" class="alert">{{ error }} <button v-if="barcodeCode && !loading && !selected && !detailLoading" type="button" class="small-action" @click="searchBarcode(barcodeCode)">Retry exact lookup</button></p>
      <p v-if="lookupError || lookupLimited" class="subtle" role="status">{{ lookupError || 'Some names are beyond the current lookup limit.' }}</p>
      <p v-if="detailLoading" class="loading-card" role="status">Opening box…</p>
      <BoxView v-else-if="selected && placements" :inventory="inventory" :locations="locations" :catalogue="catalogue" :location-warning="lookupLoading || lookupLimited || !!lookupError"
        :packing-link="packingLink" :location-name="locationName" :physical-description="physicalDescription" :qr-description="qrDescription" :contents-description="contentsDescription" :item-name="itemName"
        :selected="selected" :placements="placements" :packing-entry="packingEntry" :box-action="boxAction" :packing-error="packingError"
        :packing="packing" :packing-busy="packingBusy" :activity-open="activityOpen"
        @back="backToResults" @start-form="startForm" @close-box-action="closeBoxAction" @load-packing="loadPacking" @resume-packing="resumePacking"
        @begin-packing="beginPacking" @start-movement="startMovement"
        @label-open-changed="labelOpenChanged" @box-photo-changed="boxPhotoChanged" @select-box-section="selectBoxSection" @open-box="openBox"
        @find="navigate('search')" @view-item="viewItem" @edit-item="editItem" @contents-page="contentsPage" @expired="failed(new LocalApiError(401, undefined, null))" />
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
                <span class="quantity">{{ stockQuantitySuffix(match.placement.quantity) }}</span>
                <button v-if="match.container" type="button" class="small-action" @click="match.container && openBox(match.container.id)">Open box</button>
                <button v-if="positivePackingAmount(match.placement.quantity)" type="button" class="small-action" @click="startMovement({ kind: 'transfer', placement: match.placement, itemName: match.item.name })">Move items</button>
                <button type="button" class="small-action" @click="openManager('catalogue', match.item)">Edit shared product details</button>
                <button type="button" class="small-action" @click="viewItem(match.item.id, match.placement.id)">View item</button>
              </li>
            </ul>
            <LocalPageNav :meta="matches.meta" label="Item results" @page="itemResultsPage" />
          </section>
          <section v-if="barcodeDefinitions" class="local-result-section" aria-label="Exact barcode product matches">
            <div class="section-heading"><h2>Matching item types</h2><span class="subtle">{{ householdBarcodeCount || barcodeDefinitions.meta.totalCount }} matches</span></div>
            <p class="subtle">Includes item types with no stock.</p>
            <p v-if="!barcodeDefinitions.data.length && !householdBarcodeCount" class="empty-note">No matching item types</p>
            <ul v-else class="results-list">
              <li v-for="record in barcodeDefinitions.data" :key="record.id">
                <span class="result-symbol"><LocalIcon name="items" /></span>
                <div class="result-info"><button type="button" class="text-button" @click="openManager('catalogue', record, null, true)">{{ record.name }}</button><span>{{ record.upc }}{{ record.category ? ' · ' + record.category : '' }}</span></div>
                <button type="button" class="small-action" @click="openManager('catalogue', record, null, true)">View all owned copies</button>
              </li>
            </ul>
            <LocalPageNav :meta="barcodeDefinitions.meta" label="Barcode results" @page="searchBarcode(barcodeCode, matches?.meta.page ?? 1, $event)" />
            <template v-if="householdBarcodeCount">
              <p class="subtle">{{ householdBarcodeTypes.length }} of {{ householdBarcodeCount }} matching item types</p>
              <ul class="results-list">
                <li v-for="record in householdBarcodeTypes" :key="record.id">
                  <button type="button" class="text-button" @click="openManager('catalogue', record, null, true)">{{ record.name }}</button>
                </li>
              </ul>
            </template>
            <template v-else-if="barcodeDefinitions.meta.totalCount === 0 && matches.meta.totalCount === 0 && query === barcodeCode">
              <p v-if="barcodeLookingUp" role="status">Looking up…</p>
              <BarcodeSuggestionCard v-for="(suggestion, index) in barcodeCards" :key="index" :suggestion="suggestion" @create="createBarcodeItem(suggestion)" />
              <button type="button" class="local-primary" @click="createBarcodeItem()">Type a name</button>
            </template>
            <LocalPackingItemCreate v-if="barcodeCreating" :inventory="inventory" :initial-name="barcodeInitialName" :initial-upc="barcodeCode" lock-upc
              @created="createdBarcodeItem" @cancel="closeBarcodeCreation" @review="reviewBarcodeCreation" @expired="failed(new LocalApiError(401, undefined, null))" />
          </section>
          <section v-if="described" class="local-result-section" aria-label="Descriptive box results">
            <div class="section-heading"><h2>Matching boxes</h2><span class="subtle">{{ described.meta.totalCount }} matches</span></div>
            <p v-if="!described.data.length" class="empty-note">No descriptive boxes matched.</p>
            <div v-else class="box-grid">
              <button v-for="box in described.data" :key="box.id" class="box-card" type="button" @click="openBox(box.id)">
                <span class="box-card-icon"><LocalIcon name="box" /></span><span class="box-card-num">BOX {{ box.number }}</span>
                <strong>{{ box.label || 'Untitled box' }}</strong>
                <BoxPackingBadges :state="searchBoxStates[box.id]" />
                <span class="box-location">{{ box.description || physicalDescription(box) }}</span>
                <span class="box-location">{{ locationName(box.locationId) }}</span>
                <span class="box-card-open">{{ qrDescription(box) }} · {{ contentsDescription(box) }}</span>
              </button>
            </div>
            <LocalPageNav :meta="described.meta" label="Box results" @page="boxResultsPage" />
          </section>
        </template>
        <PackView v-else-if="task === 'pack' && boxes" mode="list" :inventory="inventory" :locations="locations" :location-name="locationName"
        :physical-description="physicalDescription" :qr-description="qrDescription" :contents-description="contentsDescription"
          :boxes="boxes" :box-filter="boxFilter" :exclude-box-id="anotherBox" @open-box="pickPackingBox" @page="browse($event)" />
        <p v-else-if="view === 'search' && submitted" class="empty-note">Search for an item or box to get started. Choose Move items to transfer recorded stock.</p>
        <FindLanding v-else-if="(currentRoute?.kind === 'workspace' || currentRoute?.kind === 'scanner') && currentRoute.page === 'find' && !submitted && !barcodeCode && !barcodeDefinitions && !selected && !movement && !form && !boxItemEditor"
          v-bind="landingBindings" @scan="openSearchScanner" />
      </template>
      </template>
      <PackView v-else-if="movement?.kind === 'pack'" mode="packing" :inventory="inventory" :locations="locations" :location-name="locationName"
        :physical-description="physicalDescription" :qr-description="qrDescription" :contents-description="contentsDescription"
        :box="movement.box" :session-id="packing?.sessionId ?? null" :packing-busy="packingBusy" :packing-error="packingError" :account-id="accountId"
        @catalogue-changed="loadLookups" @cancel="refreshMovement" @review="reviewPacking" @summary-action="summaryAction" @details="packingDetails" @expired="failed(new LocalApiError(401, undefined, null))" />
      <BoxView :inventory="inventory" :locations="locations" :catalogue="catalogue" :location-warning="lookupLoading || lookupLimited || !!lookupError"
        :packing-link="packingLink" :location-name="locationName" :physical-description="physicalDescription" :qr-description="qrDescription" :contents-description="contentsDescription" :item-name="itemName"
        :movement="movement" :form="form" :box-item-editor="boxItemEditor"
        @refresh-movement="refreshMovement" @cancel-movement="cancelMovement" @saved="saved" @cancel-form="cancelForm" @review="review"
        @route-action="referenceActionRoute" @action-closed="closeReferenceAction" @refresh-edited-box-item="refreshEditedBoxItem" @close-box-item-editor="closeBoxItemEditor"
        @expired="failed(new LocalApiError(401, undefined, null))" />
      </template>
  </AppShell>
</template>

