<script setup lang="ts">
import LocalModal from './LocalModal.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

const props = defineProps<{
  placementId: string
  itemName: string
  inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']>
}>()
const emit = defineEmits<{ saved: []; review: []; cancel: []; expired: [] }>()
const state = shallowRef<LocalInventory['AssetPurchaseState'] | null>(null)
const purchaseDate = ref('')
const amount = ref('')
const currency = ref('')
const store = ref('')
const duration = ref('')
const unit = ref<'' | 'days' | 'months' | 'years'>('')
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
let active = true

// Display only the authorized saved estimate; never recalculate in the browser.
const warrantyChanged = computed(() => {
  const saved = state.value?.purchase
  return purchaseDate.value !== (saved?.purchaseDate ?? '') ||
    duration.value.trim() !== (saved?.warrantyDuration == null ? '' : String(saved.warrantyDuration)) ||
    unit.value !== (saved?.warrantyUnit ?? '')
})
const savedEstimate = computed(() => state.value?.purchase?.estimatedManufacturerExpiry ?? null)

function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    emit('expired')
    return true
  }
  return false
}
async function load() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  state.value = null
  try {
    const result = await props.inventory.assetPurchase(props.placementId)
    if (!active) return
    if (result.data.placementId !== props.placementId) throw new Error('Unexpected placement')
    state.value = result.data
    const purchase = result.data.purchase
    purchaseDate.value = purchase?.purchaseDate ?? ''
    amount.value = purchase?.amount ?? ''
    currency.value = purchase?.currency ?? ''
    store.value = purchase?.store ?? ''
    duration.value = purchase?.warrantyDuration == null ? '' : String(purchase.warrantyDuration)
    unit.value = purchase?.warrantyUnit ?? ''
  } catch (cause) {
    if (active && !expired(cause)) error.value = 'Purchase details could not be loaded.'
  } finally {
    if (active) busy.value = false
  }
}
async function save() {
  const original = state.value
  if (!original || busy.value || blocked.value) return
  const exactAmount = amount.value.trim()
  const code = currency.value.trim().toUpperCase()
  const term = duration.value.trim()
  if (!!exactAmount !== !!code || (exactAmount && !/^(0|[1-9][0-9]{0,11})(\.[0-9]{1,4})?$/.test(exactAmount)) ||
      (code && !/^[A-Z]{3}$/.test(code))) {
    error.value = 'Enter an exact nonnegative amount and three-letter currency code together, or clear both.'
    return
  }
  if (!!term !== !!unit.value || (term && (!/^[1-9][0-9]{0,4}$/.test(term) || Number(term) > 10000))) {
    error.value = 'Enter a warranty duration between 1 and 10000 and its unit, or clear both.'
    return
  }
  const body: LocalInventory['SetAssetPurchase'] = {
    purchaseDate: purchaseDate.value || null, amount: exactAmount || null,
    currency: code || null, store: store.value.trim() || null,
    warrantyDuration: term ? Number(term) : null, warrantyUnit: unit.value || null,
  }
  busy.value = true
  error.value = ''
  try {
    await props.inventory.setAssetPurchase(props.placementId, body, original.version)
    if (active) emit('saved')
  } catch (cause) {
    if (!active || expired(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === undefined || status >= 500 || [404, 409, 412, 428].includes(status)) {
      blocked.value = true
      error.value = 'Save could not be confirmed or stock changed. Review current stock before editing again.'
    } else {
      error.value = 'Unable to save purchase details. Check the fields and your permission.'
    }
  } finally {
    if (active) busy.value = false
  }
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false })
</script>

<template>
  <LocalModal :title="'Purchase &amp; warranty — ' + itemName" :close-blocked="busy || blocked" @close="emit('cancel')">
  <section class="detail local-container-form">
    <h2>Purchase &amp; warranty — {{ itemName }}</h2>
    <p class="subtle">For this individual unit, not the catalogue or every unit. Ordinary household information only; do not enter card numbers or payment credentials.</p>
    <p v-if="busy && !state" role="status">Loading purchase details…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="!state && !busy" type="button" class="small-action" @click="load">Retry</button>
    <p v-if="state && !state.assetId" class="subtle">Saving purchase details will identify this unit individually without changing its quantity or location.</p>
    <form v-if="state" aria-label="Asset purchase and warranty" @submit.prevent="save">
      <fieldset :disabled="busy || blocked">
        <label for="purchase-date">Purchase date (optional)</label>
        <input id="purchase-date" type="date" v-model="purchaseDate" />
        <label for="purchase-amount">Total purchase amount for this unit (optional)</label>
        <input id="purchase-amount" class="local-exact-amount" inputmode="decimal" maxlength="17" v-model="amount" />
        <label for="purchase-currency">Currency code (e.g. CAD)</label>
        <input id="purchase-currency" class="local-currency-code" maxlength="3" autocapitalize="characters" autocomplete="off" v-model="currency" />
        <label for="purchase-store">Store (optional)</label>
        <input id="purchase-store" maxlength="200" v-model="store" />
        <label for="warranty-duration">Manufacturer warranty duration (optional)</label>
        <LocalNumberStepper id="warranty-duration" v-model="duration" label="manufacturer warranty duration" :max="10000" :digits="2" optional />
        <label>Warranty duration unit</label>
        <LocalChoiceButtons v-model="unit" label="Warranty duration unit" :options="[{ value: '', label: 'Not recorded' }, { value: 'days', label: 'Days' }, { value: 'months', label: 'Months' }, { value: 'years', label: 'Years' }]" />
        <section aria-label="Manufacturer warranty estimate" class="local-packing-status">
          <strong>Estimated manufacturer expiry</strong>
          <p v-if="warrantyChanged">Save the purchase details and reopen to calculate the updated estimate.</p>
          <p v-else-if="savedEstimate"><time :datetime="savedEstimate">{{ savedEstimate }}</time></p>
          <p v-else>Not calculable from recorded purchase date and warranty terms.</p>
          <p class="subtle">Assumes coverage starts on the purchase date. This is a calendar anniversary estimate, not verified coverage. Extended warranties and actual start or expiry overrides are not included.</p>
        </section>
        <p class="subtle">Clear paired fields together.</p>
      </fieldset>
      <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy">{{ busy ? 'Saving…' : 'Save purchase details' }}</button>
    </form>
    <button v-if="blocked" type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current stock</button>
    <button v-else type="button" class="small-action" :disabled="busy" @click="emit('cancel')">Cancel</button>
  </section>
  </LocalModal>
</template>
