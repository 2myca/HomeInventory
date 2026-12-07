<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'
import LocalPageNav from './LocalPageNav.vue'
const props = defineProps<{
  boxId: string
  inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']>
}>()
const emit = defineEmits<{ expired: [] }>()
const page = shallowRef<LocalInventory['BoxActivityPage'] | null>(null)
const loading = ref(false)
const unavailable = ref(false)
let generation = 0
let active = true
let requested = 1
const labels: Record<LocalInventory['BoxActivity']['kind'], string> = {
  created: 'Box created',
  metadata_changed: 'Box details updated',
  move: 'Box moved',
  physical_confirm: 'Location confirmed',
}
async function load(number = 1) {
  const request = ++generation
  requested = number
  loading.value = true
  unavailable.value = false
  page.value = null
  try {
    const result = await props.inventory.boxActivity(props.boxId, { page: number, pageSize: 24 })
    if (active && generation === request) page.value = result
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else if (generation === request) unavailable.value = true
  } finally {
    if (active && generation === request) loading.value = false
  }
}
function date(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false; ++generation })
</script>
<template>
  <section aria-label="Box activity" class="local-activity">
    <h3>Activity</h3>
    <p class="subtle">Recorded box changes and physical confirmations. Imported history, digital views, scans and individual stock transfers are not included in this timeline.</p>
    <p v-if="loading" role="status">Loading activity…</p>
    <p v-else-if="unavailable" role="alert">Activity unavailable. <button type="button" class="small-action" @click="load(requested)">Retry</button></p>
    <template v-else-if="page">
      <p v-if="!page.data.length" class="empty-note">No recorded activity on this page.</p>
      <ol v-else class="local-activity-timeline">
        <li v-for="(event, index) in page.data" :key="event.occurredAt + ':' + index">
          <span class="activity-marker" :class="event.kind" aria-hidden="true">{{ event.kind === 'physical_confirm' ? '✓' : event.kind === 'move' ? '↔' : event.kind === 'created' ? '+' : '·' }}</span>
          <div><strong>{{ labels[event.kind] }}</strong><time :datetime="event.occurredAt">{{ date(event.occurredAt) }}</time></div>
        </li>
      </ol>
      <LocalPageNav :meta="page.meta" label="Activity" @page="load" />
      <button type="button" class="small-action" @click="load(requested)">Refresh activity</button>
    </template>
  </section>
</template>
