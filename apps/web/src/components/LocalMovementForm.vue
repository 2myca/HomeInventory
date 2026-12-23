<script setup lang="ts">
import LocalModal from './LocalModal.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalRecordPicker from './LocalRecordPicker.vue'
import LocalCodePicker from './LocalCodePicker.vue'
import LocalContainerForm from './LocalContainerForm.vue'
import LocalLocationPicker from './LocalLocationPicker.vue'
import LocalLocationCreate from './LocalLocationCreate.vue'
import LocalCataloguePicker from './LocalCataloguePicker.vue'
import LocalPackingItemCreate from './LocalPackingItemCreate.vue'
import { isStoredBarcode } from '../productBarcode'
import { labelCode } from '../labelCode'
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, catalogueBasis, assertPackingItem, quantityText, positivePackingAmount, sameQuantity, type InventoryClient, type PackingItem } from '../packingQuantity'
import { entryUnits, parseQuantityEntry, convertQuantityEntry, subtractQuantities, type CanonicalQuantity, type EntryUnit, type QuantityBasis } from '../quantity'
import LocalQuantityInput from './LocalQuantityInput.vue'
import { locationPath } from '../locationPath'
import LocalPageNav from './LocalPageNav.vue'
import { useToastStore } from '../stores/toasts'

type Container = LocalInventory['Container']
type Placement = LocalInventory['Placement'] | V2['Placement']
type Action = { kind: 'pack'; box: Container } | { kind: 'relocate'; box: Container } | { kind: 'confirm'; box: Container } | { kind: 'transfer'; placement: Placement; itemName: string }
const props = defineProps<{
  action: Action
  inventory: InventoryClient
  locations: LocalInventory['Location'][]
  catalogue: PackingItem[]
  lookupWarning: boolean
  initialLocationId?: string
  inline?: boolean
}>()
const emit = defineEmits<{ saved: []; review: []; cancel: []; expired: [] }>()
const action = props.action
const toasts = useToastStore()
let wasClosedBoxNumber: number | undefined
const itemId = ref('')
const selectedItem = shallowRef<PackingItem | null>(null)
const itemPicker = ref<InstanceType<typeof LocalCataloguePicker> | null>(null)
const itemCreation = shallowRef<{ name: string; upc: string } | null>(null)
const quantity = ref('1')
const notes = ref('')
const targetKind = ref<'location' | 'container'>('location')
const locationId = ref(props.initialLocationId ?? '')
const locationPicker = ref<InstanceType<typeof LocalLocationPicker> | null>(null)
const scanKind = ref<'container' | 'location' | 'product'>('container')
const excludeLocation = action.kind === 'relocate' ? action.box.locationId : action.kind === 'transfer' && !action.placement.containerId ? action.placement.locationId : null
const containerId = ref('')
const selectedBox = shallowRef<Container | null>(null)
const boxQuery = ref('')
const boxPage = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const boxLoading = ref(false)
const boxError = ref('')
const boxPicker = ref<InstanceType<typeof LocalRecordPicker> | null>(null)
const scanning = ref(false)
const scanBusy = ref(false)
const scanError = ref('')
const creatingBox = ref(false)
const creationName = ref<string | null>(null)
const childOpen = computed(() => scanning.value || creatingBox.value || creationName.value !== null || itemCreation.value !== null)
let boxTimer: ReturnType<typeof setTimeout> | undefined
let scanGeneration = 0
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const pending = shallowRef<{ send: () => Promise<unknown>; started: number } | null>(null)
const locked = computed(() => busy.value || !!pending.value || blocked.value)
const title = computed(() => action.kind === 'pack' ? 'Add items to box' : action.kind === 'relocate' ? 'Move box' : action.kind === 'confirm' ? 'Confirm location' : 'Move items')
const candidate = computed(() => isCandidate(props.inventory))
const maxQuantity = action.kind === 'transfer' ? (typeof action.placement.quantity === 'number' ? action.placement.quantity : 0) : 2147483647
const exactMax = computed<CanonicalQuantity | undefined>(() => action.kind === 'transfer' && typeof action.placement.quantity !== 'number' ? action.placement.quantity : undefined)
const basis = computed<QuantityBasis>(() => {
  if (!candidate.value) return 'count'
  if (action.kind === 'transfer') return exactMax.value?.unit ?? 'count'
  return selectedItem.value ? catalogueBasis(selectedItem.value) : 'count'
})
const entryUnit = ref<EntryUnit>(basis.value)
const unitOptions = computed(() => entryUnits[basis.value].map(value => ({ value, label: value })))
const exactRemaining = computed(() => {
  if (!exactMax.value || !candidate.value) return null
  try { return subtractQuantities(exactMax.value, parseQuantityEntry(quantity.value, basis.value, entryUnit.value, { max: exactMax.value })) }
  catch { return null }
})
if (exactMax.value && positivePackingAmount(exactMax.value) && exactMax.value.amount.startsWith('0.')) quantity.value = exactMax.value.amount
function selectItem(row: PackingItem | null) {
  selectedItem.value = row
  itemId.value = row?.id ?? ''
  if (candidate.value) { entryUnit.value = basis.value; quantity.value = '1' }
}
function changeUnit(unit: EntryUnit) {
  if (locked.value || childOpen.value || unit === entryUnit.value) return
  try {
    quantity.value = convertQuantityEntry(quantity.value, basis.value, entryUnit.value, unit, { max: exactMax.value })
    entryUnit.value = unit
    error.value = ''
  } catch { error.value = 'This quantity cannot be represented exactly in that unit.' }
}
const destinationBoxes = computed(() => action.kind === 'transfer'
  ? (boxPage.value?.data ?? []).filter(box => box.id !== action.placement.containerId) : [])
let active = true
let generation = 0
function clearBoxTimer() {
  if (boxTimer !== undefined) clearTimeout(boxTimer)
  boxTimer = undefined
}
function eligibleBox(box: Container) {
  return action.kind === 'transfer' && box.groupId === action.placement.groupId && box.id !== action.placement.containerId
}
function boxLabel(box: Container) {
  return 'Box ' + box.number + ' · ' + (box.label || 'Untitled box')
}
function unauthorized(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    emit('expired')
    return true
  }
  return false
}
async function loadBoxes(page = 1) {
  if (locked.value || childOpen.value) return
  clearBoxTimer()
  const request = ++generation
  boxLoading.value = true
  boxError.value = ''
  boxPage.value = null
  try {
    const result = await props.inventory.containers({ page, pageSize: 24, ...(boxQuery.value.trim() ? { q: boxQuery.value.trim() } : {}) })
    if (active && request === generation) {
      if (action.kind !== 'transfer' || result.data.some(row => row.groupId !== action.placement.groupId)) throw new Error('Unexpected household')
      boxPage.value = result
    }
  } catch (cause) {
    if (!active || unauthorized(cause)) return
    if (request === generation) boxError.value = 'Unable to load destination boxes. Try again.'
  } finally {
    if (active && request === generation) boxLoading.value = false
  }
}
function selectBox(box: Container) {
  if (!eligibleBox(box)) return
  clearBoxTimer()
  ++generation
  boxLoading.value = false
  boxError.value = ''
  containerId.value = box.id
  selectedBox.value = box
  boxQuery.value = boxLabel(box)
  boxPicker.value?.close()
}
function chooseBox(id: string) {
  const box = destinationBoxes.value.find(row => row.id === id)
  if (box && !locked.value && !childOpen.value && !boxLoading.value) selectBox(box)
}
function boxQueryChanged(value: string) {
  if (locked.value || childOpen.value) return
  boxQuery.value = value
  containerId.value = ''
  selectedBox.value = null
  boxPage.value = null
  boxError.value = ''
  ++generation
  clearBoxTimer()
  boxLoading.value = true
  boxTimer = setTimeout(() => { void loadBoxes() }, 250)
}
function destinationChanged(value: 'location' | 'container') {
  if (locked.value || childOpen.value || targetKind.value === value) return
  targetKind.value = value
  locationId.value = ''
  containerId.value = ''
  selectedBox.value = null
  boxQuery.value = ''
  clearBoxTimer()
  ++generation
  boxLoading.value = false
  boxPage.value = null
  boxError.value = ''
  if (value === 'container') void loadBoxes()
}
function openScanner(kind: 'container' | 'location' | 'product' = 'container') {
  if (locked.value || childOpen.value) return
  clearBoxTimer()
  ++generation
  boxLoading.value = false
  scanKind.value = kind
  scanError.value = ''
  scanning.value = true
}
function closeScanner() {
  if (scanBusy.value) return
  ++scanGeneration
  scanning.value = false
  if (scanKind.value === 'container' && !selectedBox.value && !boxPage.value) void loadBoxes()
}
async function scanned(code: string) {
  if (!scanning.value || scanBusy.value) return
  if (scanKind.value === 'product') {
    if (!isStoredBarcode(code)) {
      scanError.value = 'Scan a product barcode. To move stock from a box QR, use Move items from the current location.'
      return
    }
    scanning.value = false
    await itemPicker.value?.scanBarcode(code)
    return
  }
  const request = ++scanGeneration
  scanBusy.value = true
  scanError.value = ''
  try {
    const result = await props.inventory.resolveLabel(code)
    if (!active || request !== scanGeneration) return
    if (scanKind.value === 'location') {
      if (result.data.kind !== 'location' || labelCode('location', result.data.location) !== code ||
          !locationPicker.value?.select(result.data.location)) {
        scanError.value = 'Choose a different destination location in this inventory.'
        return
      }
      scanning.value = false
      return
    }
    if (result.data.kind !== 'container' || !eligibleBox(result.data.container) ||
        labelCode('container', result.data.container) !== code) {
      scanError.value = 'Choose a different destination box in this inventory.'
      return
    }
    selectBox(result.data.container)
    scanning.value = false
  } catch (cause) {
    if (active && request === scanGeneration && !unauthorized(cause)) scanError.value = 'Unable to resolve this label. Try again.'
  } finally {
    if (active && request === scanGeneration) scanBusy.value = false
  }
}
function openBoxCreation() {
  if (locked.value || childOpen.value || boxLoading.value) return
  creatingBox.value = true
}
function createdBox(box: Container) {
  if (!active || !creatingBox.value) return
  creatingBox.value = false
  if (!eligibleBox(box)) {
    error.value = 'Creation response did not match this inventory. Review existing boxes before moving.'
    containerId.value = ''
    selectedBox.value = null
    void loadBoxes()
    return
  }
  selectBox(box)
}
function reviewBoxes() {
  creatingBox.value = false
  containerId.value = ''
  selectedBox.value = null
  void loadBoxes()
}
function openLocationCreation(name: string) {
  if (!locked.value && !childOpen.value && !props.initialLocationId) creationName.value = name
}
function createdLocation(row: LocalInventory['Location']) {
  if (!active || creationName.value === null) return
  creationName.value = null
  if (!locationPicker.value?.select(row)) {
    void locationPicker.value?.reviewCreation(row.name)
    error.value = 'Creation response did not match this destination. Review existing locations.'
  }
}
function reviewLocations(name: string) {
  creationName.value = null
  void locationPicker.value?.reviewCreation(name)
}
function openItemCreation(draft: { name: string; upc: string }) {
  if (action.kind === 'pack' && !locked.value && !childOpen.value) itemCreation.value = draft
}
function createdItem(row: PackingItem) {
  if (!active || !itemCreation.value) return
  const draft = itemCreation.value
  itemCreation.value = null
  if (row.groupId !== props.inventory.groupId || (draft.upc && row.upc !== draft.upc) || !itemPicker.value?.select(row)) {
    selectItem(null)
    error.value = 'Creation response did not match this inventory. Review existing definitions.'
    void itemPicker.value?.reviewCreation(draft.name, draft.upc)
  }
}
function reviewItems(name: string) {
  const code = itemCreation.value?.upc ?? ''
  itemCreation.value = null
  void itemPicker.value?.reviewCreation(name, code)
}
function makeAction() {
  const key = newActionKey()
  if (action.kind === 'confirm') {
    const { id, version, locationId } = action.box
    if (!locationId || !props.locations.some(location => location.id === locationId)) {
      throw new Error('A known expected location is required to confirm this box.')
    }
    const body: LocalInventory['ConfirmContainerLocation'] = { locationId }
    return () => props.inventory.confirmLocation(id, body, version, key)
  }
  if (action.kind === 'relocate') {
    if (!locationPicker.value?.validSelection()) throw new Error('Choose a different destination location.')
    const body: LocalInventory['RelocateContainer'] = { locationId: locationId.value }
    const { id, version } = action.box
    return () => props.inventory.relocate(id, body, version, key)
  }
  const inventory = props.inventory
  if (isCandidate(inventory)) {
    if (action.kind === 'pack') {
      const selected = selectedItem.value
      if (!selected || !itemPicker.value?.validSelection() || selected.groupId !== inventory.groupId || action.box.groupId !== inventory.groupId)
        throw new Error('Choose an existing catalogue item.')
      assertPackingItem(selected, true)
      const amount = parseQuantityEntry(quantity.value, catalogueBasis(selected), entryUnit.value)
      const body: V2['CreatePackedPlacement'] = { itemId: selected.id, quantity: amount, notes: notes.value.trim() || null }
      const id = action.box.id
      return async () => {
        const { data } = await inventory.pack(id, body, key)
        if (data.groupId !== inventory.groupId || data.itemId !== selected.id || data.containerId !== id || !sameQuantity(data.quantity, amount))
          throw new Error('Unexpected packed stock')
      }
    }
    const source = action.placement
    const original = exactMax.value
    const selected = props.catalogue.find(row => row.id === source.itemId)
    if (!original || !selected || selected.groupId !== inventory.groupId || source.groupId !== inventory.groupId ||
        original.unit !== catalogueBasis(selected)) throw new Error('Stock basis or identity unavailable.')
    quantityText(original)
    const amount = parseQuantityEntry(quantity.value, original.unit, entryUnit.value, { max: original })
    const remaining = subtractQuantities(original, amount)
    let body: V2['TransferPlacement']
    if (targetKind.value === 'location') {
      if (!locationPicker.value?.validSelection()) throw new Error('Choose a destination location.')
      body = { quantity: amount, locationId: locationId.value }
    } else {
      if (!selectedBox.value || selectedBox.value.id !== containerId.value || !eligibleBox(selectedBox.value))
        throw new Error('Choose a different destination box.')
      body = { quantity: amount, containerId: containerId.value }
    }
    const { id, version, itemId: sourceItem } = source
    return async () => {
      const { data } = await inventory.transfer(id, body, version, key)
      const destination = data.destination
      const full = !positivePackingAmount(remaining)
      if (destination.groupId !== inventory.groupId || destination.itemId !== sourceItem ||
          !sameQuantity(destination.quantity, amount) ||
          ('containerId' in body ? destination.containerId !== body.containerId : destination.locationId !== body.locationId || destination.containerId !== null) ||
          (full ? data.remaining !== null || destination.id !== id || destination.version !== version + 1 :
            !data.remaining || data.remaining.id !== id || data.remaining.itemId !== sourceItem ||
            data.remaining.groupId !== inventory.groupId || data.remaining.version !== version + 1 ||
            !sameQuantity(data.remaining.quantity, remaining) || destination.id === id || destination.version !== 1))
        throw new Error('Unexpected stock movement result')
    }
  }
  const amount = Number(quantity.value)
  if (!/^[0-9]+$/.test(quantity.value) || !Number.isSafeInteger(amount) || amount < 1 || amount > maxQuantity) {
    throw new Error('Enter a positive whole quantity within the available amount.')
  }
  if (action.kind === 'pack') {
    if (!itemId.value || !itemPicker.value?.validSelection()) throw new Error('Choose an existing catalogue item.')
    const body: LocalInventory['CreatePackedPlacement'] = { itemId: itemId.value, quantity: amount, notes: notes.value.trim() || null }
    const id = action.box.id
    return () => inventory.pack(id, body, key)
  }
  let body: LocalInventory['TransferPlacement']
  if (targetKind.value === 'location') {
    if (!locationPicker.value?.validSelection()) throw new Error('Choose a destination location.')
    body = { quantity: amount, locationId: locationId.value }
  } else {
    if (!selectedBox.value || selectedBox.value.id !== containerId.value || containerId.value === action.placement.containerId) {
      throw new Error('Choose a different destination box.')
    }
    body = { quantity: amount, containerId: containerId.value }
  }
  const { id, version } = action.placement
  return () => inventory.transfer(id, body, version, key)
}
async function save() {
  if (busy.value || blocked.value || childOpen.value) return
  error.value = ''
  const priorUncertain = !!pending.value
  if (pending.value) {
    const elapsed = Date.now() - pending.value.started
    if (elapsed < 0 || elapsed >= 23 * 60 * 60 * 1000) {
      blocked.value = true
      error.value = 'The safe retry window ended. Review current inventory before repeating this action.'
      return
    }
  } else {
    try {
      pending.value = { send: makeAction(), started: Date.now() }
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : 'Check the quantity and destination.'
      return
    }
  }
  busy.value = true
  try {
    if (!pending.value) throw new Error('Missing movement action')
    if (!priorUncertain) {
      wasClosedBoxNumber = undefined
      const target = action.kind === 'pack' ? action.box : action.kind === 'transfer' && targetKind.value === 'container' ? selectedBox.value : null
      if (target) {
        try {
          const state = await props.inventory.containerPackingState(target.id)
          if (state.data.state === 'closed') wasClosedBoxNumber = target.number
        } catch (cause) { if (unauthorized(cause)) return }
        if (!active) return
      }
    }
    await pending.value.send()
    if (active) {
      if (wasClosedBoxNumber !== undefined) toasts.show({ message: 'Box ' + wasClosedBoxNumber + ' reopened' })
      emit('saved')
    }
  } catch (cause) {
    if (!active || unauthorized(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === 409 || status === 412 || status === 428) {
      blocked.value = true
      error.value = 'The inventory changed or this action conflicts. Review current inventory before repeating it.'
    } else if (priorUncertain || status === undefined || status >= 500) {
      error.value = 'The outcome could not be confirmed. Retry the exact same request or review current inventory.'
    } else {
      pending.value = null
      error.value = cause instanceof LocalApiError ? cause.message : 'Unable to save.'
    }
  } finally {
    if (active) busy.value = false
  }
}
onMounted(() => {
  if (action.kind === 'transfer' && !action.placement.containerId) {
    targetKind.value = 'container'
    void loadBoxes()
  }
})
onBeforeUnmount(() => { active = false; ++generation; ++scanGeneration; clearBoxTimer() })
</script>

<template>
  <component :is="inline ? 'div' : LocalModal" v-bind="inline ? {} : { title, closeBlocked: locked || childOpen }" @close="emit('cancel')">
  <section class="detail local-container-form local-movement-form" :aria-label="title">
    <div class="eyebrow">{{ action.kind === 'confirm' ? 'PHYSICAL SIGHTING' : 'INVENTORY MOVEMENT' }}</div>
    <h2>{{ title }}</h2>
    <p v-if="action.kind === 'pack'">Box {{ action.box.number }} · Add items that are not yet recorded in your inventory. To transfer items already recorded elsewhere, use Move items from the item’s current location.</p>
    <p v-else-if="action.kind === 'relocate'">Box {{ action.box.number }} · All recorded contents follow the box. No quantities change.</p>
    <template v-else-if="action.kind === 'confirm'">
      <p>Confirm only if you can physically see Box {{ action.box.number }} at its expected location:</p>
      <p><strong>{{ action.box.locationId ? locationPath(action.box.locationId, props.locations) : 'No location assigned' }}</strong></p>
      <p class="subtle">This records a sighting. It does not move the box or verify its contents.</p>
    </template>
    <p v-else>{{ action.itemName }} · {{ quantityText(action.placement.quantity) }}{{ typeof action.placement.quantity === 'number' || action.placement.quantity.unit === 'count' ? ' units' : '' }} available. Choose where to move some or all of these items. The total quantity stays the same.</p>
    <p v-if="lookupWarning" class="subtle" role="status">Some location or catalogue choices may be unavailable.</p>
    <form @submit.prevent="save">
      <fieldset :disabled="locked || childOpen">
        <template v-if="action.kind === 'pack'">
          <LocalCataloguePicker id="movement-item" ref="itemPicker" label="Item definition" :inventory="inventory" :catalogue="catalogue"
            :lookup-warning="lookupWarning" :disabled="locked || childOpen" allow-create
            @selected="selectItem" @scan="openScanner('product')" @create="openItemCreation" @expired="emit('expired')" />
        </template>
        <template v-if="action.kind === 'pack' || action.kind === 'transfer'">
          <template v-if="candidate && (action.kind === 'transfer' || selectedItem)">
            <LocalChoiceButtons v-if="unitOptions.length > 1" label="Entry unit" :model-value="entryUnit" :options="unitOptions"
              :disabled="locked || childOpen" @update:model-value="changeUnit" />
            <LocalQuantityInput id="movement-quantity" v-model="quantity" :label="action.kind === 'transfer' ? 'Quantity to move' : 'Quantity to add'"
              :basis="basis" :unit="entryUnit" :max="exactMax" :disabled="locked || childOpen" />
            <p v-if="exactRemaining !== null" class="subtle">Remaining at source: {{ quantityText(exactRemaining) }}</p>
          </template>
          <template v-else-if="!candidate">
            <label for="movement-quantity">Quantity {{ action.kind === 'transfer' ? 'to move' : 'to add' }}</label>
            <LocalNumberStepper id="movement-quantity" v-model="quantity" label="quantity" :max="maxQuantity" :digits="2" />
          </template>
        </template>
        <template v-if="action.kind === 'pack'">
          <label for="movement-notes">Notes (optional)</label>
          <textarea id="movement-notes" v-model="notes" maxlength="2000" rows="2" />
        </template>
        <template v-if="action.kind === 'transfer'">
          <label>Destination type</label>
          <LocalChoiceButtons :model-value="targetKind" label="Destination type"
            :options="[{ value: 'location', label: 'Physical location (loose stock)' }, { value: 'container', label: 'Another box' }]"
            @update:model-value="destinationChanged" />
        </template>
        <template v-if="action.kind === 'relocate' || action.kind === 'transfer' && targetKind === 'location'">
          <LocalLocationPicker id="movement-location" ref="locationPicker" v-model="locationId" label="Destination location"
            :inventory="inventory" :locations="props.locations" :lookup-warning="lookupWarning" :exclude-id="excludeLocation"
            :disabled="locked || childOpen || !!initialLocationId" :allow-create="!initialLocationId"
            @scan="openScanner('location')" @create="openLocationCreation" @expired="emit('expired')" />
        </template>
        <template v-if="action.kind === 'transfer' && targetKind === 'container'">
          <LocalRecordPicker id="movement-box" ref="boxPicker" label="Destination box" :query="boxQuery" :selected-id="containerId"
            :options="destinationBoxes.map(row => ({ id: row.id, label: boxLabel(row), detail: row.locationId ? locationPath(row.locationId, props.locations) : 'Location not assigned' }))"
            :loading="boxLoading" :disabled="locked || childOpen" scannable placeholder="Search box number, title or description"
            @query="boxQueryChanged" @choose="chooseBox" @search="loadBoxes()" @scan="openScanner('container')">
            <template #results>
              <p v-if="boxError" role="alert">{{ boxError }} <button type="button" class="small-action" @click="loadBoxes()">Retry</button></p>
              <template v-if="boxPage && !boxLoading">
                <p v-if="!destinationBoxes.length" class="subtle">No eligible boxes on this page.</p>
                <LocalPageNav :meta="boxPage.meta" label="Destination boxes" @page="loadBoxes" />
                <button type="button" class="small-action" @click="openBoxCreation">+ New box{{ boxQuery.trim() && !selectedBox ? ': ' + boxQuery.trim() : '' }}</button>
              </template>
            </template>
          </LocalRecordPicker>
        </template>
      </fieldset>
      <p v-if="error" class="alert" role="alert">{{ error }}</p>
      <div class="local-form-actions">
        <button v-if="!blocked" :class="action.kind === 'pack' || (action.kind === 'relocate' && inline) ? 'local-scan-action' : 'local-primary'" type="submit" :disabled="busy || childOpen">{{ busy ? 'Saving…' : pending ? 'Retry same request' : title }}</button>
        <button v-if="!pending && !blocked" class="small-action" type="button" :disabled="busy || childOpen" @click="emit('cancel')">Cancel</button>
        <button v-else class="small-action" type="button" :disabled="busy || childOpen" @click="emit('review')">Review current inventory</button>
      </div>
      <p v-if="pending || blocked" class="subtle">Leaving discards the in-memory retry key. Review current inventory before repeating an uncertain action.</p>
    </form>
    <LocalCodePicker v-if="scanning" :box-only="scanKind === 'container'" :location-only="scanKind === 'location'" :busy="scanBusy" :error="scanError" @code="scanned" @close="closeScanner" />
    <LocalPackingItemCreate v-if="itemCreation" :inventory="inventory" :initial-name="itemCreation.name" :initial-upc="itemCreation.upc" :lock-upc="!!itemCreation.upc"
      @created="createdItem" @cancel="itemCreation = null" @review="reviewItems" @expired="emit('expired')" />
    <LocalLocationCreate v-if="creationName !== null" :inventory="inventory" :locations="props.locations" :lookup-warning="lookupWarning"
      :initial-name="creationName" @created="createdLocation" @cancel="creationName = null" @review="reviewLocations" @expired="emit('expired')" />
    <LocalContainerForm v-if="creatingBox" :inventory="inventory" :container="null" :locations="props.locations"
      :location-warning="lookupWarning" :initial-label="selectedBox ? '' : boxQuery.trim()"
      @saved="createdBox" @cancel="creatingBox = false" @review="reviewBoxes" @expired="emit('expired')" />
  </section>
  </component>
</template>
