<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import LocalModal from './LocalModal.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

type State = LocalInventory['StockDetailsState']
const props = defineProps<{ placementId: string; itemId: string; itemName: string; inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']> }>()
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
const eligible = computed(() => !!state.value && state.value.quantity > 0)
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
    state.value = data
    batch.value = data.lot?.batchCode ?? ''
    produced.value = data.lot?.producedOn ?? ''
    expiry.value = data.lot?.expiresOn ?? ''
    purpose.value = data.purpose ?? ''
    quantity.value = String(Math.max(1, data.quantity))
  } catch (cause) { if (active && !expired(cause)) error.value = 'Stock details could not be loaded.' }
  finally { if (active) busy.value = false }
}
async function save(body: LocalInventory['SetStockDetails']) {
  const original = state.value
  if (!original || !eligible.value || busy.value || blocked.value) return
  busy.value = true
  error.value = ''
  try {
    const { data } = await props.inventory.updateStockDetails(props.placementId, body, original.version)
    if (!active) return
    const split = body.action === 'allocate' && body.quantity < original.quantity
    if (data.itemId !== props.itemId || (split ? data.placementId === original.placementId || data.version !== 1 :
      data.placementId !== original.placementId || data.version !== original.version + 1) ||
      data.quantity !== (body.action === 'allocate' ? body.quantity : original.quantity) ||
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
  const count = Number(quantity.value)
  if (!/^[0-9]+$/.test(quantity.value) || !Number.isInteger(count) || count < 1 || count > state.value.quantity) {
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
        <p>{{ state.quantity }} recorded here. A batch and intended use do not add or remove stock.</p>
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
            <label for="stock-allocate-quantity">Quantity to allocate</label>
            <LocalNumberStepper id="stock-allocate-quantity" label="allocation quantity" v-model="quantity" :max="state.quantity" :digits="2" />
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
