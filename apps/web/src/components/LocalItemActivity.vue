<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import { quantityText, type InventoryClient } from '../packingQuantity'
import LocalPageNav from './LocalPageNav.vue'

const props = defineProps<{
  itemId: string
  inventory: Pick<InventoryClient, 'itemActivity'>
}>()
const emit = defineEmits<{ expired: [] }>()
const page = shallowRef<Awaited<ReturnType<InventoryClient['itemActivity']>> | null>(null)
const loading = ref(false)
const unavailable = ref(false)
let active = true
let generation = 0
let requested = 1
const labels: Record<LocalInventory['ItemActivity']['kind'], string> = {
  created: 'Item created',
  metadata_changed: 'Item details updated',
  stock_added: 'Stock added',
  stock_moved: 'Stock moved',
  stock_consumed: 'Stock consumed',
  stock_production_input: 'Used in production',
  stock_production_output: 'Produced stock',
  stock_addition_undone: 'Stock addition undone',
  stock_move_undone: 'Stock move undone',
  details_changed: 'Details changed',
  details_change_undone: 'Details change undone',
}

async function load(number = 1) {
  const request = ++generation
  requested = number
  loading.value = true
  unavailable.value = false
  page.value = null
  try {
    const result = await props.inventory.itemActivity(props.itemId, { page: number, pageSize: 24 })
    if (active && generation === request) page.value = result
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) {
      active = false
      page.value = null
      emit('expired')
    } else if (generation === request) unavailable.value = true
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
  <section aria-label="Item activity" class="local-activity">
    <h2>Activity history</h2>
    <p class="subtle">Recorded catalogue and stock actions, not current physical inventory. Private media, imported history, scans, digital views and whole-box moves are not included. </p>
    <p v-if="loading" role="status">Loading activity…</p>
    <p v-else-if="unavailable" role="alert">Activity unavailable. <button type="button" class="small-action" @click="load(requested)">Retry</button></p>
    <template v-else-if="page">
      <p v-if="!page.data.length" class="empty-note">No recorded activity on this page.</p>
      <ol v-else class="local-activity-timeline">
        <li v-for="(event, index) in page.data" :key="event.occurredAt + ':' + index">
          <span class="activity-marker" :class="event.kind" aria-hidden="true">{{ event.kind === 'stock_moved' ? '↔' : event.kind === 'created' || event.kind === 'stock_added' ? '+' : event.kind === 'stock_addition_undone' || event.kind === 'stock_move_undone' ? '↶' : '·' }}</span>
          <div><strong>{{ labels[event.kind] }}<template v-if="event.quantity !== undefined"> · {{ quantityText(event.quantity) }}</template></strong><time :datetime="event.occurredAt">{{ date(event.occurredAt) }}</time></div>
        </li>
      </ol>
      <LocalPageNav :meta="page.meta" label="Item activity" @page="load" />
      <button type="button" class="small-action" @click="load(requested)">Refresh activity</button>
    </template>
  </section>
</template>
