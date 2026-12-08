<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, type createLocalApi, type LocalInventory } from '../localApi'
import { locationPath } from '../locationPath'
import LocalLabelLookup from './LocalLabelLookup.vue'
import LocalMovementForm from './LocalMovementForm.vue'
import LocalPageNav from './LocalPageNav.vue'

type Box = LocalInventory['Container']
type Location = LocalInventory['Location']
const props = defineProps<{
  order: 'box' | 'location'
  inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']>
  locations: Location[]
  lookupWarning: boolean
}>()
const emit = defineEmits<{ done: []; expired: [] }>()
const box = shallowRef<Box | null>(null)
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
let generation = 0
let active = true
async function findBoxes(number = 1) {
  const request = ++generation
  loading.value = true
  notice.value = ''
  try {
    const response = await props.inventory.containers({ page: number, pageSize: 24, ...(query.value.trim() ? { q: query.value.trim() } : {}) })
    if (active && request === generation) page.value = response
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else if (request === generation) notice.value = 'Unable to load boxes. Try again.'
  } finally {
    if (active && request === generation) loading.value = false
  }
}
function select(value: LocalInventory['LabelResolution']) {
  if (ready.value || value.kind !== expected.value) return
  ++generation
  loading.value = false
  page.value = null
  query.value = ''
  notice.value = ''
  if (value.kind === 'container') box.value = value.container
  else destination.value = value.location
  if (box.value && destination.value && box.value.locationId === destination.value.id) {
    notice.value = 'Box already at this location. No move or sighting recorded.'
    if (props.order === 'location') box.value = null
    else destination.value = null
  }
}
function saved() {
  if (props.order === 'box') emit('done')
  else {
    notice.value = 'Move saved. Select the next box or finish.'
    box.value = null
  }
}
function cancelMove() {
  if (props.order === 'box') destination.value = null
  else box.value = null
}
onBeforeUnmount(() => { active = false; ++generation })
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
      <LocalLabelLookup :key="expected" :inventory="inventory" :locations="allLocations" :selection-kind="expected"
        @selected="select" @expired="emit('expired')" />
      <template v-if="expected === 'location'">
        <p v-if="lookupWarning">Some manual location choices may be unavailable.</p>
        <label for="scan-placement-location">Or choose a location manually</label>
        <select id="scan-placement-location" value="" @change="event => { const row = locations.find(location => location.id === (event.target as HTMLSelectElement).value); if (row) select({ kind: 'location', location: row }) }">
          <option value="">Choose a location</option>
          <option v-for="location in locations" :key="location.id" :value="location.id">{{ locationPath(location.id, locations) }}</option>
        </select>
      </template>
      <template v-else>
        <label for="scan-placement-box-query">Or find a box manually</label>
        <div class="local-form-actions">
          <input id="scan-placement-box-query" v-model="query" maxlength="200" />
          <button type="button" class="small-action" :disabled="loading" @click="findBoxes()">Search boxes</button>
        </div>
        <p v-if="loading" role="status">Loading boxes…</p>
        <template v-else-if="page">
          <p v-if="!page.data.length">No matching boxes.</p>
          <button v-for="row in page.data" :key="row.id" type="button" class="small-action" @click="select({ kind: 'container', container: row })">Box {{ row.number }} · {{ row.label || 'Untitled box' }}</button>
          <LocalPageNav :meta="page.meta" label="Boxes" @page="findBoxes" />
        </template>
      </template>
      <button type="button" class="small-action" @click="emit('done')">Done</button>
    </template>
  </section>
</template>
