<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'
import LocalPageNav from './LocalPageNav.vue'
import BoxPackingBadges from './BoxPackingBadges.vue'
import { useBoxPackingStates } from '../composables/useBoxPackingStates'

const props = defineProps<{
  locationId: string
  inventory: Pick<ReturnType<ReturnType<typeof createLocalApi>['forSession']>, 'locationContainers' | 'containerPackingStates'>
}>()
const emit = defineEmits<{ box: [string]; expired: [] }>()
const page = shallowRef<LocalInventory['LocationContainerPage'] | null>(null)
const states = useBoxPackingStates(() => props.inventory, () => (page.value?.data ?? []).map(row => row.container.id), () => emit('expired'))
const loading = ref(false)
const error = ref(false)
let active = true
let generation = 0
let requestedPage = 1
async function load(number = 1) {
  const request = ++generation
  requestedPage = number
  loading.value = true
  error.value = false
  page.value = null
  try {
    const result = await props.inventory.locationContainers(props.locationId, { page: number, pageSize: 24 })
    if (active && request === generation) page.value = result
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else if (request === generation) error.value = true
  } finally {
    if (active && request === generation) loading.value = false
  }
}
function formatTime(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false; ++generation })
</script>

<template>
  <section class="local-location-contents" aria-label="Expected boxes">
    <h4>Expected boxes <span v-if="page">({{ page.meta.totalCount }})</span></h4>
    <p class="subtle">Directly assigned here, excluding child locations and loose stock. A recorded location is not a physical sighting.</p>
    <p v-if="loading" role="status">Loading expected boxes…</p>
    <p v-else-if="error" role="alert">Expected boxes unavailable. <button type="button" class="small-action" @click="load(requestedPage)">Retry</button></p>
    <template v-else-if="page">
      <p v-if="!page.data.length" class="subtle">{{ page.meta.totalCount ? 'No boxes on this page.' : 'No boxes directly assigned here.' }}</p>
      <ul v-else class="results-list">
        <li v-for="row in page.data" :key="row.container.id">
          <div class="result-info">
            <strong>Box {{ row.container.number }} · {{ row.container.label || 'Untitled box' }}</strong>
            <BoxPackingBadges :state="states[row.container.id]" />
            <span v-if="row.confirmation">Physically confirmed <time :datetime="row.confirmation.recordedAt">{{ formatTime(row.confirmation.recordedAt) }}</time></span>
            <span v-else>Not physically confirmed at this location</span>
          </div>
          <button type="button" class="small-action" @click="emit('box', row.container.id)">Open box</button>
        </li>
      </ul>
      <LocalPageNav :meta="page.meta" label="Expected boxes" @page="load" />
      <button type="button" class="small-action" @click="load(requestedPage)">Refresh expected boxes</button>
    </template>
  </section>
</template>
