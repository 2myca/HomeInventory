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
import { itemStockFilters, itemStockFilterKeys, type ItemStockFilters, type ItemAction, type ItemSection, type StockAction } from '../localRoutes'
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
const currentStockTotal = ref<number | null>(null)
const countError = ref(false)
let countGeneration = 0
let countPending = false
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
  ++countGeneration
  countPending = false
  currentStockTotal.value = null
  countError.value = false
}
async function loadTotal() {
  if (!filtered.value || currentStockTotal.value !== null || countPending) return
  const request = ++countGeneration
  countPending = true
  countError.value = false
  try {
    const result = await props.inventory.stockView({ itemId: props.itemId, page: 1, pageSize: 1 })
    if (!active || request !== countGeneration) return
    for (const row of result.data) { validateMatch(row.match); validateDetails(row.match, row.details) }
    currentStockTotal.value = result.meta.totalCount
  } catch (cause) {
    if (active && request === countGeneration && !expired(cause)) countError.value = true
  } finally {
    if (request === countGeneration) countPending = false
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
  try {
    if (isFiltered) {
      void loadTotal()
      if (scope.containerId) void loadBoxes()
      const response = await props.inventory.stockView({ itemId: props.itemId, ...scope, page, pageSize: 24 })
      if (!active || request !== generation) return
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
      placements.value = { data: response.data.map(row => row.match), meta: response.meta }
    } else {
      const response = await props.inventory.itemPlacements(props.itemId, { page, pageSize: 24 })
      if (!active || request !== generation) return
      for (const row of response.data) validateMatch(row)
      placements.value = response
      if (item.value) artwork?.rememberItemPlace(item.value, response)
    }
  } catch (cause) {
    if (active && !expired(cause) && request === generation) pageError.value = 'Stock locations could not be loaded.'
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
    ;(row?.querySelector<HTMLElement>('.stock-edit-action') ?? stockSection.value).focus()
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
onBeforeUnmount(() => { active = false; ++generation; ++stockGeneration; ++countGeneration; ++boxesGeneration; if (detailToast !== undefined) toasts.dismiss(detailToast) })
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
        <button type="button" :aria-pressed="tab === 'stock'" @click="selectSection('stock')">Stock & locations</button>
        <button type="button" :aria-pressed="tab === 'history'" @click="selectSection('history')">Notes &amp; history</button>
        <button type="button" :aria-pressed="tab === 'details'" @click="selectSection('details')">Details</button>
      </div>
      <section v-if="tab === 'stock' && !selectedStockId" ref="stockSection" tabindex="-1" aria-label="Item stock locations" class="item-detail-section">
        <ItemStockFilterPanel :filters="filters" :boxes="boxes" :boxes-loading="boxesLoading" :boxes-error="boxesError"
          @open="loadBoxes" @change="changeFilters">
          <template #count>
            <span class="subtle" aria-live="polite" aria-atomic="true">{{ placements ? filtered
              ? currentStockTotal !== null ? placements.meta.totalCount + ' of ' + currentStockTotal : placements.meta.totalCount + ' matches'
              : placements.meta.totalCount + (placements.meta.totalCount === 1 ? ' record' : ' records') : '' }}</span>
          </template>
        </ItemStockFilterPanel>
        <p v-if="filtered && countError" role="status" class="subtle">Total unavailable <button type="button" class="small-action" @click="loadTotal">Retry</button></p>
        <p v-if="pageLoading" role="status">Loading stock locations…</p>
        <p v-if="pageError" role="alert">{{ pageError }} <button type="button" class="small-action" @click="loadPage()">Retry</button></p>
        <div v-if="filtered && placements && !placements.meta.totalCount" class="empty-note">
          <p>No stock matches</p><button type="button" class="small-action" @click="changeFilters({})">Clear filters</button>
        </div>
        <p v-else-if="placements && !placements.data.length" class="subtle">No recorded placements on this page.</p>
        <div v-for="row in stockRows" :key="row.placement.id" class="item-stock-row" :data-stock-placement="row.placement.id">
          <div class="item-stock-row-main">
            <div class="item-stock-icon"><LocalIcon :name="row.container ? 'box' : 'location'" /></div>
            <div class="item-stock-context">
              <strong v-if="groupFor(row)" class="stock-group-label">{{ groupLabel(row) }} <span class="item-stock-row-quantity">{{ stockQuantitySuffix(groupQuantity(row), true) }}</span></strong>
              <strong v-else>{{ placeName(row) }}</strong>
              <small v-if="groupFor(row)">{{ placeName(row) }}</small>
              <small v-if="wholeSegment(row) && row.placement.notes">{{ row.placement.notes }}</small>
            </div>
            <strong v-if="!groupFor(row)" class="item-stock-row-quantity">{{ stockQuantitySuffix(row.placement.quantity) }}</strong>
            <span v-for="pill in usePills(row)" :key="pill.key" class="item-use-pill" :class="'item-use-' + pill.key">{{ pill.label }}</span>
            <button v-if="wholeSegment(row)" type="button" class="small-action" aria-label="View stock record" @click="selectStock(row.placement.id)">View</button>
            <button v-if="groupFor(row)" type="button" class="small-action stock-edit-action" :disabled="undoBusy"
              :aria-label="'Edit details, ' + groupLabel(row)" @click="editDetails(row)">Edit details</button>
          </div>
          <p v-if="filtered && groupFor(row) && !wholeSegment(row)" class="subtle stock-group-filter-note">Whole group · not just filter matches</p>
          <div class="item-stock-row-actions">
            <button v-if="row.container" type="button" class="small-action" @click="emit('box', row.container.id)">Open box</button>
            <template v-if="wholeSegment(row)">
              <button v-if="assetAllowed(row)" type="button" class="small-action" @click="openAsset(row)">{{ countedMultiple(row.placement.quantity) ? 'Identify one item' : 'Serial & model' }}</button>
              <button v-if="assetAllowed(row) && countedOne(row.placement.quantity)" type="button" class="small-action" @click="openPurchase(row)">Purchase &amp; warranty</button>
              <button v-if="positivePackingAmount(row.placement.quantity)" type="button" class="small-action" @click="openLot(row)">Batch &amp; intended use</button>
              <button v-if="positivePackingAmount(row.placement.quantity)" type="button" class="small-action" @click="move(row)">Move items</button>
            </template>
          </div>
          <LocalStockGroupUnits v-if="expandable(row)" :row="row" :inventory="inventory" :disabled="undoBusy"
            @edit="(member, unit) => editDetails(row, member, unit)" @view="selectStock" @expired="emit('expired')" @review="completeDetails(null, 'Changed elsewhere. Reloaded.')" />
        </div>
        <LocalPageNav v-if="placements" :meta="placements.meta" label="Stock records" @page="loadPage" />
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
.item-use-pill { display: inline-flex; border-radius: 999px; padding: 4px 10px; font-size: .85rem; font-weight: 600; color: var(--color-ink); white-space: nowrap; }
.item-use-sale { background: var(--color-pack); }
.item-use-household { background: var(--color-scan); }
.item-use-unassigned { background: var(--color-border); }
.stock-edit-action { min-height: 44px; }
.stock-group-label { overflow-wrap: anywhere; }
.stock-group-filter-note { margin: 6px 0 0; }
.item-detail-section:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 2px; }
.item-catalogue-text { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
