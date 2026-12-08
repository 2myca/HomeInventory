<script setup lang="ts">
import LocalModal from './LocalModal.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type createLocalApi, type LocalInventory } from '../localApi'
import { locationPath } from '../locationPath'
import LocalPageNav from './LocalPageNav.vue'

type Container = LocalInventory['Container']
type Placement = LocalInventory['Placement']
type InventoryClient = ReturnType<ReturnType<typeof createLocalApi>['forSession']>
type Action = { kind: 'pack'; box: Container } | { kind: 'relocate'; box: Container } | { kind: 'confirm'; box: Container } | { kind: 'transfer'; placement: Placement; itemName: string }
const props = defineProps<{
  action: Action
  inventory: InventoryClient
  locations: LocalInventory['Location'][]
  catalogue: LocalInventory['CatalogueItem'][]
  lookupWarning: boolean
  initialLocationId?: string
  inline?: boolean
}>()
const emit = defineEmits<{ saved: []; review: []; cancel: []; expired: [] }>()
const action = props.action
const itemId = ref('')
const itemFilter = ref('')
const quantity = ref('1')
const notes = ref('')
const targetKind = ref<'location' | 'container'>('location')
const locationId = ref(props.initialLocationId ?? '')
const containerId = ref('')
const selectedBox = shallowRef<Container | null>(null)
const boxQuery = ref('')
const boxPage = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const boxLoading = ref(false)
const boxError = ref('')
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const pending = shallowRef<{ send: () => Promise<unknown>; started: number } | null>(null)
const locked = computed(() => busy.value || !!pending.value || blocked.value)
const title = computed(() => action.kind === 'pack' ? 'Add items to box' : action.kind === 'relocate' ? 'Move box' : action.kind === 'confirm' ? 'Confirm location' : 'Move items')
const maxQuantity = action.kind === 'transfer' ? action.placement.quantity : 2147483647
const matchingItems = computed(() => {
  const term = itemFilter.value.trim().toLowerCase()
  return props.catalogue.filter(item => item.id === itemId.value || !term ||
    [item.name, item.upc, item.category].some(value => value?.toLowerCase().includes(term)))
})
const locations = computed(() => props.locations.filter(location =>
  action.kind === 'relocate' ? location.id !== action.box.locationId :
    action.kind !== 'transfer' || !!action.placement.containerId || location.id !== action.placement.locationId))
const destinationBoxes = computed(() => action.kind === 'transfer'
  ? (boxPage.value?.data ?? []).filter(box => box.id !== action.placement.containerId) : [])
let active = true
let generation = 0
function unauthorized(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    emit('expired')
    return true
  }
  return false
}
async function loadBoxes(page = 1) {
  if (locked.value) return
  const request = ++generation
  boxLoading.value = true
  boxError.value = ''
  boxPage.value = null
  try {
    const result = await props.inventory.containers({ page, pageSize: 24, ...(boxQuery.value.trim() ? { q: boxQuery.value.trim() } : {}) })
    if (active && request === generation) boxPage.value = result
  } catch (cause) {
    if (!active || unauthorized(cause)) return
    if (request === generation) boxError.value = 'Unable to load destination boxes. Try again.'
  } finally {
    if (active && request === generation) boxLoading.value = false
  }
}
function selectBox(box: Container) {
  containerId.value = box.id
  selectedBox.value = box
}
function destinationChanged() {
  locationId.value = ''
  containerId.value = ''
  selectedBox.value = null
  if (targetKind.value === 'container') void loadBoxes()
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
    if (!locations.value.some(location => location.id === locationId.value)) throw new Error('Choose a different destination location.')
    const body: LocalInventory['RelocateContainer'] = { locationId: locationId.value }
    const { id, version } = action.box
    return () => props.inventory.relocate(id, body, version, key)
  }
  const amount = Number(quantity.value)
  if (!/^[0-9]+$/.test(quantity.value) || !Number.isSafeInteger(amount) || amount < 1 || amount > maxQuantity) {
    throw new Error('Enter a positive whole quantity within the available amount.')
  }
  if (action.kind === 'pack') {
    if (!props.catalogue.some(item => item.id === itemId.value)) throw new Error('Choose an existing catalogue item.')
    const body: LocalInventory['CreatePackedPlacement'] = { itemId: itemId.value, quantity: amount, notes: notes.value.trim() || null }
    const id = action.box.id
    return () => props.inventory.pack(id, body, key)
  }
  let body: LocalInventory['TransferPlacement']
  if (targetKind.value === 'location') {
    if (!locations.value.some(location => location.id === locationId.value)) throw new Error('Choose a destination location.')
    body = { quantity: amount, locationId: locationId.value }
  } else {
    if (!selectedBox.value || selectedBox.value.id !== containerId.value || containerId.value === action.placement.containerId) {
      throw new Error('Choose a different destination box.')
    }
    body = { quantity: amount, containerId: containerId.value }
  }
  const { id, version } = action.placement
  return () => props.inventory.transfer(id, body, version, key)
}
async function save() {
  if (busy.value || blocked.value) return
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
    await pending.value.send()
    if (active) emit('saved')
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
onBeforeUnmount(() => { active = false; ++generation })
</script>

<template>
  <component :is="inline ? 'div' : LocalModal" v-bind="inline ? {} : { title, closeBlocked: locked }" @close="emit('cancel')">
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
    <p v-else>{{ action.itemName }} · {{ action.placement.quantity }} units available. Choose where to move some or all of these items. The total quantity stays the same.</p>
    <p v-if="lookupWarning" class="subtle" role="status">Some location or catalogue choices may be unavailable.</p>
    <form @submit.prevent="save">
      <fieldset :disabled="locked">
        <template v-if="action.kind === 'pack'">
          <label for="movement-item-filter">Filter item definitions</label>
          <input id="movement-item-filter" v-model="itemFilter" placeholder="Name, UPC or category" />
          <label for="movement-item">Item definition</label>
          <select id="movement-item" v-model="itemId" required>
            <option value="">Choose an item</option>
            <option v-for="item in matchingItems" :key="item.id" :value="item.id">{{ item.name }}{{ item.upc ? ' · ' + item.upc : '' }}</option>
          </select>
          <p v-if="!matchingItems.length" class="subtle">No matching definitions. Add one in Item catalogue first.</p>
        </template>
        <template v-if="action.kind === 'pack' || action.kind === 'transfer'">
          <label for="movement-quantity">Quantity {{ action.kind === 'transfer' ? 'to move' : 'to add' }}</label>
          <LocalNumberStepper id="movement-quantity" v-model="quantity" label="quantity" :max="maxQuantity" :digits="2" />
        </template>
        <template v-if="action.kind === 'pack'">
          <label for="movement-notes">Notes (optional)</label>
          <textarea id="movement-notes" v-model="notes" maxlength="2000" rows="2" />
        </template>
        <template v-if="action.kind === 'transfer'">
          <label for="movement-destination-kind">Destination type</label>
          <select id="movement-destination-kind" v-model="targetKind" @change="destinationChanged">
            <option value="location">Physical location (loose stock)</option>
            <option value="container">Another box</option>
          </select>
        </template>
        <template v-if="action.kind === 'relocate' || action.kind === 'transfer' && targetKind === 'location'">
          <label for="movement-location">Destination location</label>
          <select id="movement-location" v-model="locationId" :disabled="!!initialLocationId" required>
            <option value="">Choose a location</option>
            <option v-for="location in locations" :key="location.id" :value="location.id">{{ locationPath(location.id, props.locations) }}</option>
          </select>
        </template>
        <template v-if="action.kind === 'transfer' && targetKind === 'container'">
          <label for="movement-box-query">Find destination box</label>
          <div class="local-form-actions">
            <input id="movement-box-query" v-model="boxQuery" maxlength="200" placeholder="Description, title, colour" />
            <button type="button" class="small-action" @click="loadBoxes()">Search boxes</button>
          </div>
          <p v-if="selectedBox">Selected: Box {{ selectedBox.number }} · {{ selectedBox.label || 'Untitled box' }}</p>
          <p v-if="boxLoading" role="status">Loading destination boxes…</p>
          <p v-if="boxError" role="alert">{{ boxError }}</p>
          <template v-if="boxPage">
            <div v-for="box in destinationBoxes" :key="box.id" class="local-destination-option">
              <label><input type="radio" name="destination-box" :checked="containerId === box.id" @change="selectBox(box)" /> Box {{ box.number }} · {{ box.label || 'Untitled box' }} · {{ box.locationId ? locationPath(box.locationId, props.locations) : 'Location not assigned' }}</label>
            </div>
            <LocalPageNav :meta="boxPage.meta" label="Destination boxes" @page="loadBoxes" />
          </template>
        </template>
      </fieldset>
      <p v-if="error" class="alert" role="alert">{{ error }}</p>
      <div class="local-form-actions">
        <button v-if="!blocked" class="local-primary" type="submit" :disabled="busy">{{ busy ? 'Saving…' : pending ? 'Retry same request' : title }}</button>
        <button v-if="!pending && !blocked" class="small-action" type="button" :disabled="busy" @click="emit('cancel')">Cancel</button>
        <button v-else class="small-action" type="button" :disabled="busy" @click="emit('review')">Review current inventory</button>
      </div>
      <p v-if="pending || blocked" class="subtle">Leaving discards the in-memory retry key. Review current inventory before repeating an uncertain action.</p>
    </form>
  </section>
  </component>
</template>
