<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import LocalModal from './LocalModal.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import { LocalApiError, newActionKey, type LocalInventory, type createLocalApi } from '../localApi'

const props = defineProps<{ placementId: string; itemId: string; itemName: string; inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']> }>()
const emit = defineEmits<{ saved: []; review: []; cancel: []; expired: [] }>()
const state = shallowRef<LocalInventory['StockDetailsState'] | null>(null)
const quantity = ref('1')
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const pending = shallowRef<{ quantity: number; version: number; key: string; started: number } | null>(null)
const valid = computed(() => !!state.value && !state.value.assetId && /^[0-9]+$/.test(quantity.value) &&
  Number.isSafeInteger(Number(quantity.value)) && Number(quantity.value) >= 1 && Number(quantity.value) <= state.value.quantity)
let active = true
function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) { active = false; emit('expired'); return true }
  return false
}
async function load() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const { data } = await props.inventory.stockDetails(props.placementId)
    if (!active) return
    if (data.placementId !== props.placementId || data.itemId !== props.itemId) throw new Error('Unexpected stock')
    state.value = data
  } catch (cause) {
    if (active && !expired(cause)) error.value = 'Stock details could not be loaded.'
  } finally { if (active) busy.value = false }
}
async function submit() {
  if (busy.value || blocked.value || !state.value) return
  if (!pending.value) {
    if (!valid.value) return
    pending.value = { quantity: Number(quantity.value), version: state.value.version, key: newActionKey(), started: Date.now() }
  }
  const action = pending.value
  // The receipt window is 24 hours; leave a margin for transit/clock skew.
  const elapsed = Date.now() - action.started
  if (elapsed < 0 || elapsed >= 23 * 60 * 60 * 1000) {
    blocked.value = true
    error.value = 'Retry window expired. Review current stock before any new action.'
    return
  }
  busy.value = true
  error.value = ''
  try {
    const { data } = await props.inventory.consume(props.placementId, { quantity: action.quantity }, action.version, action.key)
    if (!active) return
    if (data.placementId !== props.placementId || data.itemId !== props.itemId ||
        data.version !== action.version + 1 || data.quantity !== state.value.quantity - action.quantity) throw new Error('Unexpected consumption result')
    emit('saved')
  } catch (cause) {
    if (!active || expired(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === undefined || status >= 500) {
      error.value = 'Consumption could not be confirmed. Retry the same request or review current stock.'
    } else {
      blocked.value = true
      error.value = 'Consumption could not be completed. Review current stock before trying again.'
    }
  } finally { if (active) busy.value = false }
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false })
</script>
<template>
  <LocalModal :title="'Consume stock — ' + itemName" :close-blocked="busy || !!pending || blocked" @close="emit('cancel')">
    <section class="local-container-form">
      <p v-if="busy && !state" role="status">Loading stock…</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <button v-if="!state && !busy" type="button" class="small-action" @click="load">Retry</button>
      <form v-if="state && !state.assetId && state.quantity > 0" aria-label="Consume stock" @submit.prevent="submit">
        <p>{{ state.quantity }} currently recorded in this stock record.</p>
        <p v-if="state.lot?.batchCode">Batch: {{ state.lot.batchCode }}</p>
        <label for="consume-quantity">Quantity to consume</label>
        <LocalNumberStepper id="consume-quantity" label="consumption quantity" v-model="quantity" :max="state.quantity" :digits="2" :disabled="busy || !!pending || blocked" />
        <p v-if="valid">Remaining after consumption: <strong>{{ state.quantity - Number(quantity) }}</strong></p>
        <p class="subtle">This reduces actual stock. Batch, location and intended use are retained. It does not record a sale or move. This action cannot be undone here.</p>
        <button type="submit" class="local-primary" :disabled="busy || blocked || !valid">{{ pending ? 'Retry consumption' : 'Confirm consumption' }}</button>
      </form>
      <p v-else-if="state">Only positive counted stock without an individually identified asset can be consumed.</p>
      <button v-if="pending || blocked" type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current stock</button>
      <button v-else type="button" class="small-action" :disabled="busy" @click="emit('cancel')">Cancel</button>
    </section>
  </LocalModal>
</template>
