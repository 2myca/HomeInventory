<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { InventoryClient } from '../packingQuantity'
import { locationPath } from '../locationPath'
import { labelCode } from '../labelCode'
import LocalRecordPicker from './LocalRecordPicker.vue'
import LocalLocationPicker from './LocalLocationPicker.vue'
import LocalLocationCreate from './LocalLocationCreate.vue'
import LocalCodePicker from './LocalCodePicker.vue'
import LocalMovementForm from './LocalMovementForm.vue'
import LocalPageNav from './LocalPageNav.vue'

type Box = LocalInventory['Container']
type Location = LocalInventory['Location']
const props = defineProps<{
  order: 'box' | 'location'
  initialBox?: Box | null
  inventory: InventoryClient
  locations: Location[]
  lookupWarning: boolean
}>()
const emit = defineEmits<{ done: []; expired: [] }>()
const box = shallowRef<Box | null>(props.order === 'box' && props.initialBox?.groupId === props.inventory.groupId ? props.initialBox : null)
const destination = shallowRef<Location | null>(null)
const expected = computed(() => props.order === 'box'
  ? box.value ? 'location' : 'container'
  : destination.value ? 'container' : 'location')
const allLocations = computed(() => destination.value
  ? [...props.locations.filter(row => row.id !== destination.value?.id), destination.value]
  : props.locations)
const ready = computed(() => !!box.value && !!destination.value && box.value.locationId !== destination.value.id)
const notice = ref('')
const query = ref('')
const page = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const loading = ref(false)
const boxError = ref('')
const locationId = ref('')
const locationPicker = ref<InstanceType<typeof LocalLocationPicker> | null>(null)
const creationName = ref<string | null>(null)
const scanning = ref(false)
const scanBusy = ref(false)
const scanError = ref('')
const childOpen = computed(() => scanning.value || creationName.value !== null)
let generation = 0
let timer: ReturnType<typeof setTimeout> | undefined
let active = true

function clearTimer() {
  if (timer !== undefined) clearTimeout(timer)
  timer = undefined
}
function resetBoxSearch() {
  ++generation
  clearTimer()
  loading.value = false
  page.value = null
  query.value = ''
  boxError.value = ''
}
function eligibleBox(row: Box) {
  return row.groupId === props.inventory.groupId && (!destination.value || row.locationId !== destination.value.id)
}
const choices = computed(() => (page.value?.data ?? []).filter(eligibleBox).map(row => ({
  id: row.id, label: 'Box ' + row.number + ' · ' + (row.label || 'Untitled box'),
  detail: row.locationId ? locationPath(row.locationId, allLocations.value) : 'Location not assigned',
})))
async function findBoxes(number = 1) {
  if (childOpen.value || expected.value !== 'container' || ready.value) return
  clearTimer()
  const request = ++generation
  loading.value = true
  page.value = null
  boxError.value = ''
  notice.value = ''
  try {
    const response = await props.inventory.containers({ page: number, pageSize: 24, ...(query.value.trim() ? { q: query.value.trim() } : {}) })
    if (active && request === generation) {
      if (response.data.some(row => row.groupId !== props.inventory.groupId)) throw new Error('Unexpected household')
      page.value = response
    }
  } catch (cause) {
    if (!active || request !== generation) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else boxError.value = 'Unable to load boxes. Try again.'
  } finally { if (active && request === generation) loading.value = false }
}
function changed(value: string) {
  if (childOpen.value || ready.value) return
  query.value = value
  ++generation
  clearTimer()
  page.value = null
  boxError.value = ''
  loading.value = true
  timer = setTimeout(() => { void findBoxes() }, 250)
}
function select(value: LocalInventory['LabelResolution']) {
  if (!active || ready.value || value.kind !== expected.value) return
  const row = value.kind === 'container' ? value.container : value.location
  if (row.groupId !== props.inventory.groupId) {
    notice.value = 'Choose a record in this inventory.'
    locationId.value = ''
    return
  }
  resetBoxSearch()
  notice.value = ''
  if (value.kind === 'container') box.value = value.container
  else destination.value = value.location
  if (box.value && destination.value && box.value.locationId === destination.value.id) {
    notice.value = 'Box already at this location. No move or sighting recorded.'
    if (props.order === 'location') box.value = null
    else { destination.value = null; locationId.value = '' }
  }
}
function chooseBox(id: string) {
  if (loading.value || childOpen.value) return
  const row = page.value?.data.find(row => row.id === id && eligibleBox(row))
  if (row) select({ kind: 'container', container: row })
}
function chooseLocation(row: Location) {
  select({ kind: 'location', location: row })
}
function openScanner() {
  if (childOpen.value || ready.value) return
  clearTimer()
  ++generation
  loading.value = false
  scanError.value = ''
  scanning.value = true
}
async function scanned(code: string) {
  if (!scanning.value || scanBusy.value) return
  scanBusy.value = true
  scanError.value = ''
  try {
    const result = await props.inventory.resolveLabel(code)
    if (!active) return
    const value = result.data
    const row = value.kind === 'container' ? value.container : value.location
    if (value.kind !== expected.value || row.groupId !== props.inventory.groupId || labelCode(value.kind, row) !== code) {
      scanError.value = expected.value === 'container' ? 'Scan a matching box label in this inventory.' : 'Scan a matching location label in this inventory.'
      return
    }
    scanning.value = false
    select(value)
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else scanError.value = 'Unable to resolve this label. Try again.'
  } finally { if (active) scanBusy.value = false }
}
function openCreation(name: string) {
  if (!childOpen.value && expected.value === 'location' && !ready.value) creationName.value = name
}
function createdLocation(row: Location) {
  if (!active || creationName.value === null) return
  creationName.value = null
  if (!locationPicker.value?.select(row)) {
    notice.value = 'Creation response did not match this destination. Review existing locations.'
    void locationPicker.value?.reviewCreation(row.name)
  }
}
function reviewLocations(name: string) {
  creationName.value = null
  void locationPicker.value?.reviewCreation(name)
}
function saved() {
  if (props.order === 'box') emit('done')
  else {
    notice.value = 'Move saved. Select the next box or finish.'
    box.value = null
  }
}
function cancelMove() {
  if (props.order === 'box') { destination.value = null; locationId.value = '' }
  else box.value = null
}
onBeforeUnmount(() => { active = false; ++generation; clearTimer() })
</script>

<template>
  <section class="detail local-container-form" aria-label="Scan placement">
    <h2>{{ order === 'box' ? 'Box-first placement' : 'Location-first placement' }}</h2>
    <p>Scan or select a box and destination. Only an explicit move changes inventory; it does not record a physical sighting.</p>
    <p v-if="box">Box {{ box.number }} · {{ box.label || 'Untitled box' }} · From {{ box.locationId ? locationPath(box.locationId, allLocations) : 'Location not assigned' }}</p>
    <p v-if="destination"><strong>Destination: {{ locationPath(destination.id, allLocations) }}</strong></p>
    <LocalMovementForm v-if="ready && box && destination" :action="{ kind: 'relocate', box }"
      :inventory="inventory" :locations="allLocations" :catalogue="[]" :lookup-warning="lookupWarning"
      inline :initial-location-id="destination.id" @saved="saved" @cancel="cancelMove" @review="emit('done')" @expired="emit('expired')" />
    <template v-else>
      <p v-if="notice" role="status">{{ notice }}</p>
      <h3>{{ expected === 'container' ? 'Select a box' : 'Select a location' }}</h3>
      <LocalLocationPicker v-if="expected === 'location'" id="scan-placement-location" ref="locationPicker" v-model="locationId"
        label="Destination location" :inventory="inventory" :locations="allLocations" :lookup-warning="lookupWarning"
        :exclude-id="box?.locationId" :disabled="childOpen" allow-create
        @selected="chooseLocation" @scan="openScanner" @create="openCreation" @expired="emit('expired')" />
      <LocalRecordPicker v-else id="scan-placement-box-query" label="Existing box" :query="query" :options="choices"
        :loading="loading" :disabled="childOpen" scannable placeholder="Search box number, title or description"
        @query="changed" @choose="chooseBox" @search="findBoxes()" @scan="openScanner">
        <template #results>
          <p v-if="boxError" role="alert">{{ boxError }} <button type="button" class="small-action" @click="findBoxes()">Retry</button></p>
          <template v-else-if="!loading">
            <template v-if="page">
              <p v-if="!choices.length" class="subtle">No eligible boxes on this page.</p>
              <LocalPageNav :meta="page.meta" label="Boxes" @page="findBoxes" />
            </template>
            <button v-if="!page || query.trim()" type="button" class="small-action" @click="query = ''; findBoxes()">Browse all boxes</button>
          </template>
        </template>
      </LocalRecordPicker>
      <button type="button" class="small-action" :disabled="childOpen" @click="emit('done')">Done</button>
    </template>
    <LocalCodePicker v-if="scanning" :box-only="expected === 'container'" :location-only="expected === 'location'"
      :busy="scanBusy" :error="scanError" @code="scanned" @close="scanning = false" />
    <LocalLocationCreate v-if="creationName !== null" :inventory="inventory" :locations="allLocations" :lookup-warning="lookupWarning"
      :initial-name="creationName" @created="createdLocation" @cancel="creationName = null" @review="reviewLocations" @expired="emit('expired')" />
  </section>
</template>
