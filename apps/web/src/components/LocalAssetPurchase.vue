<script setup lang="ts">
import LocalModal from './LocalModal.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import LocalWarrantyPolicies from './LocalWarrantyPolicies.vue'
import LocalRecordPicker from './LocalRecordPicker.vue'
import LocalPageNav from './LocalPageNav.vue'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import { isCandidate, eligibleAssetCount, countedOne, type InventoryClient } from '../packingQuantity'

const props = defineProps<{
  placementId: string
  itemName: string
  itemId?: string
  inventory: InventoryClient
}>()
const emit = defineEmits<{ saved: []; review: []; cancel: []; expired: [] }>()
type Policy = LocalInventory['WarrantyPolicy']
type SavedPolicy = LocalInventory['PurchaseWarrantyPolicy']
type WarrantyState = LocalInventory['PurchaseWarrantyState']
const state = shallowRef<WarrantyState | null>(null)
const purchaseDate = ref('')
const amount = ref('')
const currency = ref('')
const store = ref('')
const duration = ref('')
const unit = ref<'' | 'days' | 'months' | 'years'>('')
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const wrote = ref(false)
const notice = ref('')
const policyPicker = ref<InstanceType<typeof LocalRecordPicker> | null>(null)
const policyQuery = ref('')
const policyPage = shallowRef<LocalInventory['WarrantyPolicyPage'] | null>(null)
const policyChoice = shallowRef<Policy | null>(null)
const clearing = ref(false)
const policyLoading = ref(false)
const policyError = ref('')
const creatingPolicy = ref(false)
let active = true
let generation = 0
let timer: ReturnType<typeof setTimeout> | undefined
let submitted = ''
let lastPage = 1

function policyTerms(row: Policy | SavedPolicy) {
  const extension = row.mode === 'double' ? 'Double manufacturer warranty' : 'Add ' + row.fixedDuration + ' ' + row.fixedUnit
  return extension + (row.capBasis ? ' · Maximum ' + row.capDuration + ' ' + row.capUnit + ' ' + row.capBasis : ' · No cap recorded')
}
const policyOptions = computed(() => (policyPage.value?.data ?? []).map(row => ({
  id: row.id, label: row.name, detail: policyTerms(row) + ' · v' + row.version,
})))
const purchaseChanged = computed(() => {
  const saved = state.value?.purchase
  return warrantyChanged.value || amount.value.trim() !== (saved?.amount ?? '') ||
    currency.value.trim().toUpperCase() !== (saved?.currency ?? '') || store.value.trim() !== (saved?.store ?? '')
})
const policyDirty = computed(() => clearing.value || policyChoice.value !== null)
const policyDisabled = computed(() => busy.value || blocked.value || creatingPolicy.value || !state.value?.purchase || purchaseChanged.value)
function cancelTimer() {
  if (timer !== undefined) clearTimeout(timer)
  timer = undefined
}
function invalidatePolicySearch() {
  ++generation
  cancelTimer()
  policyLoading.value = false
}
function resetPolicyDraft() {
  invalidatePolicySearch()
  policyChoice.value = null
  clearing.value = false
  policyQuery.value = ''
  policyPage.value = null
  policyError.value = ''
  submitted = ''
  lastPage = 1
}
function choosePolicy(id: string) {
  if (policyDisabled.value || policyLoading.value) return
  const row = policyPage.value?.data.find(option => option.id === id)
  if (!row || row.groupId !== props.inventory.groupId) return
  selectPolicy(row)
}
function selectPolicy(row: Policy) {
  invalidatePolicySearch()
  policyChoice.value = row
  clearing.value = false
  policyQuery.value = row.name
  policyError.value = ''
  policyPicker.value?.close()
}
async function searchPolicies(number = 1, term = policyQuery.value.trim()) {
  if (!active || policyDisabled.value) return
  cancelTimer()
  const request = ++generation
  submitted = term
  lastPage = number
  policyLoading.value = true
  policyError.value = ''
  policyPage.value = null
  try {
    const result = await props.inventory.warrantyPolicies({ page: number, pageSize: 24, ...(term ? { q: term } : {}) })
    if (!active || request !== generation) return
    if (result.data.some(row => row.groupId !== props.inventory.groupId)) throw new Error('Unexpected household')
    policyPage.value = result
  } catch (cause) {
    if (active && request === generation && !expired(cause)) policyError.value = 'Warranty policies could not be loaded.'
  } finally {
    if (active && request === generation) policyLoading.value = false
  }
}
function changedPolicy(value: string) {
  if (policyDisabled.value) return
  resetPolicyDraft()
  policyQuery.value = value
  policyLoading.value = true
  timer = setTimeout(() => { void searchPolicies() }, 250)
}
function browsePolicies() {
  changedPolicy('')
  void searchPolicies()
}
function openCreatePolicy() {
  if (policyDisabled.value || policyLoading.value || policyError.value) return
  invalidatePolicySearch()
  policyPicker.value?.close()
  creatingPolicy.value = true
}
function createdPolicy(row: Policy) {
  if (!active || !creatingPolicy.value || row.groupId !== props.inventory.groupId) return
  creatingPolicy.value = false
  selectPolicy(row)
}
function closeCreatePolicy() {
  creatingPolicy.value = false
  policyChoice.value = null
  void searchPolicies()
}
function clearPolicy() {
  if (policyDisabled.value || !state.value?.policy) return
  resetPolicyDraft()
  clearing.value = true
}
function close() {
  if (busy.value || blocked.value || creatingPolicy.value) return
  if (wrote.value) emit('saved')
  else emit('cancel')
}
function accept(row: WarrantyState) {
  if (row.placementId !== props.placementId) throw new Error('Unexpected placement')
  state.value = row
  const purchase = row.purchase
  purchaseDate.value = purchase?.purchaseDate ?? ''
  amount.value = purchase?.amount ?? ''
  currency.value = purchase?.currency ?? ''
  store.value = purchase?.store ?? ''
  duration.value = purchase?.warrantyDuration == null ? '' : String(purchase.warrantyDuration)
  unit.value = purchase?.warrantyUnit ?? ''
  resetPolicyDraft()
}
function failedSave(cause: unknown) {
  if (!active || expired(cause)) return
  const status = cause instanceof LocalApiError ? cause.status : undefined
  if (status === undefined || status >= 500 || [404, 409, 412, 428].includes(status)) {
    blocked.value = true
    error.value = 'Save could not be confirmed or stock or policy changed. Review current stock before editing again.'
  } else {
    error.value = 'Unable to save. Check the fields and your permission.'
  }
}
async function savePolicy() {
  const original = state.value
  const choice = policyChoice.value
  if (!original?.purchase || policyDisabled.value || !policyDirty.value) return
  const selection = clearing.value ? null : choice ? { policyId: choice.id, policyVersion: choice.version } : undefined
  if (selection === undefined) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const result = await props.inventory.setPurchaseWarranty(props.placementId, { policy: selection }, original.version)
    if (!active) return
    const row = result.data
    if (row.placementId !== props.placementId || row.version !== original.version + 1 ||
        row.assetId !== original.assetId || row.purchase?.id !== original.purchase.id ||
        (selection ? row.policy?.id !== selection.policyId || row.policy.version !== selection.policyVersion : row.policy !== null)) {
      throw new Error('Unexpected association')
    }
    wrote.value = true
    accept(row)
    notice.value = selection ? 'Warranty policy saved.' : 'Warranty policy removed.'
  } catch (cause) { failedSave(cause) }
  finally { if (active) { busy.value = false; if (!blocked.value) void searchPolicies() } }
}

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
    const inventory = props.inventory
    // Purchase/warranty responses carry no quantity, so candidate eligibility
    // must be checked on the scoped stock record before reading purchase facts.
    const stock = isCandidate(inventory) ? (await inventory.stockDetails(props.placementId)).data : null
    if (!active) return
    if (isCandidate(inventory) && (!stock || !props.itemId || stock.itemId !== props.itemId ||
        stock.placementId !== props.placementId || stock.lot || !eligibleAssetCount(stock.quantity, true) ||
        !countedOne(stock.quantity))) {
      blocked.value = true
      error.value = 'Purchase details require exactly one counted unit without a batch. Review current stock.'
      return
    }
    const result = await inventory.purchaseWarranty(props.placementId)
    if (!active) return
    if (stock && (result.data.version !== stock.version || result.data.assetId !== stock.assetId))
      throw new Error('Stock changed before purchase details loaded')
    accept(result.data)
  } catch (cause) {
    if (active && !expired(cause)) error.value = 'Purchase details could not be loaded.'
  } finally {
    if (active) { busy.value = false; if (!blocked.value) void searchPolicies() }
  }
}
async function save() {
  const original = state.value
  if (!original || busy.value || blocked.value || creatingPolicy.value || policyDirty.value) return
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
    notice.value = ''
    const result = await props.inventory.setAssetPurchase(props.placementId, body, original.version)
    if (!active) return
    const saved = result.data
    if (saved.placementId !== props.placementId || saved.version !== original.version + 1 || !saved.purchase || !saved.assetId ||
        (original.assetId && saved.assetId !== original.assetId) ||
        (original.purchase && saved.purchase.id !== original.purchase.id)) throw new Error('Unexpected saved purchase')
    wrote.value = true
    // Confirm the authoritative estimate and snapshot together; never
    // pretend that the purchase save also selected an extension policy.
    const updated = await props.inventory.purchaseWarranty(props.placementId)
    if (!active) return
    if (updated.data.version !== saved.version || updated.data.assetId !== saved.assetId ||
        updated.data.purchase?.id !== saved.purchase.id) throw new Error('Purchase changed after saving')
    accept(updated.data)
    notice.value = 'Purchase details saved. You can now select an extension policy.'
  } catch (cause) { failedSave(cause) }
  finally { if (active) { busy.value = false; if (!blocked.value) void searchPolicies() } }
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false; invalidatePolicySearch() })
</script>

<template>
  <LocalModal :title="'Purchase &amp; warranty — ' + itemName" :close-blocked="busy || blocked || creatingPolicy" @close="close">
  <section class="detail local-container-form">
    <h2>Purchase &amp; warranty — {{ itemName }}</h2>
    <p class="subtle">For this individual unit, not the catalogue or every unit. Ordinary household information only; do not enter card numbers or payment credentials.</p>
    <p v-if="busy && !state" role="status">Loading purchase details…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="notice && !error" role="status">{{ notice }}</p>
    <button v-if="!state && !busy && !blocked" type="button" class="small-action" @click="load">Retry</button>
    <p v-if="state && !state.assetId" class="subtle">Saving purchase details will identify this unit individually without changing its quantity or location.</p>
    <form v-if="state" aria-label="Asset purchase and warranty" @submit.prevent="save">
      <fieldset :disabled="busy || blocked || creatingPolicy || policyDirty">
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
          <p v-if="warrantyChanged">Save the purchase details to calculate the updated estimate.</p>
          <p v-else-if="savedEstimate"><time :datetime="savedEstimate">{{ savedEstimate }}</time></p>
          <p v-else>Not calculable from recorded purchase date and warranty terms.</p>
          <p class="subtle">Assumes coverage starts on the purchase date. This is a calendar anniversary estimate, not verified coverage. Extended estimates are shown separately below. Actual start or expiry overrides are not included.</p>
        </section>
        <p class="subtle">Clear paired fields together.</p>
      </fieldset>
      <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy || creatingPolicy || policyDirty">{{ busy ? 'Saving…' : 'Save purchase details' }}</button>
    </form>
    <section v-if="state" class="local-warranty-association" aria-label="Extended warranty">
      <h3>Extended warranty</h3>
      <template v-if="state.policy">
        <p><strong>{{ state.policy.name }}</strong> · Saved version {{ state.policy.version }}</p>
        <p class="subtle">{{ policyTerms(state.policy) }}</p>
        <p v-if="state.policy.version !== state.policy.currentVersion" class="local-packing-status">The reusable policy has changed (current version {{ state.policy.currentVersion }}). This purchase keeps its recorded terms unless you explicitly replace them.</p>
      </template>
      <p v-else class="subtle">No extension policy selected.</p>
      <div class="local-packing-status">
        <strong>Estimated extended expiry</strong>
        <p v-if="warrantyChanged || policyDirty">Save the changed purchase details or policy to update the estimate.</p>
        <p v-else-if="state.estimatedExtendedExpiry"><time :datetime="state.estimatedExtendedExpiry">{{ state.estimatedExtendedExpiry }}</time></p>
        <p v-else>Not calculable from recorded purchase and selected terms.</p>
        <p class="subtle">Calendar estimate only, not verified coverage. Confirm that the selected terms apply to this purchase.</p>
      </div>
      <p v-if="!state.purchase || purchaseChanged" class="subtle">Save purchase details first to select a warranty policy.</p>
      <template v-else>
        <LocalRecordPicker id="purchase-policy" ref="policyPicker" label="Extension policy" :query="policyQuery"
          :selected-id="policyChoice?.id" :options="policyOptions" :loading="policyLoading" :disabled="policyDisabled"
          placeholder="Search or select a warranty policy" @query="changedPolicy" @choose="choosePolicy" @search="searchPolicies()">
          <template #results>
            <p v-if="policyError" role="alert">{{ policyError }} <button type="button" class="small-action" @click="searchPolicies(lastPage, submitted)">Retry</button></p>
            <template v-else-if="!policyLoading">
              <p v-if="!policyOptions.length" class="subtle">No matching policies.</p>
              <LocalPageNav v-if="policyPage" :meta="policyPage.meta" label="Policy matches" @page="searchPolicies($event, submitted)" />
              <button v-if="submitted || !policyPage" type="button" class="small-action" @click="browsePolicies">Browse all policies</button>
              <button type="button" class="small-action" @click="openCreatePolicy">+ New policy{{ policyQuery.trim() && !policyChoice ? ': ' + policyQuery.trim() : '' }}</button>
            </template>
          </template>
        </LocalRecordPicker>
        <p v-if="policyChoice"><strong>Selected:</strong> {{ policyChoice.name }} · {{ policyTerms(policyChoice) }} · v{{ policyChoice.version }}</p>
        <p v-if="clearing">Remove the recorded extension policy. Purchase facts remain unchanged.</p>
        <p v-else-if="policyChoice && state.policy" class="subtle">Saving replaces the historical policy terms with the selected version.</p>
        <div class="local-form-actions">
          <button v-if="state.policy && !clearing" type="button" class="small-action" :disabled="policyDisabled" @click="clearPolicy">Remove policy</button>
          <button v-if="policyDirty" type="button" class="small-action" :disabled="policyDisabled" @click="browsePolicies">Cancel policy change</button>
          <button type="button" class="local-primary" :disabled="policyDisabled || !policyDirty" @click="savePolicy">{{ clearing ? 'Confirm removal' : 'Save warranty policy' }}</button>
        </div>
      </template>
    </section>
    <button v-if="blocked" type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current stock</button>
    <button v-else type="button" class="small-action" :disabled="busy || creatingPolicy" @click="close">{{ wrote ? 'Done' : 'Cancel' }}</button>
  </section>
  </LocalModal>
  <LocalWarrantyPolicies v-if="creatingPolicy" contextual :initial-name="policyChoice ? '' : policyQuery.trim()"
    :route="{ kind: 'warranty-policy', groupId: inventory.groupId, operation: 'new' }" :inventory="inventory"
    @created="createdPolicy" @navigate="closeCreatePolicy" @expired="emit('expired')" />
</template>
