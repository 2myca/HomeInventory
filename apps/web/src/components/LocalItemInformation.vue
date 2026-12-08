<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, shallowRef, computed, watch } from 'vue'
import LocalIcon from './LocalIcon.vue'
import LocalMediaGallery from './LocalMediaGallery.vue'
import LocalItemActivity from './LocalItemActivity.vue'
import LocalItemTextForm from './LocalItemTextForm.vue'
import LocalIndividualAsset from './LocalIndividualAsset.vue'
import LocalAssetPurchase from './LocalAssetPurchase.vue'
import LocalPageNav from './LocalPageNav.vue'
import LocalMovementForm from './LocalMovementForm.vue'
import { locationPath } from '../locationPath'
import type { ItemAction, ItemSection, StockAction } from '../localRoutes'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

type Item = LocalInventory['CatalogueItem']
type Match = LocalInventory['SearchMatch']
type Location = LocalInventory['Location']
const props = defineProps<{ itemId: string; inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']>; locations: Location[]; locationWarning: boolean; refreshKey?: number; initialAction?: ItemAction; groupId?: string; initialStockId?: string; initialStockAction?: StockAction; initialSection?: ItemSection }>()
const emit = defineEmits<{ back: []; edit: [Item]; box: [string]; viewed: [Item]; expired: []; changed: []; editing: [boolean]; textOpen: [boolean]; stockSelection: [string]; sectionSelection: [ItemSection]; stockAction: [string, StockAction]; stockActionClosed: [] }>()
const information = shallowRef<LocalInventory['ItemInformation'] | null>(null)
const placements = shallowRef<LocalInventory['SearchMatchPage'] | null>(null)
const loading = ref(false)
const pageLoading = ref(false)
const error = ref('')
const pageError = ref('')
const selectedStockId = ref(props.initialStockId ?? '')
const selectedStock = shallowRef<Match | null>(null)
const stockLoading = ref(false)
const stockError = ref('')
const stockActionError = ref('')
let stockGeneration = 0
const tab = ref<ItemSection>(props.initialSection ?? 'stock')
const moving = shallowRef<Match | null>(null)
const textOriginal = shallowRef<LocalInventory['ItemInformation'] | null>(null)
const assetPlacement = shallowRef<Match | null>(null)
const purchasePlacement = shallowRef<Match | null>(null)
const item = computed(() => information.value?.item)
const hasLocations = computed(() => (placements.value?.data ?? []).some(row => !!row.effectiveLocationId || !!row.container))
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
async function loadPage(page = 1) {
  const request = ++generation
  pageLoading.value = true
  placements.value = null
  pageError.value = ''
  try {
    const response = await props.inventory.itemPlacements(props.itemId, { page, pageSize: 24 })
    if (active && request === generation) placements.value = response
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
  stockError.value = ''
  stockActionError.value = ''
  stockLoading.value = !!id
  if (!id) return
  try {
    const result = await props.inventory.placementInformation(id)
    if (!active || request !== stockGeneration) return
    const row = result.data
    if (row.placement.id !== id || row.placement.itemId !== props.itemId ||
        row.item.id !== props.itemId || row.placement.groupId !== row.item.groupId ||
        (props.groupId && row.item.groupId !== props.groupId) ||
        (row.container && (row.container.groupId !== row.item.groupId ||
          row.container.id !== row.placement.containerId)) ||
        (!row.container && row.placement.containerId)) throw new Error('Unexpected stock record')
    selectedStock.value = row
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
  if (section === tab.value) return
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
  try {
    const result = await props.inventory.itemInformation(props.itemId)
    if (!active) return
    if (result.data.item.id !== props.itemId || (props.groupId && result.data.item.groupId !== props.groupId)) {
      throw new Error('Unexpected item')
    }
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
      if (operation === 'move' && row.placement.quantity > 0) move(row)
      else if (operation === 'asset' && row.placement.quantity === 1) openAsset(row)
      else if (operation === 'purchase' && row.placement.quantity === 1) openPurchase(row)
      else {
        stockActionError.value = operation === 'move' ? 'Moving requires a positive recorded quantity.'
          : 'This action requires one recorded unit.'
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
function placeName(row: Match) {
  const path = row.effectiveLocationId ? locationPath(row.effectiveLocationId, props.locations) : 'No recorded location'
  return row.container ? 'Box ' + row.container.number + (row.container.label ? ' · ' + row.container.label : '') + ' · ' + path : path
}
function move(row: Match) {
  if (row.placement.quantity <= 0) return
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
    information.value = { ...information.value, item: { ...information.value.item, version: after } }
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
  if (row.placement.quantity !== 1) return
  assetPlacement.value = row
  emit('stockAction', row.placement.id, 'asset')
  emit('editing', true)
}
function closeAsset() {
  assetPlacement.value = null
  emit('stockActionClosed')
  emit('editing', false)
}
async function reloadAsset() {
  assetPlacement.value = null
  emit('stockActionClosed')
  await load()
  if (active) {
    emit('changed')
    emit('editing', false)
  }
}
function openPurchase(row: Match) {
  if (row.placement.quantity !== 1) return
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
watch(() => props.refreshKey, () => void load())
onMounted(() => void load(true))
onBeforeUnmount(() => { active = false; ++generation; ++stockGeneration })
</script>
<template>
  <section class="item-information" aria-label="Item information">
    <LocalItemTextForm v-if="textOriginal" :original="textOriginal" :inventory="inventory"
      @saved="reloadText" @review="reloadText" @cancel="cancelText" @expired="emit('expired')" />
    <LocalAssetPurchase v-else-if="purchasePlacement" :placement-id="purchasePlacement.placement.id"
      :item-name="purchasePlacement.item.name" :inventory="inventory" @saved="reloadPurchase"
      @review="reloadPurchase" @cancel="closePurchase" @expired="emit('expired')" />
    <LocalIndividualAsset v-else-if="assetPlacement" :placement-id="assetPlacement.placement.id"
      :item-name="assetPlacement.item.name" :inventory="inventory" @saved="reloadAsset"
      @review="reloadAsset" @cancel="closeAsset" @expired="emit('expired')" />
    <LocalMovementForm v-else-if="moving" :action="{ kind: 'transfer', placement: moving.placement, itemName: moving.item.name }"
      :inventory="inventory" :locations="locations" :catalogue="[moving.item]" :lookup-warning="locationWarning"
      @saved="moved" @review="moved" @cancel="cancelMove" @expired="emit('expired')" />
    <div class="local-form-actions">
      <button type="button" class="text-button" @click="emit('back')">← Items</button>
      <button v-if="item" type="button" class="small-action" @click="emit('edit', item)">Edit item details</button>
      <button v-if="item" type="button" class="small-action" :disabled="loading" @click="beginText">Edit description &amp; notes</button>
    </div>
    <p v-if="loading" role="status">Loading item information…</p>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load(true)">Retry</button></p>
    <template v-if="item && information">
      <div class="item-overview">
        <LocalMediaGallery :key="item.id" kind="item" :resource-id="item.id" :resource-title="item.name" :inventory="inventory" @expired="emit('expired')" @changed="photoChanged" />
        <div class="item-overview-details">
          <h1>{{ item.name }} <span class="item-title-quantity">— {{ information.recordedQuantity.toLocaleString() }} recorded</span></h1>
          <div v-if="hasLocations" class="item-capabilities"><span><LocalIcon name="location" /> Locatable</span></div>
          <p class="subtle">{{ item.category || 'Uncategorized item' }}</p>
          <p v-if="information.description" class="item-catalogue-text">{{ information.description }}</p>
          <p v-else class="subtle">No description recorded.</p>
          <div class="item-field-grid">
            <div><span>Recorded quantity</span><strong>{{ information.recordedQuantity.toLocaleString() }}</strong></div>
            <div><span>Stock records</span><strong>{{ information.placementCount.toLocaleString() }}</strong></div>
            <div><span>Category</span><strong>{{ item.category || 'Not recorded' }}</strong></div>
            <div><span>UPC / barcode</span><strong>{{ item.upc || 'Not recorded' }}</strong></div>
          </div>
          <p class="subtle">Recorded quantities are not a physical stock confirmation. Move stock from its individual placement below.</p>
        </div>
      </div>
      <div class="item-tab-bar" aria-label="Item information sections">
        <button type="button" :aria-pressed="tab === 'stock'" @click="selectSection('stock')">Stock & locations</button>
        <button type="button" :aria-pressed="tab === 'history'" @click="selectSection('history')">Notes &amp; history</button>
        <button type="button" :aria-pressed="tab === 'details'" @click="selectSection('details')">Details</button>
      </div>
      <section v-if="tab === 'stock' && selectedStockId" aria-label="Selected stock record">
        <div class="local-form-actions">
          <button type="button" class="text-button" aria-label="Back to all stock" @click="selectStock('')">← All stock locations</button>
        </div>
        <h2>Selected stock record</h2>
        <p v-if="stockActionError" role="alert">{{ stockActionError }}</p>
        <p v-if="stockLoading" role="status">Loading stock record…</p>
        <p v-if="stockError" role="alert">{{ stockError }} <button type="button" class="small-action" @click="loadSelectedStock">Retry</button></p>
        <template v-if="selectedStock">
          <div class="item-field-grid">
            <div><span>Recorded quantity for this placement</span><strong>{{ selectedStock.placement.quantity }}</strong></div>
            <div><span>Location</span><strong>{{ placeName(selectedStock) }}</strong></div>
          </div>
          <p v-if="selectedStock.placement.locationNote" class="subtle">{{ selectedStock.placement.locationNote }}</p>
          <p v-if="selectedStock.placement.notes" class="item-catalogue-text">{{ selectedStock.placement.notes }}</p>
          <div class="local-form-actions">
            <button v-if="selectedStock.container" type="button" class="small-action" @click="emit('box', selectedStock.container.id)">Open box</button>
            <button v-if="selectedStock.placement.quantity === 1" type="button" class="small-action" @click="openAsset(selectedStock)">Individual asset</button>
            <button v-if="selectedStock.placement.quantity === 1" type="button" class="small-action" @click="openPurchase(selectedStock)">Purchase &amp; warranty</button>
            <button v-if="selectedStock.placement.quantity > 0" type="button" class="small-action" @click="move(selectedStock)">Move items</button>
          </div>
        </template>
      </section>
      <section v-else-if="tab === 'stock'" aria-label="Item stock locations">
        <h2>Where it is stored</h2>
        <p v-if="pageLoading" role="status">Loading stock locations…</p>
        <p v-if="pageError" role="alert">{{ pageError }} <button type="button" class="small-action" @click="loadPage()">Retry</button></p>
        <p v-if="placements && !placements.data.length" class="subtle">No recorded placements on this page.</p>
        <div v-for="row in placements?.data ?? []" :key="row.placement.id" class="item-stock-row">
          <LocalIcon :name="row.container ? 'box' : 'location'" />
          <div class="item-stock-context"><strong>{{ placeName(row) }}</strong><small v-if="row.placement.notes">{{ row.placement.notes }}</small></div>
          <strong>× {{ row.placement.quantity }}</strong>
          <button type="button" class="small-action" aria-label="View stock record" @click="selectStock(row.placement.id)">View stock record</button>
          <button v-if="row.container" type="button" class="small-action" @click="emit('box', row.container.id)">Open box</button>
          <button v-if="row.placement.quantity === 1" type="button" class="small-action" @click="openAsset(row)">Individual asset</button>
          <button v-if="row.placement.quantity === 1" type="button" class="small-action" @click="openPurchase(row)">Purchase &amp; warranty</button>
          <button v-if="row.placement.quantity > 0" type="button" class="small-action" @click="move(row)">Move items</button>
        </div>
        <LocalPageNav v-if="placements" :meta="placements.meta" label="Stock records" @page="loadPage" />
      </section>
      <section v-else-if="tab === 'history'" aria-label="Catalogue notes and history">
        <h2>Catalogue notes</h2>
        <p v-if="information.notes" class="item-catalogue-text">{{ information.notes }}</p>
        <p v-else class="subtle">No catalogue notes recorded.</p>
        <LocalItemActivity :key="item.id" :item-id="item.id" :inventory="inventory" @expired="emit('expired')" />
      </section>
      <section v-else aria-label="Item definition details">
        <h2>Catalogue definition</h2>
        <p class="subtle">Item metadata applies to all recorded placements. Expiry, batch and linked items are not available in this version.</p>
        <button type="button" class="small-action" @click="emit('edit', item)">Edit catalogue definition</button>
      </section>
    </template>
  </section>
</template>

<style scoped>
.item-catalogue-text { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
