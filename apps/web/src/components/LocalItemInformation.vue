<script setup lang="ts">
import { durationText } from '../unitText'
import DateText from './ui/DateText.vue'
import { nextTick, inject, onMounted, onBeforeUnmount, ref, shallowRef, computed, watch } from 'vue'
import { purposeLabel, rowMarkers, useModuleStates } from '../workspaces'
import ModuleTeasers from './ModuleTeasers.vue'
import ModuleItemSlots from './ModuleItemSlots.vue'
import LocalIcon from './LocalIcon.vue'
import LocalSegmentDetails from './LocalSegmentDetails.vue'
import LocalStockGroupUnits from './LocalStockGroupUnits.vue'
import StockPlaceRow from './StockPlaceRow.vue'
import { addQuantities, type TotalQuantity } from '../quantity'
import { displayGroupLabel, groupRows, type Member } from '../stockDetailGroups'
import { useToastStore } from '../stores/toasts'
import ItemStockFilterPanel from './ItemStockFilters.vue'
import LocalMediaGallery from './LocalMediaGallery.vue'
import LocalItemActivity from './LocalItemActivity.vue'
import LocalItemTextForm from './LocalItemTextForm.vue'
import LocalIndividualAsset from './LocalIndividualAsset.vue'
import LocalAssetPurchase from './LocalAssetPurchase.vue'
import LocalStockDetails from './LocalStockDetails.vue'
import LocalConsumeStock from './LocalConsumeStock.vue'
import LocalPageNav from './LocalPageNav.vue'
import LocalMovementForm from './LocalMovementForm.vue'
import { isStoredBarcode } from '../productBarcode'
import { locationPath } from '../locationPath'
import { findArtworkKey } from '../findArtwork'
import { localRouteHash, itemStockFilters, itemStockFilterKeys, type ItemStockFilters, type ItemAction, type ItemSection, type StockAction } from '../localRoutes'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, assertItemInformation, assertPackingMatch, catalogueBasis, quantityText, stockQuantitySuffix,
  sameQuantity, countedOne, countedMultiple, isCounted, positivePackingAmount, eligibleAssetCount,
  type InventoryClient, type PackingItem, type PackingMatch, type ItemInformation, type StockDetails } from '../packingQuantity'

type Item = PackingItem
type Match = PackingMatch
type Location = LocalInventory['Location']
const props = defineProps<{ itemId: string; inventory: InventoryClient; locations: Location[]; locationWarning: boolean; refreshKey?: number; initialAction?: ItemAction; groupId?: string; initialStockId?: string; initialStockAction?: StockAction; initialSection?: ItemSection; backLabel?: string; stockFilters?: ItemStockFilters }>()
const artwork = inject(findArtworkKey, null)
const emit = defineEmits<{ back: []; edit: [Item]; box: [string]; viewed: [Item]; expired: []; changed: []; editing: [boolean]; textOpen: [boolean]; stockSelection: [string]; sectionSelection: [ItemSection]; stockAction: [string, StockAction]; stockActionClosed: []; stockFilters: [ItemStockFilters] }>()
const information = shallowRef<ItemInformation | null>(null)
const placements = shallowRef<{ data: Match[]; meta: LocalInventory['SearchMatchPage']['meta'] } | null>(null)
const filters = computed(() => itemStockFilters(props.stockFilters ?? {}))
const filterKey = computed(() => JSON.stringify(itemStockFilterKeys.map(key => filters.value[key] ?? null)))
const stockRows = computed(() => groupRows(placements.value?.data ?? []))
let detailsReloaded = false
const detailTarget = shallowRef<{ row: Match; member?: Member; unit?: number; segmentOnly?: boolean } | null>(null)
const undoBusy = ref(false)
const toasts = useToastStore()
const stockSection = ref<HTMLElement | null>(null)
let detailToast: number | undefined
let detailOpener: HTMLElement | null = null
let detailPlacementId = ''
const filtered = computed(() => Object.keys(filters.value).length > 0)
const stockSummary = shallowRef<{ amount: number | TotalQuantity; places: number } | null>(null)
const countError = ref(false)
const stockCountText = computed(() => {
  const summary = stockSummary.value
  if (!summary) return ''
  const amount = quantityText(summary.amount, true)
  const count = typeof summary.amount === 'number' || summary.amount.unit === 'count'
  const total = information.value?.recordedQuantity
  const prefix = filtered.value && count && total !== undefined ? amount + ' of ' + quantityText(total, true) : amount
  const itemWord = count ? (amount === '1' && !filtered.value ? ' item' : ' items') : ''
  return prefix + itemWord + ' in ' + summary.places + (summary.places === 1 ? ' place' : ' places')
})
const boxes = shallowRef<{ id: string; number: number; label?: string | null }[]>([])
const boxesLoading = ref(false)
const boxesError = ref(false)
let boxesGeneration = 0
let boxesLoaded = false
const loading = ref(false)
const pageLoading = ref(false)
const error = ref('')
const pageError = ref('')
const selectedStockId = ref(props.initialStockId ?? '')
const selectedStock = shallowRef<Match | null>(null)
const stockLoading = ref(false)
const stockError = ref('')
const stockActionError = ref('')
const stockDetails = shallowRef<StockDetails | null>(null)
const lotPlacement = shallowRef<Match | null>(null)
const consumePlacement = shallowRef<Match | null>(null)
const unitAsset = shallowRef<LocalInventory['PlacementAssetState'] | V2['PlacementAssetState'] | null>(null)
const unitPurchase = shallowRef<LocalInventory['PurchaseWarrantyState'] | null>(null)
const unitLoading = ref(false)
const unitError = ref('')
let stockGeneration = 0
const tab = ref<ItemSection>(props.initialSection ?? 'stock')
const moving = shallowRef<Match | null>(null)
const textOriginal = shallowRef<ItemInformation | null>(null)
const assetPlacement = shallowRef<Match | null>(null)
const purchasePlacement = shallowRef<Match | null>(null)
const item = computed(() => information.value?.item)
const barcodes = computed(() => item.value?.barcodes ?? (item.value?.upc && isStoredBarcode(item.value.upc) ? [item.value.upc] : []))
const oldCode = computed(() => item.value?.upc && !isStoredBarcode(item.value.upc) ? item.value.upc : '')
const candidate = computed(() => isCandidate(props.inventory))
function assetAllowed(row: Match) {
  if (!eligibleAssetCount(row.placement.quantity, candidate.value)) return false
  // A selected record has stock details; a list row must be checked by the editor.
  if (selectedStockId.value === row.placement.id)
    return (!candidate.value || !!stockDetails.value) && !stockDetails.value?.lot
  return true
}
function validateMatch(row: Match) {
  assertPackingMatch(row, candidate.value)
  if (row.item.id !== props.itemId || row.placement.itemId !== props.itemId ||
      row.item.groupId !== props.inventory.groupId || row.placement.groupId !== props.inventory.groupId ||
      (row.container ? row.container.groupId !== props.inventory.groupId || row.container.id !== row.placement.containerId
        : !!row.placement.containerId)) throw new Error('Unexpected stock scope')
  if (candidate.value && item.value && catalogueBasis(row.item) !== catalogueBasis(item.value))
    throw new Error('Catalogue basis changed')
}
const hasLocations = computed(() => selectedStockId.value
  ? !!(selectedStock.value?.effectiveLocationId || selectedStock.value?.container)
  : (placements.value?.data ?? []).some(row => !!row.effectiveLocationId || !!row.container))
let active = true
let generation = 0
let pendingInitialAction = props.initialAction
let pendingStockAction = props.initialStockAction

function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    information.value = null
    placements.value = null
    emit('expired')
    return true
  }
  return false
}
function validateDetails(row: Match, details: StockDetails) {
  if (details.placementId !== row.placement.id || details.itemId !== props.itemId ||
      details.version !== row.placement.version || !sameQuantity(details.quantity, row.placement.quantity) ||
      ![null, 'household', 'sale'].includes(details.purpose) || row.purpose !== details.purpose) throw new Error('Unexpected stock details')
}
function resetCount() {
  stockSummary.value = null
  countError.value = false
}
function summarizeStock(rows: Match[]) {
  const places = new Set<string>()
  let amount: number | TotalQuantity | undefined
  for (const row of rows) {
    const quantity = row.placement.quantity
    if (!positivePackingAmount(quantity)) continue
    if (row.container) places.add('box:' + row.container.id)
    else if (row.effectiveLocationId) places.add('place:' + row.effectiveLocationId)
    if (amount === undefined) amount = quantity
    else if (typeof amount === 'number' && typeof quantity === 'number') {
      amount += quantity
      if (!Number.isSafeInteger(amount)) throw new Error('Stock count unavailable')
    } else if (typeof amount !== 'number' && typeof quantity !== 'number') amount = addQuantities(amount, quantity)
    else throw new Error('Unexpected stock basis')
  }
  const recorded = information.value?.recordedQuantity
  return { amount: amount ?? (recorded && typeof recorded !== 'number' ? { ...recorded, amount: recorded.unit === 'count' ? '0' : '0.000000' } : 0), places: places.size }
}
async function readStockPage(page: number, scope: ItemStockFilters, rememberRequest?: number) {
  if (Object.keys(scope).length) {
    const response = await props.inventory.stockView({ itemId: props.itemId, ...scope, page, pageSize: 24 })
    for (const { match, details } of response.data) {
      validateMatch(match)
      validateDetails(match, details)
      if (!positivePackingAmount(details.quantity) ||
          (scope.containerId && match.placement.containerId !== scope.containerId) ||
          (scope.purpose && details.purpose !== (scope.purpose === 'unassigned' ? null : scope.purpose)) ||
          (scope.expiry && details.lot?.expiresOn != null) ||
          (scope.expiresBy && (!details.lot?.expiresOn || details.lot.expiresOn > scope.expiresBy)))
        throw new Error('Unexpected filtered stock response')
    }
    return { data: response.data.map(row => row.match), meta: response.meta }
  }
  const response = await props.inventory.itemPlacements(props.itemId, { page, pageSize: 24 })
  for (const row of response.data) validateMatch(row)
  if (rememberRequest !== undefined && active && rememberRequest === generation && item.value)
    artwork?.rememberItemPlace(item.value, response)
  return response
}
async function loadSummary(request: number, response: NonNullable<typeof placements.value>, scope: ItemStockFilters) {
  try {
    const rows = [...response.data]
    const pages = Math.ceil(response.meta.totalCount / response.meta.pageSize)
    for (let page = 1; page <= pages; page++) {
      if (page === response.meta.page) continue
      const other = await readStockPage(page, scope)
      if (!active || request !== generation) return
      if (other.meta.page !== page || other.meta.totalCount !== response.meta.totalCount ||
          other.meta.pageSize !== response.meta.pageSize) throw new Error('Stock changed')
      rows.push(...other.data)
    }
    if (!active || request !== generation) return
    if (rows.length !== response.meta.totalCount || new Set(rows.map(row => row.placement.id)).size !== rows.length)
      throw new Error('Stock changed')
    stockSummary.value = summarizeStock(rows)
  } catch (cause) {
    if (active && request === generation && !expired(cause)) countError.value = true
  }
}
async function loadBoxes() {
  if (boxesLoaded || boxesLoading.value) return
  const request = ++boxesGeneration
  boxesLoading.value = true
  boxesError.value = false
  try {
    const found = new Map<string, typeof boxes.value[number]>()
    for (let page = 1; ; ++page) {
      // Only boxes actually holding this item, including boxes beyond the visible page.
      const result = await props.inventory.itemPlacements(props.itemId, { page, pageSize: 200 })
      if (!active || request !== boxesGeneration) return
      for (const row of result.data) {
        validateMatch(row)
        if (row.container && positivePackingAmount(row.placement.quantity)) found.set(row.container.id, row.container)
      }
      if (!result.data.length || page * result.meta.pageSize >= result.meta.totalCount) break
    }
    boxes.value = [...found.values()].sort((a, b) => a.number - b.number)
    boxesLoaded = true
  } catch (cause) {
    if (active && request === boxesGeneration && !expired(cause)) boxesError.value = true
  } finally { if (request === boxesGeneration) boxesLoading.value = false }
}
function changeFilters(value: ItemStockFilters) { emit('stockFilters', value) }
async function loadPage(page = 1) {
  const request = ++generation
  pageLoading.value = true
  placements.value = null
  const scope = filters.value
  const isFiltered = filtered.value
  if (!isFiltered) artwork?.forgetItemPlace(props.itemId)
  pageError.value = ''
  resetCount()
  try {
    if (scope.containerId) void loadBoxes()
    const response = await readStockPage(page, scope, request)
    if (!active || request !== generation) return
    placements.value = response
    void loadSummary(request, response, scope)
  } catch (cause) {
    if (active && !expired(cause) && request === generation) pageError.value = 'Stock places could not be loaded.'
  } finally {
    if (active && request === generation) pageLoading.value = false
  }
}
async function loadSelectedStock() {
  const id = selectedStockId.value
  const request = ++stockGeneration
  selectedStock.value = null
  stockDetails.value = null
  unitAsset.value = null
  unitPurchase.value = null
  unitLoading.value = false
  unitError.value = ''
  stockError.value = ''
  stockActionError.value = ''
  stockLoading.value = !!id
  if (!id) return
  try {
    const result = await props.inventory.placementInformation(id)
    if (!active || request !== stockGeneration) return
    const row = result.data
    validateMatch(row)
    if (row.placement.id !== id || row.placement.itemId !== props.itemId ||
        row.item.id !== props.itemId || row.placement.groupId !== row.item.groupId ||
        (props.groupId && row.item.groupId !== props.groupId) ||
        (row.container && (row.container.groupId !== row.item.groupId ||
          row.container.id !== row.placement.containerId)) ||
        (!row.container && row.placement.containerId)) throw new Error('Unexpected stock record')
    selectedStock.value = row
    const details = await props.inventory.stockDetails(id)
    if (!active || request !== stockGeneration) return
    if (details.data.placementId !== id || details.data.itemId !== props.itemId ||
        details.data.version !== row.placement.version || !sameQuantity(details.data.quantity, row.placement.quantity)) throw new Error('Stock details changed')
    stockDetails.value = details.data
    if (countedOne(row.placement.quantity) && !details.data.lot) {
      unitLoading.value = true
      try {
        const [assetResult, purchaseResult] = await Promise.all([
          props.inventory.placementAsset(id), props.inventory.purchaseWarranty(id),
        ])
        if (!active || request !== stockGeneration) return
        const asset = assetResult.data
        const purchase = purchaseResult.data
        if (asset.placementId !== id || purchase.placementId !== id || !eligibleAssetCount(asset.quantity, candidate.value) || !countedOne(asset.quantity) ||
            asset.version !== row.placement.version || purchase.version !== row.placement.version ||
            (asset.asset?.id ?? null) !== purchase.assetId) throw new Error('Unit details changed')
        unitAsset.value = asset
        unitPurchase.value = purchase
      } catch (cause) {
        if (active && request === stockGeneration && !expired(cause)) unitError.value = 'Unit details unavailable or changed. Refresh to review current information.'
      } finally {
        if (active && request === stockGeneration) unitLoading.value = false
      }
    }
  } catch (cause) {
    if (active && !expired(cause) && request === stockGeneration) {
      stockError.value = 'Stock record could not be opened. It may be unavailable or inaccessible.'
    }
  } finally {
    if (active && request === stockGeneration) stockLoading.value = false
  }
}
function selectStock(id: string) {
  pendingStockAction = undefined
  selectedStockId.value = id
  tab.value = 'stock'
  emit('stockSelection', id)
  void loadSelectedStock()
}
function selectSection(section: ItemSection) {
  if (section === tab.value && !selectedStockId.value) return
  pendingStockAction = undefined
  selectedStockId.value = ''
  tab.value = section
  emit('sectionSelection', section)
  void loadSelectedStock()
}
async function load(recordView = false) {
  loading.value = true
  error.value = ''
  information.value = null
  placements.value = null
  ++generation
  resetCount()
  ++boxesGeneration
  boxesLoaded = false
  boxesLoading.value = false
  boxes.value = []
  try {
    const result = await props.inventory.itemInformation(props.itemId)
    if (!active) return
    if (result.data.item.id !== props.itemId || (props.groupId && result.data.item.groupId !== props.groupId)) {
      throw new Error('Unexpected item')
    }
    assertItemInformation(result.data, candidate.value)
    if (result.data.item.groupId !== props.inventory.groupId) throw new Error('Unexpected item scope')
    information.value = result.data
    if (recordView) emit('viewed', result.data.item)
    await Promise.all([loadPage(), loadSelectedStock()])
  } catch (cause) {
    if (active && !expired(cause)) error.value = 'Item information could not be loaded.'
  } finally { if (active) loading.value = false }
  if (active && pendingStockAction) {
    const operation = pendingStockAction
    pendingStockAction = undefined
    const row = selectedStock.value
    if (information.value && row && row.placement.id === selectedStockId.value) {
      if (operation === 'move' && positivePackingAmount(row.placement.quantity)) move(row)
      else if (operation === 'asset' && assetAllowed(row)) openAsset(row)
      else if (operation === 'purchase' && assetAllowed(row) && countedOne(row.placement.quantity)) openPurchase(row)
      else if (operation === 'lot' && positivePackingAmount(row.placement.quantity)) openLot(row)
      else if (operation === 'consume' && positivePackingAmount(row.placement.quantity) && stockDetails.value && !stockDetails.value.assetId) openConsume(row)
      else {
        stockActionError.value = operation === 'move' ? 'Moving requires a positive recorded quantity.'
          : operation === 'asset' ? (candidate.value ? 'Identifying requires positive counted stock without a batch.' : 'Identifying requires a positive recorded quantity.')
          : operation === 'consume' ? 'Consumption requires positive, non-asset stock.'
          : candidate.value ? 'This action requires one counted unit without a batch.' : 'This action requires one recorded unit.'
        emit('stockActionClosed')
      }
    } else emit('stockActionClosed')
  }
  if (active && information.value && pendingInitialAction) {
    const action = pendingInitialAction
    pendingInitialAction = undefined
    if (action === 'edit') emit('edit', information.value.item)
    else beginText()
  }
}
function groupFor(row: Match) {
  return positivePackingAmount(row.placement.quantity) ? row.displayGroup : undefined
}
function groupQuantity(row: Match) { return groupFor(row)?.quantity ?? row.placement.quantity }
function expandable(row: Match) {
  if (!groupFor(row)) return false
  if (!wholeSegment(row)) return true
  return countedMultiple(row.placement.quantity)
}
function groupLabel(row: Match) { return groupFor(row) ? displayGroupLabel(row) : row.item.name }
function rowDescription(row: Match) {
  const label = groupLabel(row)
  const split = label.startsWith(row.item.name + ' (') && label.endsWith(')')
    ? label.slice(row.item.name.length + 2, -1) : label === row.item.name ? '' : label
  return [split, wholeSegment(row) ? row.placement.notes : null].filter(Boolean).join(' · ') || undefined
}
function wholeSegment(row: Match) {
  const total = groupQuantity(row)
  const quantity = row.placement.quantity
  return typeof total === 'number' || typeof quantity === 'number' ? total === quantity
    : total.unit === quantity.unit && total.amount === quantity.amount
}
const modules = useModuleStates()
function usePills(row: Match) {
  return rowMarkers(modules.value, { purpose: row.purpose, byPurpose: groupFor(row)?.byPurpose })
}
function boxName(row: Match) {
  return row.container ? 'Box ' + row.container.number + (row.container.label ? ' · ' + row.container.label : '') : undefined
}
function stockPlaceName(row: Match) {
  return row.effectiveLocationId ? locationPath(row.effectiveLocationId, props.locations) : 'No recorded place'
}
function boxHref(row: Match) {
  return row.container ? localRouteHash({ kind: 'resource', resource: 'boxes', groupId: props.inventory.groupId, id: row.container.id }) : undefined
}
function placeHref(row: Match) {
  return row.effectiveLocationId ? localRouteHash({ kind: 'resource', resource: 'locations', groupId: props.inventory.groupId, id: row.effectiveLocationId }) : undefined
}
function goToPlace(row: Match) {
  const href = placeHref(row)
  if (href) window.location.hash = href
}
function stockActions(row: Match, choose: (action: string) => void, member?: Member, unit?: number, exact?: Match, disabled = false) {
  const target = exact ?? row
  const multipleSegments = !member && !wholeSegment(row)
  const group = !member && expandable(row)
  const unavailable = disabled || undoBusy.value
  const positive = positivePackingAmount(target.placement.quantity)
  const action = (label: string, onSelect: () => void, disabled = false) => ({ label, onSelect, disabled: unavailable || disabled })
  return [
    action('View', () => selectStock(target.placement.id)),
    action(target.container ? 'Go to box' : 'Go to place', () => {
      if (target.container) emit('box', target.container.id)
      else goToPlace(target)
    }, !target.container && !target.effectiveLocationId),
    action('Move', () => multipleSegments ? choose('move') : move(target), !positive),
    action('Details', () => groupFor(row) ? editDetails(row, member, unit, !group && !member) : selectStock(target.placement.id)),
    action('Intended use & batch', () => multipleSegments ? choose('edit intended use & batch') : openLot(target), !positive),
    ...(!group && assetAllowed(target) ? [
      action(countedMultiple(target.placement.quantity) ? 'Identify one item' : 'Serial & model', () => openAsset(target)),
      ...(countedOne(target.placement.quantity) ? [action('Purchase & warranty', () => openPurchase(target))] : []),
    ] : []),
  ]
}
function editDetails(row: Match, member?: Member, unit?: number, segmentOnly = false) {
  if (detailTarget.value || undoBusy.value || !groupFor(row)) return
  if (detailToast !== undefined) { toasts.dismiss(detailToast); detailToast = undefined }
  detailOpener = document.activeElement instanceof HTMLElement ? document.activeElement : null
  detailPlacementId = row.placement.id
  detailsReloaded = false
  detailTarget.value = { row, member, unit, segmentOnly }
  emit('editing', true)
}
async function restoreDetailFocus() {
  await nextTick()
  if (!active) return
  if (detailOpener?.isConnected && !detailOpener.matches(':disabled')) detailOpener.focus()
  else if (stockSection.value) {
    const row = [...stockSection.value.querySelectorAll<HTMLElement>('[data-stock-placement]')].find(node => node.dataset.stockPlacement === detailPlacementId)
    ;(row?.querySelector<HTMLElement>('button[aria-haspopup=menu]') ?? stockSection.value).focus()
  }
  else document.querySelector<HTMLElement>('.item-information h1')?.focus()
  detailOpener = null
}
async function closeDetails() {
  detailTarget.value = null
  if (detailsReloaded) {
    await load()
    if (!active) return
    emit('changed')
  }
  emit('editing', false)
  void restoreDetailFocus()
}
async function completeDetails(changeId: string | null, message: string) {
  detailTarget.value = null
  await load()
  if (!active) return
  emit('changed')
  emit('editing', false)
  detailToast = toasts.show({ message, timeout: 10000,
    ...(changeId ? { action: { label: 'Undo', handler: () => undoDetails(changeId) } } : {}) })
  void restoreDetailFocus()
}
async function undoDetails(changeId: string) {
  if (!active || undoBusy.value || detailTarget.value) return
  undoBusy.value = true
  emit('editing', true)
  let message = 'Details restored'
  try {
    try { await props.inventory.undoSegmentDetails(changeId, newActionKey()) }
    catch (cause) {
      if (expired(cause)) return
      message = cause instanceof LocalApiError && [404, 409, 412].includes(cause.status)
        ? "Can't undo. Changed since." : 'Undo not confirmed. Reloaded.'
    }
    await load()
    if (active) {
      emit('changed')
      toasts.show({ message })
    }
  } finally { if (active) { undoBusy.value = false; emit('editing', false) } }
}
function placeName(row: Match) {
  const path = row.effectiveLocationId ? locationPath(row.effectiveLocationId, props.locations) : 'No recorded location'
  return row.container ? 'Box ' + row.container.number + (row.container.label ? ' · ' + row.container.label : '') + ' · ' + path : path
}
function move(row: Match) {
  if (!positivePackingAmount(row.placement.quantity)) return
  moving.value = row
  emit('stockAction', row.placement.id, 'move')
  emit('editing', true)
}
function cancelMove() {
  moving.value = null
  emit('stockActionClosed')
  emit('editing', false)
}
function photoChanged(before: number, after: number) {
  if (information.value?.item.version === before) {
    const withVersion = <T extends ItemInformation>(original: T): T => ({ ...original, item: { ...original.item, version: after } })
    information.value = withVersion(information.value)
  } else {
    void load()
  }
  emit('changed')
}
function beginText() {
  if (loading.value || !information.value) return
  textOriginal.value = information.value
  emit('textOpen', true)
  emit('editing', true)
}
function cancelText() {
  textOriginal.value = null
  emit('textOpen', false)
  emit('editing', false)
}
async function reloadText() {
  textOriginal.value = null
  emit('textOpen', false)
  await load()
  if (active) {
    emit('changed')
    emit('editing', false)
  }
}
function openAsset(row: Match) {
  if (!assetAllowed(row)) return
  assetPlacement.value = row
  emit('stockAction', row.placement.id, 'asset')
  emit('editing', true)
}
function closeAsset() {
  assetPlacement.value = null
  emit('stockActionClosed')
  emit('editing', false)
}
async function reloadAsset(placementId?: string) {
  const source = assetPlacement.value?.placement.id
  assetPlacement.value = null
  emit('stockActionClosed')
  if (placementId && placementId !== source) {
    selectedStockId.value = placementId
    tab.value = 'stock'
    emit('stockSelection', placementId)
  }
  await load()
  if (active) {
    emit('changed')
    emit('editing', false)
  }
}
function openConsume(row: Match) {
  if (!positivePackingAmount(row.placement.quantity) || !stockDetails.value || stockDetails.value.placementId !== row.placement.id || stockDetails.value.assetId) return
  consumePlacement.value = row
  emit('stockAction', row.placement.id, 'consume')
  emit('editing', true)
}
function closeConsume() {
  consumePlacement.value = null
  emit('stockActionClosed')
  emit('editing', false)
}
async function reloadConsume() {
  consumePlacement.value = null
  emit('stockActionClosed')
  await load()
  if (active) { emit('changed'); emit('editing', false) }
}
function openLot(row: Match) {
  if (!positivePackingAmount(row.placement.quantity)) return
  lotPlacement.value = row
  emit('stockAction', row.placement.id, 'lot')
  emit('editing', true)
}
function closeLot() {
  lotPlacement.value = null
  emit('stockActionClosed')
  emit('editing', false)
}
async function reloadLot(id?: string) {
  const source = lotPlacement.value?.placement.id
  lotPlacement.value = null
  emit('stockActionClosed')
  if (id && id !== source) {
    selectedStockId.value = id
    tab.value = 'stock'
    emit('stockSelection', id)
  }
  await load()
  if (active) { emit('changed'); emit('editing', false) }
}
function openPurchase(row: Match) {
  if (!assetAllowed(row) || !countedOne(row.placement.quantity)) return
  purchasePlacement.value = row
  emit('stockAction', row.placement.id, 'purchase')
  emit('editing', true)
}
function closePurchase() {
  purchasePlacement.value = null
  emit('stockActionClosed')
  emit('editing', false)
}
async function reloadPurchase() {
  purchasePlacement.value = null
  emit('stockActionClosed')
  await load()
  if (active) {
    emit('changed')
    emit('editing', false)
  }
}
function moved() {
  cancelMove()
  emit('changed')
  void load()
}
watch(filterKey, () => {
  if (!filtered.value) resetCount()
  if (information.value) void loadPage()
})
watch(() => props.refreshKey, () => void load())
onMounted(() => void load(true))
onBeforeUnmount(() => { active = false; ++generation; ++stockGeneration; ++boxesGeneration; if (detailToast !== undefined) toasts.dismiss(detailToast) })
</script>
<template>
  <section class="item-information" aria-label="Item information">
    <h1 v-if="!item || !information" class="comb-visually-hidden">Items</h1>
    <LocalItemTextForm v-if="textOriginal" :original="textOriginal" :inventory="inventory"
      @saved="reloadText" @review="reloadText" @cancel="cancelText" @expired="emit('expired')" />
    <LocalConsumeStock v-else-if="consumePlacement" :placement-id="consumePlacement.placement.id"
      :item-id="consumePlacement.item.id" :item-name="consumePlacement.item.name" :inventory="inventory"
      :expected-basis="candidate ? catalogueBasis(consumePlacement.item) : undefined"
      @saved="reloadConsume" @review="reloadConsume" @cancel="closeConsume" @expired="emit('expired')" />
    <LocalStockDetails v-else-if="lotPlacement" :placement-id="lotPlacement.placement.id"
      :item-id="lotPlacement.item.id" :item-name="lotPlacement.item.name" :inventory="inventory"
      :expected-basis="candidate ? catalogueBasis(lotPlacement.item) : undefined"
      @saved="reloadLot" @review="reloadLot" @cancel="closeLot" @expired="emit('expired')" />
    <LocalAssetPurchase v-else-if="purchasePlacement" :placement-id="purchasePlacement.placement.id"
      :item-id="purchasePlacement.item.id" :item-name="purchasePlacement.item.name" :inventory="inventory"
      :default-warranty-duration="item?.defaultWarrantyDuration" :default-warranty-unit="item?.defaultWarrantyUnit" @saved="reloadPurchase"
      @review="reloadPurchase" @cancel="closePurchase" @expired="emit('expired')" />
    <LocalIndividualAsset v-else-if="assetPlacement" :placement-id="assetPlacement.placement.id"
      :item-id="assetPlacement.item.id" :item-name="assetPlacement.item.name" :expected-quantity="assetPlacement.placement.quantity" :inventory="inventory" @saved="reloadAsset"
      @review="reloadAsset" @cancel="closeAsset" @expired="emit('expired')" />
    <LocalMovementForm v-else-if="moving" :action="{ kind: 'transfer', placement: moving.placement, itemName: moving.item.name }"
      :inventory="inventory" :locations="locations" :catalogue="[moving.item]" :lookup-warning="locationWarning"
      @saved="moved" @review="moved" @cancel="cancelMove" @expired="emit('expired')" />
    <LocalSegmentDetails v-if="detailTarget" :row="detailTarget.row" :member="detailTarget.member" :unit="detailTarget.unit"
      :segment-only="detailTarget.segmentOnly" :inventory="inventory" :filtered="filtered"
      @close="closeDetails" @expired="emit('expired')" @completed="completeDetails" @reloaded="detailsReloaded = true" @review="completeDetails(null, 'Changed elsewhere. Reloaded.')" />
    <header class="item-detail-toolbar">
      <button type="button" class="text-button" @click="emit('back')">← {{ backLabel || 'Items' }}</button>
      <div class="item-detail-tools">
        <button v-if="item" type="button" class="small-action" @click="emit('edit', item)">{{ selectedStockId ? 'Edit shared product details' : 'Edit item details' }}</button>
        <button v-if="item" type="button" class="small-action" :disabled="loading" @click="beginText">Edit description &amp; notes</button>
      </div>
    </header>
    <p v-if="loading" role="status">Loading item information…</p>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load(true)">Retry</button></p>
    <template v-if="item && information">
      <div class="item-overview">
        <div class="item-detail-media">
          <LocalMediaGallery :key="item.id" kind="item" :resource-id="item.id" :resource-title="item.name" :inventory="inventory" @expired="emit('expired')" @changed="photoChanged" />
          <p v-if="selectedStockId" class="subtle item-photo-context">Photos are shared with the catalogue item.</p>
        </div>
        <div class="item-overview-details">
          <p class="item-detail-kicker">{{ selectedStockId ? 'This item at this location' : candidate && catalogueBasis(item) !== 'count' ? 'All recorded stock' : 'All owned copies' }}</p>
          <h1 tabindex="-1">{{ item.name }}
            <span v-if="selectedStock" class="item-title-quantity">— {{ quantityText(selectedStock.placement.quantity) }} recorded</span>
            <span v-else-if="!selectedStockId" class="item-title-quantity">— {{ quantityText(information.recordedQuantity, true) }} recorded</span>
          </h1>
          <div class="item-capabilities">
            <span v-if="hasLocations"><LocalIcon name="location" /> Locatable</span>
            <span v-if="item.category" class="item-category-chip"><LocalIcon name="items" /> {{ item.category }}</span>
            <span v-if="candidate" class="item-category-chip">Basis: {{ catalogueBasis(item) }}</span>
          </div>
          <p v-if="information.description" class="item-catalogue-text item-description">{{ information.description }}</p>
          <p v-else class="subtle item-description">No description recorded.</p>
          <section v-if="selectedStockId" class="item-selected-stock" aria-label="Selected stock record">
            <div class="item-stock-heading">
              <h2>This item</h2>
              <button type="button" class="text-button" aria-label="Back to all stock" @click="selectStock('')">{{ candidate && catalogueBasis(item) !== 'count' ? 'View all recorded stock' : 'View all owned copies' }}</button>
            </div>
            <p v-if="stockActionError" role="alert">{{ stockActionError }}</p>
            <p v-if="stockLoading" role="status">Loading stock record…</p>
            <p v-if="stockError" role="alert">{{ stockError }} <button type="button" class="small-action" @click="loadSelectedStock">Retry</button></p>
            <template v-if="selectedStock">
              <div class="item-field-grid item-context-fields">
                <div><span>Quantity here</span><strong class="item-quantity-value">{{ quantityText(selectedStock.placement.quantity) }}</strong></div>
                <div><span>Location</span><strong class="item-location-value"><LocalIcon name="location" /> {{ placeName(selectedStock) }}</strong></div>
                <div><span>Total owned</span><strong>{{ quantityText(information.recordedQuantity, true) }} recorded across all stock</strong></div>
                <div><span>Barcodes</span><strong v-if="!barcodes.length && !oldCode">No barcodes yet</strong>
                  <strong v-for="(code, index) in barcodes" :key="code" class="type-page-barcode">{{ code }}<small v-if="index === 0"> · Main</small></strong>
                  <strong v-if="oldCode" class="type-page-barcode">Old code: {{ oldCode }}</strong></div>
              </div>
              <section v-if="stockDetails" aria-label="Batch and intended use" class="item-unit-details">
                <h3>Batch &amp; intended use</h3>
                <div class="item-field-grid item-context-fields">
                  <div v-if="purposeLabel(modules, stockDetails.purpose)"><span>Intended use</span><strong>{{ purposeLabel(modules, stockDetails.purpose) }}</strong></div>
                  <div><span>Batch code</span><strong>{{ stockDetails.lot?.batchCode || 'Not recorded' }}</strong></div>
                  <div><span>Production date</span><strong><DateText :value="stockDetails.lot?.producedOn" absolute /></strong></div>
                  <div><span>Expiry date</span><strong><DateText :value="stockDetails.lot?.expiresOn" absolute /></strong></div>
                </div>
              </section>
              <section v-if="countedOne(selectedStock.placement.quantity) && !stockDetails?.lot" aria-label="Details for this unit" class="item-unit-details">
                <h3>Serial number, purchase &amp; warranty</h3>
                <p v-if="unitLoading" role="status">Loading unit details…</p>
                <p v-else-if="unitError" role="alert">{{ unitError }} <button type="button" class="small-action" @click="loadSelectedStock">Refresh</button></p>
                <div v-else-if="unitAsset && unitPurchase" class="item-field-grid item-context-fields">
                  <div><span>Serial number</span><strong>{{ unitAsset.asset?.serialNumber || 'Not recorded' }}</strong></div>
                  <div><span>Model number</span><strong>{{ unitAsset.asset?.modelNumber || 'Not recorded' }}</strong></div>
                  <div><span>Purchase date</span><strong><DateText :value="unitPurchase.purchase?.purchaseDate" absolute /></strong></div>
                  <div><span>Purchase price</span><strong>{{ unitPurchase.purchase?.amount != null ? unitPurchase.purchase.currency + ' ' + unitPurchase.purchase.amount : 'Not recorded' }}</strong></div>
                  <div><span>Manufacturer warranty</span><strong>{{ unitPurchase.purchase?.warrantyDuration != null ? durationText(unitPurchase.purchase.warrantyDuration, unitPurchase.purchase.warrantyUnit) : 'Not recorded' }}</strong></div>
                  <div><span>Estimated manufacturer expiry</span><strong><DateText :value="unitPurchase.purchase?.estimatedManufacturerExpiry" absolute /></strong></div>
                  <div><span>Extension policy</span><strong>{{ unitPurchase.policy ? unitPurchase.policy.name + ' · v' + unitPurchase.policy.version : 'Not selected' }}</strong><small v-if="unitPurchase.policy && unitPurchase.policy.currentVersion !== unitPurchase.policy.version">Historical terms preserved</small></div>
                  <div><span>Estimated extended expiry</span><strong><DateText :value="unitPurchase.estimatedExtendedExpiry" absolute /></strong><small v-if="unitPurchase.estimatedExtendedExpiry">Estimate, not verified coverage</small></div>
                </div>
              </section>
              <p v-else-if="!stockDetails?.lot" class="subtle">{{ !isCounted(selectedStock.placement.quantity) ? 'Measured stock does not have individual serial or warranty records.' : countedMultiple(selectedStock.placement.quantity) ? 'Multiple units are counted together here. Identify one item to record its serial number or individual warranty without changing the total.' : 'No recorded unit here to attach individual details to.' }}</p>
              <div class="item-stock-actions" aria-label="Stock actions">
                <button v-if="groupFor(selectedStock)" type="button" class="small-action item-action-card" :disabled="undoBusy"
                  :aria-label="'Edit details, ' + selectedStock.item.name" @click="editDetails(selectedStock, undefined, undefined, true)">Edit details</button>
                <button v-if="positivePackingAmount(selectedStock.placement.quantity)" type="button" class="small-action item-action-card" @click="move(selectedStock)"><LocalIcon name="move" /><span>Move items</span></button>
                <button v-if="positivePackingAmount(selectedStock.placement.quantity) && stockDetails && !stockDetails.assetId" type="button" class="small-action item-action-card" @click="openConsume(selectedStock)"><span>Consume stock</span></button>
                <button v-if="selectedStock.container" type="button" class="small-action item-action-card" @click="emit('box', selectedStock.container.id)"><LocalIcon name="box" /><span>Open box</span></button>
                <button v-if="assetAllowed(selectedStock)" type="button" class="small-action item-action-card" @click="openAsset(selectedStock)"><LocalIcon name="tag" /><span>{{ countedMultiple(selectedStock.placement.quantity) ? 'Identify one item' : 'Serial & model' }}</span></button>
                <button v-if="assetAllowed(selectedStock) && countedOne(selectedStock.placement.quantity)" type="button" class="small-action item-action-card" @click="openPurchase(selectedStock)"><LocalIcon name="receipt" /><span>Purchase &amp; warranty</span></button>
                <button v-if="positivePackingAmount(selectedStock.placement.quantity)" type="button" class="small-action item-action-card" @click="openLot(selectedStock)"><LocalIcon name="tag" /><span>Batch &amp; intended use</span></button>
              </div>
              <p v-if="selectedStock.placement.locationNote" class="subtle">{{ selectedStock.placement.locationNote }}</p>
              <p v-if="selectedStock.placement.notes" class="item-catalogue-text">{{ selectedStock.placement.notes }}</p>
            </template>
          </section>
          <section v-else aria-label="Catalogue summary">
            <div class="item-field-grid item-context-fields">
              <div><span>Total recorded quantity</span><strong class="item-quantity-value">{{ quantityText(information.recordedQuantity, true) }}</strong></div>
              <div><span>Stock records</span><strong class="item-quantity-value">{{ information.placementCount.toLocaleString() }}</strong></div>
              <div><span>Category</span><strong>{{ item.category || 'Not recorded' }}</strong></div>
              <div><span>Barcodes</span><strong v-if="!barcodes.length && !oldCode">No barcodes yet</strong>
                  <strong v-for="(code, index) in barcodes" :key="code" class="type-page-barcode">{{ code }}<small v-if="index === 0"> · Main</small></strong>
                  <strong v-if="oldCode" class="type-page-barcode">Old code: {{ oldCode }}</strong></div>
            </div>
            <p class="subtle item-stock-guidance">Select an item at a location below to view or edit its individual details.</p>
          </section>
          <ModuleItemSlots place="actions" :item="item" :context="{ inventory, stock: selectedStock, disabled: loading || undoBusy }" />
          <ModuleTeasers place="item-page" :disabled="loading || undoBusy" />
          <p class="subtle item-quantity-note">Recorded quantities are not a physical stock confirmation.</p>
        </div>
      </div>
      <ModuleItemSlots place="sections" :item="item" :context="{ inventory, stock: selectedStock, disabled: loading || undoBusy }" />
      <div class="item-tab-bar" aria-label="Item information sections">
        <button type="button" :aria-pressed="tab === 'stock'" @click="selectSection('stock')">Stock & places</button>
        <button type="button" :aria-pressed="tab === 'history'" @click="selectSection('history')">Notes &amp; history</button>
        <button type="button" :aria-pressed="tab === 'details'" @click="selectSection('details')">Details</button>
      </div>
      <section v-if="tab === 'stock' && !selectedStockId" ref="stockSection" tabindex="-1" aria-label="Item stock places" class="item-detail-section">
        <ItemStockFilterPanel :filters="filters" :boxes="boxes" :boxes-loading="boxesLoading" :boxes-error="boxesError"
          @open="loadBoxes" @change="changeFilters">
          <template #count>
            <span class="subtle" aria-live="polite" aria-atomic="true">{{ stockCountText || (placements && !countError ? 'Counting stock…' : '') }}</span>
          </template>
        </ItemStockFilterPanel>
        <p v-if="countError" role="status" class="subtle">Total unavailable <button type="button" class="small-action" @click="loadPage(placements?.meta.page ?? 1)">Retry</button></p>
        <p v-if="pageLoading" role="status">Loading stock places…</p>
        <p v-if="pageError" role="alert">{{ pageError }} <button type="button" class="small-action" @click="loadPage()">Retry</button></p>
        <div v-if="filtered && placements && !placements.meta.totalCount" class="empty-note">
          <p>No stock matches</p><button type="button" class="small-action" @click="changeFilters({})">Clear filters</button>
        </div>
        <p v-else-if="placements && !placements.data.length" class="subtle">No items on this page.</p>
        <div v-for="row in stockRows" :key="row.placement.id" class="item-stock-row" :data-stock-placement="row.placement.id">
          <LocalStockGroupUnits :row="row" :inventory="inventory" :expandable="expandable(row)" :disabled="undoBusy"
            @expired="emit('expired')" @review="completeDetails(null, 'Changed elsewhere. Reloaded.')">
            <template #default="{ open, toggle, controls, choose, busy }">
              <StockPlaceRow :name="row.item.name" :quantity="stockQuantitySuffix(groupQuantity(row), true)"
                :detail="rowDescription(row)"
                :box-name="boxName(row)" :box-href="boxHref(row)" :place-name="stockPlaceName(row)" :place-href="placeHref(row)"
                :pills="usePills(row)" :actions="stockActions(row, choose)" :expandable="expandable(row)"
                :expanded="open" :controls="controls" :disabled="undoBusy || busy"
                @toggle="toggle" @view="selectStock(row.placement.id)" />
              <p v-if="filtered && groupFor(row) && !wholeSegment(row)" class="subtle stock-group-filter-note">Whole group · not just filter matches</p>
            </template>
            <template #member="{ member, number, label, exact, disabled }">
              <StockPlaceRow :name="label" :quantity="number !== undefined ? '×1' : stockQuantitySuffix(member.quantity)"
                :box-name="boxName(exact)" :box-href="boxHref(exact)" :place-name="stockPlaceName(exact)" :place-href="placeHref(exact)"
                :pills="rowMarkers(modules, member)" :actions="stockActions(row, () => {}, member, number, exact, disabled)"
                :disabled="disabled" @view="selectStock(member.placementId)" />
            </template>
          </LocalStockGroupUnits>
        </div>
        <LocalPageNav v-if="placements" :meta="placements.meta" label="Stock items" :show-total="false" @page="loadPage" />
      </section>
      <section v-else-if="tab === 'history'" aria-label="Catalogue notes and history" class="item-detail-section">
        <h2>Catalogue notes</h2>
        <p v-if="information.notes" class="item-catalogue-text">{{ information.notes }}</p>
        <p v-else class="subtle">No catalogue notes recorded.</p>
        <LocalItemActivity :key="item.id" :item-id="item.id" :inventory="inventory" @expired="emit('expired')" />
      </section>
      <section v-else-if="tab === 'details'" aria-label="Item definition details" class="item-detail-section">
        <h2>Catalogue definition</h2>
        <p class="subtle">Item metadata applies to all recorded placements. Expiry, batch and linked items are not available in this version.</p>
        <button type="button" class="small-action" @click="emit('edit', item)">Edit catalogue definition</button>
      </section>
    </template>
  </section>
</template>

<style scoped>
.type-page-barcode { overflow-wrap: anywhere; }
.stock-group-filter-note { margin: 6px 0 0; }
.item-detail-section:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 2px; }
.item-catalogue-text { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
