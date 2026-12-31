<script setup lang="ts">
import type { LocalInventory } from '../../localApi'
import type { LocalInventory as V2 } from '../../generated/candidate-local-api'
import { positivePackingAmount, stockQuantitySuffix, type InventoryClient, type PackingItem } from '../../packingQuantity'
import type { BoxAction, ReferenceAction } from '../../localRoutes'
import LocalIcon from '../LocalIcon.vue'
import LocalPageNav from '../LocalPageNav.vue'
import { watch, shallowRef, onBeforeUnmount } from 'vue'
import { LocalApiError } from '../../localApi'
import { usePackingStore } from '../../stores/packing'
import type { PackingState, PackingSession } from '../../packingSession'
import BoxPackingBadges from '../BoxPackingBadges.vue'
import ActionMenu from '../ui/ActionMenu.vue'
import LocalLabelPreview from '../LocalLabelPreview.vue'
import LocalMediaGallery from '../LocalMediaGallery.vue'
import LocalBoxActivity from '../LocalBoxActivity.vue'
import LocalConfirmationStatus from '../LocalConfirmationStatus.vue'
import LocalMovementForm from '../LocalMovementForm.vue'
import LocalContainerForm from '../LocalContainerForm.vue'
import LocalReferenceManager from '../LocalReferenceManager.vue'

type Container = LocalInventory['Container']
type Placement = LocalInventory['Placement'] | V2['Placement']
type Movement = { kind: 'pack'; box: Container } | { kind: 'relocate'; box: Container } | { kind: 'confirm'; box: Container } | { kind: 'transfer'; placement: Placement; itemName: string }

const props = defineProps<{
  inventory: InventoryClient
  locations: LocalInventory['Location'][]
  catalogue: PackingItem[]
  locationWarning: boolean
  selected?: Container | null
  placements?: LocalInventory['PlacementPage'] | V2['PlacementPage'] | null
  packingEntry?: boolean
  boxAction?: BoxAction | null
  packingError?: string
  packing?: PackingSession | null
  packingBusy?: boolean
  activityOpen?: boolean
  movement?: Movement | null
  form?: { container: Container | null } | null
  boxItemEditor?: PackingItem | null
  packingLink: (id: string) => string
  locationName: (id: string | null | undefined) => string
  physicalDescription: (box: Container) => string
  qrDescription: (box: Container) => string
  contentsDescription: (box: Container) => string
  itemName: (id: string) => string
}>()
const emit = defineEmits<{
  back: []
  startForm: [Container | null]
  closeBoxAction: []
  loadPacking: []
  resumePacking: []
  beginPacking: [Container]
  startMovement: [Movement]
  labelOpenChanged: [boolean]
  boxPhotoChanged: [number, number]
  selectBoxSection: [boolean]
  openBox: [string]
  find: []
  viewItem: [string, string]
  editItem: [string]
  contentsPage: [number]
  refreshMovement: []
  cancelMovement: []
  saved: [Container]
  cancelForm: []
  review: [string | null]
  routeAction: ['locations' | 'catalogue', string, ReferenceAction]
  actionClosed: []
  refreshEditedBoxItem: []
  closeBoxItemEditor: []
  expired: []
}>()
const store = usePackingStore()
const state = shallowRef<PackingState | null>(null)
let generation = 0
async function readState() {
  const box = props.selected
  const request = ++generation
  if (!box) { state.value = null; return }
  try {
    const result = await props.inventory.containerPackingState(box.id)
    if (request === generation && result.data.containerId === box.id) state.value = result.data
  } catch (cause) {
    if (request === generation && cause instanceof LocalApiError && cause.status === 401) emit('expired')
  }
}
watch(() => [props.selected?.id, props.selected?.version], () => { state.value = null; void readState() }, { immediate: true })
onBeforeUnmount(() => { ++generation })
async function reopen() {
  const box = props.selected
  if (!box) return
  if (await store.change(props.inventory, { kind: 'reopen', containerId: box.id }, () => emit('expired'))) await readState()
}
</script>

<template>
  <section v-if="selected && placements" class="detail box-information" aria-label="Selected box details">
    <div class="item-detail-toolbar">
      <button type="button" class="text-button back" @click="emit('back')">← Back to results</button>
      <div class="item-detail-tools">
        <button type="button" class="small-action" @click="emit('startForm', selected)">Edit details</button>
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
      <button type="button" class="small-action" @click="emit('closeBoxAction')">Return to box details</button>
    </section>
    <p v-if="packingError" role="alert">{{ packingError }} <button type="button" class="small-action" @click="emit('loadPacking')">Refresh packing status</button></p>
    <div v-if="packing?.boxes.some(row => row.box.id === selected?.id)" class="local-packing-status"><strong>Packing in progress</strong><button type="button" class="small-action" :disabled="packingBusy" @click="emit('resumePacking')">Resume packing</button></div>
    <div class="box-overview" :class="{ 'box-overview-activity': activityOpen }">
      <div class="box-overview-details">
        <div class="detail-heading">
          <div class="box-number-large" aria-label="Box number">{{ selected.number }}</div>
          <div>
            <div class="item-detail-kicker">Box {{ selected.number }}</div>
            <h2>{{ selected.label || 'Untitled box' }}</h2>
            <BoxPackingBadges :state="state" />
            <ActionMenu v-if="state?.state === 'closed'" label="More box actions" :items="[{ label: 'Reopen', disabled: packingBusy || !!store.pending || store.reviewRequired || !packing, onSelect: reopen }]" />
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
          <button type="button" class="local-scan-action item-action-card box-pack-action" :disabled="packingBusy || !packing" @click="selected && emit('beginPacking', selected)"><LocalIcon name="items" /><span>Add items to box</span></button>
          <button type="button" class="small-action item-action-card" @click="selected && emit('startMovement', { kind: 'relocate', box: selected })"><LocalIcon name="move" /><span>Move box</span></button>
          <LocalLabelPreview v-if="!activityOpen" :key="selected.id" kind="container" :record="selected"
            :route-controlled="true" :route-open="boxAction === 'print-label'" @open-change="emit('labelOpenChanged', $event)"
            :heading="'BOX ' + selected.number" :description="[selected.label, selected.description].filter(Boolean).join(' · ')" />
        </div>
      </div>
      <div v-if="!activityOpen" class="box-detail-media item-detail-media">
        <LocalMediaGallery :key="selected.id" kind="box" :resource-id="selected.id" :resource-title="selected.label || 'Box ' + selected.number"
          :inventory="inventory" @changed="(before, after) => emit('boxPhotoChanged', before, after)" @expired="emit('expired')" />
      </div>
    </div>
    <div class="local-detail-tabs item-tab-bar" aria-label="Box detail sections">
      <button type="button" :aria-pressed="!activityOpen" @click="emit('selectBoxSection', false)">Details &amp; contents</button>
      <button type="button" :aria-pressed="activityOpen" @click="emit('selectBoxSection', true)">Activity</button>
    </div>
    <LocalBoxActivity v-if="activityOpen" :key="selected.id + ':' + selected.version" :box-id="selected.id" :inventory="inventory" @expired="emit('expired')" />
    <template v-else>
    <LocalConfirmationStatus :key="selected.id + ':' + selected.version" :box="selected" :locations="locations" :inventory="inventory"
      @confirm="selected && emit('startMovement', { kind: 'confirm', box: selected })"
      @refresh="selected && emit('openBox', selected.id)" @expired="emit('expired')" />
    <div class="local-contents-heading"><h3>Contents</h3><button type="button" class="text-button" @click="emit('find')">Find existing items to move</button></div>
    <p class="subtle">Add items not yet recorded, move items between locations, or edit shared item details.</p>
    <p v-if="!placements.data.length" class="empty-note">No recorded contents on this page. This does not establish that the box is empty.</p>
    <ul v-else class="content-list box-content-list">
      <li v-for="placement in placements.data" :key="placement.id">
        <div class="box-content-main">
          <span class="item-mark"><LocalIcon name="items" /></span>
          <div class="item-info"><button type="button" class="text-button physical-item-link" @click="emit('viewItem', placement.itemId, placement.id)">{{ itemName(placement.itemId) }}</button><span v-if="placement.notes">{{ placement.notes }}</span></div>
          <span class="quantity">{{ stockQuantitySuffix(placement.quantity) }}</span>
        </div>
        <div class="item-stock-row-actions">
          <button v-if="positivePackingAmount(placement.quantity)" type="button" class="small-action" @click="emit('startMovement', { kind: 'transfer', placement, itemName: itemName(placement.itemId) })">Move items</button>
          <button v-if="catalogue.some(item => item.id === placement.itemId)" type="button" class="small-action" @click="emit('editItem', placement.itemId)">Edit shared product details</button>
          <button type="button" class="small-action" @click="emit('viewItem', placement.itemId, placement.id)">View item</button>
        </div>
      </li>
    </ul>
    <LocalPageNav :meta="placements.meta" label="Contents" @page="emit('contentsPage', $event)" />
    </template>
  </section>
  <LocalMovementForm v-if="movement && movement.kind !== 'pack'" :action="movement" :inventory="inventory"
    :locations="locations" :catalogue="catalogue" :lookup-warning="locationWarning"
    @saved="emit('refreshMovement')" @review="emit('refreshMovement')" @cancel="emit('cancelMovement')"
    @expired="emit('expired')" />
  <LocalContainerForm v-if="form" :container="form.container" :inventory="inventory"
    :locations="locations" :location-warning="locationWarning"
    @saved="emit('saved', $event)" @cancel="emit('cancelForm')" @review="emit('review', $event)"
    @expired="emit('expired')" />
  <LocalReferenceManager v-if="boxItemEditor" kind="catalogue" editor-only :initial-item="boxItemEditor"
    :inventory="inventory" :locations="locations" :location-warning="locationWarning"
    @route-action="(kind, id, operation) => emit('routeAction', kind, id, operation)" @action-closed="emit('actionClosed')" @changed="emit('refreshEditedBoxItem')" @close="emit('closeBoxItemEditor')" @expired="emit('expired')" />
</template>
