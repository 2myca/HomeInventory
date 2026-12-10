<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import LocalModal from './LocalModal.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, quantityText, sameQuantity, positivePackingAmount, type InventoryClient, type StockDetails } from '../packingQuantity'
import { entryUnits, parseQuantityEntry, convertQuantityEntry, compareQuantities, subtractQuantities, type CanonicalQuantity, type EntryUnit, type QuantityBasis } from '../quantity'
import LocalQuantityInput from './LocalQuantityInput.vue'

type State = StockDetails
type Body = LocalInventory['SetStockDetails'] | V2['SetStockDetails']
const props = defineProps<{ placementId: string; itemId: string; itemName: string; inventory: InventoryClient; expectedBasis?: QuantityBasis }>()
const emit = defineEmits<{ saved: [string]; review: []; cancel: []; expired: [] }>()
const state = shallowRef<State | null>(null)
const batch = ref('')
const produced = ref('')
const expiry = ref('')
const purpose = ref<'' | 'household' | 'sale'>('')
const quantity = ref('1')
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const candidate = computed(() => isCandidate(props.inventory))
const exactMax = computed<CanonicalQuantity | undefined>(() => state.value && typeof state.value.quantity !== 'number' ? state.value.quantity : undefined)
const legacyMax = computed(() => typeof state.value?.quantity === 'number' ? state.value.quantity : 0)
const basis = computed(() => exactMax.value?.unit ?? 'count')
const unit = ref<EntryUnit>('count')
const unitOptions = computed(() => entryUnits[basis.value].map(value => ({ value, label: value })))
const eligible = computed(() => !!state.value && positivePackingAmount(state.value.quantity))
const exactAllocation = computed(() => {
  try { return exactMax.value ? parseQuantityEntry(quantity.value, basis.value, unit.value, { max: exactMax.value }) : null }
  catch { return null }
})
const exactRemaining = computed(() => exactMax.value && exactAllocation.value ? subtractQuantities(exactMax.value, exactAllocation.value) : null)
function changeUnit(value: EntryUnit) {
  if (busy.value || blocked.value || dirtyLot.value || value === unit.value) return
  try {
    quantity.value = convertQuantityEntry(quantity.value, basis.value, unit.value, value, { max: exactMax.value })
    unit.value = value
    error.value = ''
  } catch { error.value = 'This quantity cannot be represented exactly in that unit.' }
}
const dirtyLot = computed(() => batch.value !== (state.value?.lot?.batchCode ?? '') || produced.value !== (state.value?.lot?.producedOn ?? '') || expiry.value !== (state.value?.lot?.expiresOn ?? ''))
const dirtyPurpose = computed(() => purpose.value !== (state.value?.purpose ?? ''))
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
    } else if (typeof data.quantity !== 'number' || !Number.isSafeInteger(data.quantity) || data.quantity < 0) throw new Error('Unexpected count')
    state.value = data
    batch.value = data.lot?.batchCode ?? ''
    produced.value = data.lot?.producedOn ?? ''
    expiry.value = data.lot?.expiresOn ?? ''
    purpose.value = data.purpose ?? ''
    quantity.value = typeof data.quantity === 'number' ? String(Math.max(1, data.quantity)) : data.quantity.amount
  } catch (cause) { if (active && !expired(cause)) error.value = 'Stock details could not be loaded.' }
  finally { if (active) busy.value = false }
}
async function save(body: Body) {
  const original = state.value
  if (!original || !eligible.value || busy.value || blocked.value) return
  busy.value = true
  error.value = ''
  try {
    const inventory = props.inventory
    const result = isCandidate(inventory)
      ? body.action !== 'allocate' ? await inventory.updateStockDetails(props.placementId, body, original.version)
        : typeof body.quantity !== 'number' ? await inventory.updateStockDetails(props.placementId, { ...body, quantity: body.quantity }, original.version) : null
      : body.action !== 'allocate' ? await inventory.updateStockDetails(props.placementId, body, original.version)
        : typeof body.quantity === 'number' ? await inventory.updateStockDetails(props.placementId, { ...body, quantity: body.quantity }, original.version) : null
    if (!result) throw new Error('Quantity contract changed')
    const { data } = result
    if (!active) return
    const split = body.action === 'allocate' && (typeof body.quantity === 'number' && typeof original.quantity === 'number'
      ? body.quantity < original.quantity
      : typeof body.quantity !== 'number' && typeof original.quantity !== 'number' && compareQuantities(body.quantity, original.quantity) < 0)
    if (data.itemId !== props.itemId || (split ? data.placementId === original.placementId || data.version !== 1 :
      data.placementId !== original.placementId || data.version !== original.version + 1) ||
      !sameQuantity(data.quantity, body.action === 'allocate' ? body.quantity : original.quantity) ||
      (body.action === 'allocate' && (data.purpose !== body.purpose || (data.lot?.id ?? null) !== (original.lot?.id ?? null)))) throw new Error('Unexpected saved stock')
    emit('saved', data.placementId)
  } catch (cause) {
    if (!active || expired(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === undefined || status >= 500 || [404, 409, 412, 428].includes(status)) {
      blocked.value = true
      error.value = 'Save could not be confirmed or stock changed. Review current stock before retrying.'
    } else error.value = 'Unable to save. Check the fields and your permission.'
  } finally { if (active) busy.value = false }
}
function saveLot() {
  if (!state.value || state.value.assetId || dirtyPurpose.value) return
  if (produced.value && expiry.value && expiry.value < produced.value) { error.value = 'Expiry cannot precede production.'; return }
  const facts = { batchCode: batch.value.trim() || null, producedOn: produced.value || null, expiresOn: expiry.value || null }
  void save(state.value.lot ? { action: 'editLot', lotVersion: state.value.lot.version, ...facts } : { action: 'createLot', ...facts })
}
function allocate() {
  if (!state.value || dirtyLot.value || !dirtyPurpose.value) return
  if (candidate.value) {
    const amount = exactAllocation.value
    if (!amount || !exactMax.value) { error.value = 'Select an available exact quantity.'; return }
    if (state.value.assetId && !sameQuantity(amount, exactMax.value)) { error.value = 'An individual asset cannot be split.'; return }
    void save({ action: 'allocate', quantity: amount, purpose: purpose.value || null })
    return
  }
  const count = Number(quantity.value)
  if (!/^[0-9]+$/.test(quantity.value) || !Number.isInteger(count) || count < 1 || count > legacyMax.value) {
    error.value = 'Select an available whole quantity.'; return
  }
  void save({ action: 'allocate', quantity: count, purpose: purpose.value || null })
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false })
</script>
<template>
  <LocalModal :title="'Batch &amp; intended use — ' + itemName" :close-blocked="busy || blocked" @close="emit('cancel')">
    <section class="local-container-form">
      <p v-if="busy && !state" role="status">Loading stock details…</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <button v-if="!state && !busy" type="button" class="small-action" @click="load">Retry</button>
      <template v-if="state">
        <p>{{ quantityText(state.quantity) }} recorded here. A batch and intended use do not add or remove stock.</p>
        <form v-if="!state.assetId" aria-label="Batch details" @submit.prevent="saveLot">
          <h3>{{ state.lot ? 'Correct shared batch' : 'Record batch' }}</h3>
          <p v-if="state.lot" class="subtle">Changes to these facts apply to every placement in this batch.</p>
          <fieldset :disabled="busy || blocked || !eligible || dirtyPurpose">
            <label for="stock-batch-code">Batch code (optional)</label>
            <input id="stock-batch-code" v-model="batch" maxlength="200" />
            <label for="stock-produced">Production date (optional)</label>
            <input id="stock-produced" type="date" v-model="produced" />
            <label for="stock-expiry">Expiry date (optional)</label>
            <input id="stock-expiry" type="date" v-model="expiry" />
          </fieldset>
          <button type="submit" class="local-primary" :disabled="busy || blocked || !eligible || dirtyPurpose || (!!state.lot && !dirtyLot)">Save batch</button>
        </form>
        <p v-else class="subtle">This unit has individual asset details. Batch association is unavailable for individually tracked assets in this version.</p>
        <form aria-label="Intended use" class="local-warranty-association" @submit.prevent="allocate">
          <h3>Intended use</h3>
          <fieldset :disabled="busy || blocked || !eligible || dirtyLot">
            <LocalChoiceButtons v-model="purpose" label="Intended use" :options="[{ value: '', label: 'Unassigned' }, { value: 'household', label: 'Household use' }, { value: 'sale', label: 'For sale' }]" />
            <template v-if="candidate">
              <LocalChoiceButtons v-if="unitOptions.length > 1" label="Entry unit" :model-value="unit" :options="unitOptions"
                :disabled="busy || blocked || dirtyLot" @update:model-value="changeUnit" />
              <LocalQuantityInput id="stock-allocate-quantity" label="Quantity to allocate" v-model="quantity" :basis="basis" :unit="unit"
                :max="exactMax" :disabled="busy || blocked || dirtyLot || !eligible" />
              <p v-if="exactRemaining !== null && dirtyPurpose" class="subtle">Remaining in original allocation: {{ quantityText(exactRemaining) }}</p>
            </template>
            <template v-else>
              <label for="stock-allocate-quantity">Quantity to allocate</label>
              <LocalNumberStepper id="stock-allocate-quantity" label="allocation quantity" v-model="quantity" :max="legacyMax" :digits="2" />
            </template>
          </fieldset>
          <p class="subtle">Allocation changes intended use only. The same batch and physical location are retained. It is not a sale or consumption; move the selected stock separately if needed.</p>
          <button type="submit" class="local-primary" :disabled="busy || blocked || !eligible || dirtyLot || !dirtyPurpose">Save allocation</button>
        </form>
      </template>
      <button v-if="blocked" type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current stock</button>
      <button v-else type="button" class="small-action" :disabled="busy" @click="emit('cancel')">Cancel</button>
    </section>
  </LocalModal>
</template>
