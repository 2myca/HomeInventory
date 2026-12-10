<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import LocalModal from './LocalModal.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import { LocalApiError, newActionKey } from '../localApi'
import { isCandidate, sameQuantity, quantityText, positivePackingAmount, type InventoryClient, type StockDetails, type PackingAmount } from '../packingQuantity'
import { entryUnits, convertQuantityEntry, parseQuantityEntry, subtractQuantities, type QuantityBasis, type EntryUnit, type CanonicalQuantity } from '../quantity'
import LocalQuantityInput from './LocalQuantityInput.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'

const props = defineProps<{ placementId: string; itemId: string; itemName: string; inventory: InventoryClient; expectedBasis?: QuantityBasis }>()
const emit = defineEmits<{ saved: []; review: []; cancel: []; expired: [] }>()
const state = shallowRef<StockDetails | null>(null)
const quantity = ref('1')
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const pending = shallowRef<{ quantity: PackingAmount; remaining: PackingAmount; version: number; key: string; started: number } | null>(null)
const candidate = computed(() => isCandidate(props.inventory))
const exactMax = computed<CanonicalQuantity | undefined>(() => state.value && typeof state.value.quantity !== 'number' ? state.value.quantity : undefined)
const legacyMax = computed(() => typeof state.value?.quantity === 'number' ? state.value.quantity : 0)
const basis = computed(() => exactMax.value?.unit ?? 'count')
const unit = ref<EntryUnit>('count')
const unitOptions = computed(() => entryUnits[basis.value].map(value => ({ value, label: value })))
function changeUnit(value: EntryUnit) {
  if (busy.value || pending.value || blocked.value || value === unit.value) return
  try {
    quantity.value = convertQuantityEntry(quantity.value, basis.value, unit.value, value, { max: exactMax.value })
    unit.value = value
    error.value = ''
  } catch { error.value = 'This amount cannot be represented exactly in that unit.' }
}
const debit = computed<PackingAmount | null>(() => {
  if (!state.value || state.value.assetId) return null
  if (candidate.value) {
    try {
      if (!exactMax.value) return null
      return parseQuantityEntry(quantity.value, basis.value, unit.value, { max: exactMax.value })
    } catch { return null }
  }
  const n = Number(quantity.value)
  return /^[0-9]+$/.test(quantity.value) && Number.isSafeInteger(n) && n >= 1 && n <= legacyMax.value ? n : null
})
const remaining = computed<PackingAmount | null>(() => {
  if (debit.value === null) return null
  return typeof debit.value === 'number' ? legacyMax.value - debit.value
    : exactMax.value ? subtractQuantities(exactMax.value, debit.value) : null
})
const valid = computed(() => debit.value !== null && remaining.value !== null)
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
    if (candidate.value) {
      if (typeof data.quantity === 'number' || !props.expectedBasis || data.quantity.unit !== props.expectedBasis)
        throw new Error('Unexpected stock basis')
      quantityText(data.quantity)
      unit.value = data.quantity.unit
      quantity.value = positivePackingAmount(data.quantity) && data.quantity.unit !== 'count' && data.quantity.amount.startsWith('0.')
        ? data.quantity.amount : '1'
    } else if (typeof data.quantity !== 'number' || !Number.isSafeInteger(data.quantity) || data.quantity < 0) throw new Error('Unexpected count')
    state.value = data
  } catch (cause) {
    if (active && !expired(cause)) error.value = 'Stock details could not be loaded.'
  } finally { if (active) busy.value = false }
}
async function submit() {
  if (busy.value || blocked.value || !state.value) return
  if (!pending.value) {
    if (!valid.value || debit.value === null || remaining.value === null) return
    pending.value = { quantity: debit.value, remaining: remaining.value, version: state.value.version, key: newActionKey(), started: Date.now() }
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
    const inventory = props.inventory
    const result = isCandidate(inventory)
      ? typeof action.quantity !== 'number' ? await inventory.consume(props.placementId, { quantity: action.quantity }, action.version, action.key) : null
      : typeof action.quantity === 'number' ? await inventory.consume(props.placementId, { quantity: action.quantity }, action.version, action.key) : null
    if (!result) throw new Error('Quantity contract changed')
    const { data } = result
    if (!active) return
    if (data.placementId !== props.placementId || data.itemId !== props.itemId ||
        data.version !== action.version + 1 || !sameQuantity(data.quantity, action.remaining)) throw new Error('Unexpected consumption result')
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
      <form v-if="state && !state.assetId && positivePackingAmount(state.quantity)" aria-label="Consume stock" @submit.prevent="submit">
        <p>{{ quantityText(state.quantity) }} currently recorded in this stock record.</p>
        <p v-if="state.lot?.batchCode">Batch: {{ state.lot.batchCode }}</p>
        <template v-if="candidate">
          <LocalChoiceButtons v-if="unitOptions.length > 1" label="Entry unit" :model-value="unit" :options="unitOptions"
            :disabled="busy || !!pending || blocked" @update:model-value="changeUnit" />
          <LocalQuantityInput id="consume-quantity" label="Quantity to consume" v-model="quantity" :basis="basis" :unit="unit"
            :max="exactMax" :disabled="busy || !!pending || blocked" />
        </template>
        <template v-else>
          <label for="consume-quantity">Quantity to consume</label>
          <LocalNumberStepper id="consume-quantity" label="consumption quantity" v-model="quantity" :max="legacyMax" :digits="2" :disabled="busy || !!pending || blocked" />
        </template>
        <p v-if="valid && remaining !== null">Remaining after consumption: <strong>{{ quantityText(remaining) }}</strong></p>
        <p class="subtle">This reduces actual stock. Batch, location and intended use are retained. It does not record a sale or move. This action cannot be undone here.</p>
        <button type="submit" class="local-primary" :disabled="busy || blocked || !valid">{{ pending ? 'Retry consumption' : 'Confirm consumption' }}</button>
      </form>
      <p v-else-if="state">Only positive recorded stock without an individually identified asset can be consumed.</p>
      <button v-if="pending || blocked" type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current stock</button>
      <button v-else type="button" class="small-action" :disabled="busy" @click="emit('cancel')">Cancel</button>
    </section>
  </LocalModal>
</template>
