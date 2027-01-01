<script setup lang="ts">
import SelectField from './ui/SelectField.vue'
import SuggestField from './ui/SuggestField.vue'
import { useStoreSuggestions } from '../stores/storeSuggestions'
import { durationText } from '../unitText'
import DateText from './ui/DateText.vue'
import LocalModal from './LocalModal.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import CurrencyPicker from './ui/CurrencyPicker.vue'
import LocalWarrantyPolicies from './LocalWarrantyPolicies.vue'
import LocalRecordPicker from './LocalRecordPicker.vue'
import LocalPageNav from './LocalPageNav.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useId } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import { isCandidate, eligibleAssetCount, countedOne, type InventoryClient } from '../packingQuantity'

const props = defineProps<{
  placementId: string
  itemName: string
  itemId?: string
  inventory: InventoryClient
  defaultWarrantyDuration?: number | null
  defaultWarrantyUnit?: LocalInventory['AssetPurchase']['warrantyUnit']
}>()
const emit = defineEmits<{ saved: []; review: []; cancel: []; expired: [] }>()
const storeSuggestions = useStoreSuggestions()
const suggestStores = computed(() => {
  const inventory = props.inventory
  return (query: string, signal: AbortSignal) => storeSuggestions.suggest(inventory, query, signal)
})
type Policy = LocalInventory['WarrantyPolicy']
type SavedPolicy = LocalInventory['PurchaseWarrantyPolicy']
type WarrantyState = LocalInventory['PurchaseWarrantyState']
const state = shallowRef<WarrantyState | null>(null)
const purchaseDate = ref('')
const amount = ref('')
const householdCurrency = ref('CAD')
const currency = ref('CAD')
const store = ref('')
const duration = ref('')
type WarrantyUnit = 'days' | 'months' | 'years'
type Tab = 'purchase' | 'warranty'
const unit = ref<WarrantyUnit>('years')
const typePrefilled = ref(false)
const warrantyTouched = ref(false)
let warrantySavedInSession = false
const tab = ref<Tab>('purchase')
const tabId = useId()
const pending = ref(false)
const purchaseTab = ref<HTMLButtonElement | null>(null)
const warrantyTab = ref<HTMLButtonElement | null>(null)
const amountError = computed(validateAmount)
const warrantyError = computed(() => {
  const term = duration.value.trim()
  return term && (!/^[1-9][0-9]{0,4}$/.test(term) || Number(term) > 10000)
    ? 'Enter a warranty length from 1 to 10,000.' : ''
})
const dateInput = ref<HTMLInputElement | null>(null)
const badDateInput = ref(false)
const dateError = computed(() => badDateInput.value || (purchaseDate.value && !/^[1-9][0-9]{3}-[0-9]{2}-[0-9]{2}$/.test(purchaseDate.value))
  ? 'Enter a valid purchase date.' : '')
const storeError = computed(() => store.value.trim().length > 200 || store.value.includes('\0') ? 'Enter a store name of up to 200 characters.' : '')
const purchaseHasErrors = computed(() => !!(dateError.value || amountError.value || storeError.value))
const estimateInfo = ref(false)
const currencyFormat = computed(() => new Intl.NumberFormat('en-CA', { style: 'currency', currency: currency.value }))
const minorUnits = computed(() => currencyFormat.value.resolvedOptions().maximumFractionDigits ?? 2)
const currencySymbol = computed(() => currencyFormat.value.formatToParts(0).find(part => part.type === 'currency')?.value ?? currency.value)
function displayAmount(saved: string, code: string) {
  const digits = new Intl.NumberFormat('en-CA', { style: 'currency', currency: code }).resolvedOptions().maximumFractionDigits ?? 2
  // Stored decimals can have up to four places. Trim only redundant zeros
  // outside the currency's minor units; never round a historical amount.
  const [whole, fraction = ''] = saved.split('.')
  let shortened = fraction
  while (shortened.length > digits && shortened.endsWith('0')) shortened = shortened.slice(0, -1)
  return shortened ? whole + '.' + shortened : whole
}
function currentAmount() {
  const saved = state.value?.purchase
  if (saved?.amount != null && currency.value === saved.currency &&
      amount.value.trim() === displayAmount(saved.amount, saved.currency)) return saved.amount
  return amount.value.trim()
}
function validateAmount() {
  const exact = amount.value.trim()
  if (!exact) return ''
  const saved = state.value?.purchase
  if (saved?.amount != null && currency.value === saved.currency &&
      exact === displayAmount(saved.amount, saved.currency)) return ''
  const match = /^(0|[1-9][0-9]{0,11})(?:\.([0-9]+))?$/.exec(exact)
  if (!match || (match[2]?.length ?? 0) > minorUnits.value)
    return minorUnits.value === 0 ? 'Enter a whole amount.' : 'Enter an amount with up to ' + minorUnits.value + ' decimal places.'
  return ''
}
function changeDate(event: Event) {
  const input = event.target as HTMLInputElement
  purchaseDate.value = input.value
  badDateInput.value = !input.validity.valid
}
function changeAmount(event: Event) {
  amount.value = (event.target as HTMLInputElement).value
}
function chooseCurrency(code: string) {
  currency.value = code
}
function changeDuration(value: string) {
  duration.value = value
  warrantyTouched.value = true
}
function changeUnit(event: Event) {
  unit.value = (event.target as HTMLSelectElement).value as WarrantyUnit
  warrantyTouched.value = true
}
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const wrote = ref(false)
const notice = ref('')

const purchaseChanged = computed(() => {
  const saved = state.value?.purchase
  return purchaseDate.value !== (saved?.purchaseDate ?? '') ||
    currentAmount() !== (saved?.amount ?? '') ||
    (!!amount.value.trim() && currency.value !== saved?.currency) ||
    store.value.trim() !== (saved?.store ?? '')
})
const warrantyChanged = computed(() => {
  const saved = state.value?.purchase
  if (typePrefilled.value) {
    return warrantyTouched.value && (duration.value.trim() !== String(props.defaultWarrantyDuration) ||
      (!!duration.value.trim() && unit.value !== props.defaultWarrantyUnit))
  }
  return duration.value.trim() !== (saved?.warrantyDuration == null ? '' : String(saved.warrantyDuration)) ||
    (!!duration.value.trim() && unit.value !== saved?.warrantyUnit)
})
const warrantyNeedsSave = computed(() => warrantyChanged.value || (typePrefilled.value && !!duration.value))
const policyPicker = ref<InstanceType<typeof LocalRecordPicker> | null>(null)
const policyQuery = ref('')
const saveButton = ref<HTMLButtonElement | null>(null)
const form = ref<HTMLFormElement | null>(null)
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
  const extension = row.mode === 'double' ? 'Double manufacturer warranty' : 'Add ' + durationText(row.fixedDuration, row.fixedUnit)
  return extension + (row.capBasis ? ' · Maximum ' + durationText(row.capDuration, row.capUnit) + ' ' + row.capBasis : ' · No cap recorded')
}
const policyOptions = computed(() => (policyPage.value?.data ?? []).map(row => ({
  id: row.id, label: row.name, detail: policyTerms(row) + ' · v' + row.version,
})))
const policyDirty = computed(() => clearing.value || policyChoice.value !== null)
const policyDisabled = computed(() => busy.value || blocked.value || creatingPolicy.value || !state.value || tab.value !== 'warranty')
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
  void nextTick(() => saveButton.value?.focus())
}
function closeCreatePolicy() {
  creatingPolicy.value = false
  policyChoice.value = null
  void searchPolicies()
  void nextTick(() => policyPicker.value?.focus())
}
function clearPolicy() {
  if (policyDisabled.value || !state.value?.policy) return
  resetPolicyDraft()
  clearing.value = true
  void nextTick(() => saveButton.value?.focus())
}

function finishClose() {
  if (wrote.value) emit('saved')
  else emit('cancel')
}
const dirty = computed(() => purchaseChanged.value || warrantyChanged.value || policyDirty.value || purchaseHasErrors.value || !!warrantyError.value)
function close() {
  if (busy.value || blocked.value || creatingPolicy.value || pending.value) return
  if (dirty.value) pending.value = true
  else finishClose()
}
function focusTab() {
  void nextTick(() => (tab.value === 'purchase' ? purchaseTab.value : warrantyTab.value)?.focus())
}
function switchTab(target: Tab) {
  if (target === tab.value || busy.value || blocked.value || creatingPolicy.value || pending.value) return
  activateTab(target)
  focusTab()
}
function activateTab(target: Tab) {
  policyPicker.value?.close()
  invalidatePolicySearch()
  estimateInfo.value = false
  tab.value = target
  if (target === 'warranty' && !policyPage.value && !policyDirty.value) void searchPolicies()
}
function tabKey(event: KeyboardEvent) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
  event.preventDefault()
  switchTab(event.key === 'Home' ? 'purchase' : event.key === 'End' ? 'warranty' : tab.value === 'purchase' ? 'warranty' : 'purchase')
}
function keepEditing() {
  pending.value = false
  focusTab()
}
function discard() {
  pending.value = false
  finishClose()
}
function accept(row: WarrantyState, preservePolicyDraft = false) {
  if (row.placementId !== props.placementId) throw new Error('Unexpected placement')
  state.value = row
  const purchase = row.purchase
  purchaseDate.value = purchase?.purchaseDate ?? ''
  currency.value = purchase?.amount != null && purchase.currency ? purchase.currency : householdCurrency.value
  amount.value = purchase?.amount != null && purchase.currency ? displayAmount(purchase.amount, purchase.currency) : ''
  store.value = purchase?.store ?? ''
  const defaultDuration = props.defaultWarrantyDuration
  const defaultUnit = props.defaultWarrantyUnit
  typePrefilled.value = !warrantySavedInSession && purchase?.warrantyDuration == null && defaultDuration != null && !!defaultUnit
  warrantyTouched.value = false
  duration.value = purchase?.warrantyDuration != null ? String(purchase.warrantyDuration) : typePrefilled.value ? String(defaultDuration) : ''
  unit.value = purchase?.warrantyUnit ?? (typePrefilled.value && defaultUnit ? defaultUnit : 'years')
  badDateInput.value = false
  if (!preservePolicyDraft) resetPolicyDraft()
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
// Only display the server's authorized saved estimate; do not invent
// coverage for an unsaved date or duration.
const savedEstimate = computed(() => state.value?.purchase?.estimatedManufacturerExpiry ?? null)
const coverageInputsChanged = computed(() => !!dateError.value || warrantyNeedsSave.value || purchaseDate.value !== (state.value?.purchase?.purchaseDate ?? ''))
const coverage = computed(() => !coverageInputsChanged.value ? savedEstimate.value : null)
const coverageHint = computed(() => purchaseDate.value && duration.value.trim() && coverageInputsChanged.value
  ? 'Save to see when coverage ends.' : 'Add a purchase date and warranty length to see when coverage ends.')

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
    try {
      const settings = await inventory.householdSettings()
      if (!active) return
      const code = settings.data.defaultCurrency
      if (/^[A-Z]{3}$/.test(code)) householdCurrency.value = code
    } catch {
      // The default is a convenience, not a prerequisite for a purchase.
      householdCurrency.value = 'CAD'
    }
    if (!active) return
    accept(result.data)
  } catch (cause) {
    if (active && !expired(cause)) error.value = 'Purchase details could not be loaded.'
  } finally {
    if (active) busy.value = false
  }
}
async function focusInvalid(target: Tab, id: string) {
  if (tab.value !== target) activateTab(target)
  await nextTick()
  form.value?.querySelector<HTMLElement>('#' + id)?.focus()
}
async function save() {
  const original = state.value
  if (!original || busy.value || blocked.value || creatingPolicy.value || pending.value) return
  // Native validation cannot focus controls in a hidden panel. Validate
  // both panels in form order, reveal the first invalid field and focus it.
  if (dateError.value || (dateInput.value && !dateInput.value.validity.valid)) {
    badDateInput.value = true
    await focusInvalid('purchase', 'purchase-date')
    return
  }
  if (amountError.value) { await focusInvalid('purchase', 'purchase-amount'); return }
  if (storeError.value) { await focusInvalid('purchase', 'purchase-store'); return }
  if (warrantyError.value) { await focusInvalid('warranty', 'warranty-duration'); return }

  const selection = clearing.value ? null : policyChoice.value
    ? { policyId: policyChoice.value.id, policyVersion: policyChoice.value.version } : undefined
  // The policy endpoint requires an existing purchase. A deliberate
  // selection for a new purchase creates that purchase first.
  const saveFacts = purchaseChanged.value || warrantyNeedsSave.value || (!original.purchase && selection !== undefined)
  if (!saveFacts && selection === undefined) return
  const exactAmount = currentAmount()
  const term = duration.value.trim()
  const body: LocalInventory['SetAssetPurchase'] = {
    purchaseDate: purchaseDate.value || null, amount: exactAmount || null,
    currency: exactAmount ? currency.value : null, store: store.value.trim() || null,
    warrantyDuration: term ? Number(term) : null, warrantyUnit: term ? unit.value : null,
  }

  busy.value = true
  error.value = ''
  notice.value = ''
  invalidatePolicySearch()
  let confirmedFacts = false
  try {
    let current = original
    if (saveFacts) {
      const result = await props.inventory.setAssetPurchase(props.placementId, body, current.version)
      if (!active) return
      const saved = result.data
      if (saved.placementId !== props.placementId || saved.version !== current.version + 1 || !saved.purchase || !saved.assetId ||
          (current.assetId && saved.assetId !== current.assetId) ||
          (current.purchase && saved.purchase.id !== current.purchase.id)) throw new Error('Unexpected saved purchase')
      wrote.value = true
      // Keep the existing authoritative readback and version check before
      // associating a policy. These are separate, non-atomic writes.
      const updated = await props.inventory.purchaseWarranty(props.placementId)
      if (!active) return
      if (updated.data.version !== saved.version || updated.data.assetId !== saved.assetId ||
          updated.data.purchase?.id !== saved.purchase.id) throw new Error('Purchase changed after saving')
      warrantySavedInSession = true
      current = updated.data
      accept(current, selection !== undefined)
      confirmedFacts = true
    }
    if (selection !== undefined) {
      if (!current.purchase) throw new Error('Missing purchase')
      const result = await props.inventory.setPurchaseWarranty(props.placementId, { policy: selection }, current.version)
      if (!active) return
      const row = result.data
      if (row.placementId !== props.placementId || row.version !== current.version + 1 ||
          row.assetId !== current.assetId || row.purchase?.id !== current.purchase.id ||
          (selection ? row.policy?.id !== selection.policyId || row.policy.version !== selection.policyVersion : row.policy !== null)) {
        throw new Error('Unexpected association')
      }
      wrote.value = true
      accept(row)
    }
    notice.value = 'Saved.'
  } catch (cause) {
    failedSave(cause)
    if (active && confirmedFacts) error.value = 'Purchase and manufacturer warranty saved. ' + error.value
  } finally {
    if (active) {
      busy.value = false
      if (!blocked.value && tab.value === 'warranty') void searchPolicies()
    }
  }
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false; invalidatePolicySearch() })
</script>

<template>
  <LocalModal class="purchase-warranty-dialog" title="Purchase &amp; warranty" :close-blocked="busy || blocked || creatingPolicy" close-on-backdrop @close="close">
    <section class="detail local-container-form purchase-overlay">
      <p class="purchase-subtitle">{{ itemName }}</p>
      <p v-if="busy && !state" role="status">Loading…</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-if="notice && !error" role="status">{{ notice }}</p>
      <button v-if="!state && !busy && !blocked" type="button" class="small-action" @click="load">Retry</button>
      <template v-if="state">
        <div class="purchase-tabs" role="tablist" aria-label="Purchase and warranty" @keydown="tabKey">
          <button :id="tabId + '-purchase'" ref="purchaseTab" type="button" role="tab"
            :aria-selected="tab === 'purchase'" :aria-controls="tabId + '-purchase-panel'" :tabindex="tab === 'purchase' ? 0 : -1"
            :aria-label="purchaseHasErrors ? 'Purchase, has errors' : undefined"
            :disabled="busy || blocked || creatingPolicy" @click="switchTab('purchase')">Purchase<span v-if="purchaseHasErrors" class="purchase-tab-error" aria-hidden="true" /></button>
          <button :id="tabId + '-warranty'" ref="warrantyTab" type="button" role="tab"
            :aria-selected="tab === 'warranty'" :aria-controls="tabId + '-warranty-panel'" :tabindex="tab === 'warranty' ? 0 : -1"
            :aria-label="warrantyError ? 'Warranty, has errors' : undefined"
            :disabled="busy || blocked || creatingPolicy" @click="switchTab('warranty')">Warranty<span v-if="warrantyError" class="purchase-tab-error" aria-hidden="true" /></button>
        </div>
        <form ref="form" aria-label="Purchase and warranty" novalidate @submit.prevent="save">
          <div v-show="tab === 'purchase'" :id="tabId + '-purchase-panel'" role="tabpanel" :aria-labelledby="tabId + '-purchase'">
            <fieldset :disabled="busy || blocked || creatingPolicy">
              <div class="purchase-field">
                <label for="purchase-date">Purchase date</label>
                <input id="purchase-date" ref="dateInput" type="date" class="purchase-date" :value="purchaseDate" min="1000-01-01" max="9999-12-31"
                  :aria-invalid="!!dateError" :aria-describedby="dateError ? 'purchase-date-error' : undefined" @input="changeDate" />
                <p v-if="dateError" id="purchase-date-error" class="purchase-field-error" role="alert">{{ dateError }}</p>
              </div>
              <div class="purchase-money-row">
                <div class="purchase-field">
                  <label for="purchase-amount">Unit purchase price</label>
                  <div class="purchase-money-field">
                    <span aria-hidden="true">{{ currencySymbol }}</span>
                    <input id="purchase-amount" :value="amount" inputmode="decimal" maxlength="17"
                      :aria-invalid="!!amountError" :aria-describedby="amountError ? 'purchase-amount-error' : undefined"
                      @input="changeAmount" />
                  </div>
                  <p v-if="amountError" id="purchase-amount-error" class="purchase-field-error" role="alert">{{ amountError }}</p>
                </div>
                <CurrencyPicker id="purchase-currency" :model-value="currency" :default-currency="householdCurrency"
                  :active="tab === 'purchase'" @update:model-value="chooseCurrency" />
              </div>
              <div class="purchase-field">
                <label for="purchase-store">Store</label>
                <SuggestField id="purchase-store" maxlength="200" v-model="store" :suggest="suggestStores" :active="tab === 'purchase'" :disabled="busy || blocked || creatingPolicy" :aria-invalid="!!storeError" :aria-describedby="storeError ? 'purchase-store-error purchase-store-hints' : 'purchase-store-hints'" />
                <p v-if="storeError" id="purchase-store-error" class="purchase-field-error" role="alert">{{ storeError }}</p>
                <div id="purchase-store-hints" class="subtle purchase-hints">
                  <p>Saved for this one item.</p>
                  <p>Don't enter card numbers.</p>
                </div>
              </div>
            </fieldset>
          </div>
          <div v-show="tab === 'warranty'" :id="tabId + '-warranty-panel'" role="tabpanel" :aria-labelledby="tabId + '-warranty'">
            <fieldset :disabled="busy || blocked || creatingPolicy">
              <div class="purchase-field">
                <label for="warranty-duration">Manufacturer warranty</label>
                <div class="purchase-warranty-row">
                  <LocalNumberStepper id="warranty-duration" :model-value="duration" label="manufacturer warranty"
                    :max="10000" :digits="2" optional :invalid="!!warrantyError" :described-by="warrantyError ? 'warranty-duration-error' : undefined" @update:model-value="changeDuration" />
                  <SelectField id="warranty-unit" aria-label="Warranty unit" :value="unit" @change="changeUnit">
                    <option value="days">Days</option>
                    <option value="months">Months</option>
                    <option value="years">Years</option>
                  </SelectField>
                </div>
                <p v-if="typePrefilled && !warrantyTouched" class="subtle">From the item type</p>
                <p v-if="warrantyError" id="warranty-duration-error" class="purchase-field-error" role="alert">{{ warrantyError }}</p>
              </div>
              <div class="purchase-coverage" aria-label="Manufacturer warranty estimate">
                <p v-if="coverage">Covered until <DateText :value="coverage" absolute /> · manufacturer</p>
                <p v-else class="subtle">{{ coverageHint }}</p>
                <button type="button" class="small-action purchase-info" aria-label="About the coverage estimate"
                  :aria-expanded="estimateInfo" :aria-controls="tabId + '-estimate-info'" @click="estimateInfo = !estimateInfo">ⓘ</button>
              </div>
              <p v-show="estimateInfo" :id="tabId + '-estimate-info'" class="subtle purchase-estimate-tip" role="tooltip">Calendar estimates from the purchase date, not verified coverage.</p>
            </fieldset>
            <section class="local-warranty-association purchase-policy" aria-label="Extended warranty">
            <h3>Extended warranty</h3>
            <template v-if="state.policy">
              <p><strong>{{ state.policy.name }}</strong> · Saved version {{ state.policy.version }}</p>
              <p class="subtle">{{ policyTerms(state.policy) }}</p>
              <p v-if="state.policy.version !== state.policy.currentVersion" class="subtle">Current policy version: {{ state.policy.currentVersion }}. Recorded terms unchanged.</p>
            </template>
            <p v-else class="subtle">None</p>
            <p v-if="state.estimatedExtendedExpiry && !coverageInputsChanged && !policyDirty" class="subtle">
              Estimated extension ends <DateText :value="state.estimatedExtendedExpiry" absolute />
            </p>
              <LocalRecordPicker id="purchase-policy" ref="policyPicker" label="Extension policy" :query="policyQuery"
                :selected-id="policyChoice?.id" :options="policyOptions" :loading="policyLoading" :disabled="policyDisabled"
                placeholder="Search policies" @query="changedPolicy" @choose="choosePolicy" @search="searchPolicies()">
                <template #results>
                  <p v-if="policyError" role="alert">{{ policyError }} <button type="button" class="small-action" @click="searchPolicies(lastPage, submitted)">Retry</button></p>
                  <template v-else-if="!policyLoading">
                    <p v-if="!policyOptions.length && !policyQuery.trim()" class="subtle">No matching policies.</p>
                    <LocalPageNav v-if="policyPage" :meta="policyPage.meta" label="Policy matches" @page="searchPolicies($event, submitted)" />
                    <button v-if="submitted || !policyPage" type="button" class="small-action" aria-label="Browse all policies" @click="browsePolicies">Browse</button>
                    <button type="button" class="small-action" aria-label="Create policy" @click="openCreatePolicy">Create</button>
                  </template>
                </template>
              </LocalRecordPicker>
              <p v-if="policyChoice"><strong>Selected:</strong> {{ policyChoice.name }} · {{ policyTerms(policyChoice) }} · v{{ policyChoice.version }}</p>
              <p v-if="clearing">Saving removes the extended warranty.</p>
              <p v-else-if="policyChoice && state.policy" class="subtle">Saving replaces the historical policy terms with the selected version.</p>
              <div class="local-form-actions purchase-policy-actions">
                <button v-if="state.policy && !clearing" type="button" class="small-action" aria-label="Clear policy" :disabled="policyDisabled" @click="clearPolicy">Clear</button>
                <button v-if="policyDirty" type="button" class="small-action" aria-label="Cancel policy change" :disabled="policyDisabled" @click="browsePolicies">Cancel</button>
              </div>
            </section>
          </div>
          <button v-if="!blocked" ref="saveButton" type="submit" class="local-primary purchase-save"
            :disabled="busy || creatingPolicy || (!dirty && !warrantyNeedsSave)">{{ busy ? 'Saving…' : 'Save' }}</button>
        </form>
      </template>
      <button v-if="blocked" type="button" class="small-action purchase-close" :disabled="busy" @click="emit('review')">Review current stock</button>
      <button v-else type="button" class="small-action purchase-close" :disabled="busy || creatingPolicy" @click="close">{{ wrote ? 'Done' : 'Cancel' }}</button>
      <LocalModal v-if="pending" class="purchase-warranty-dialog" title="Unsaved changes" @close="keepEditing">
        <p>Keep editing or discard your changes?</p>
        <div class="purchase-prompt-actions">
          <button type="button" class="small-action" @click="keepEditing">Keep editing</button>
          <button type="button" class="local-primary" @click="discard">Discard</button>
        </div>
      </LocalModal>
    </section>
  </LocalModal>
  <LocalWarrantyPolicies v-if="creatingPolicy" contextual :initial-name="policyChoice ? '' : policyQuery.trim()"
    :route="{ kind: 'warranty-policy', groupId: inventory.groupId, operation: 'new' }" :inventory="inventory"
    @created="createdPolicy" @navigate="closeCreatePolicy" @expired="emit('expired')" />
</template>

<style scoped>
.purchase-warranty-dialog > :deep(header > button) { min-width: 44px; min-height: 44px; flex: none; font-size: 22px; }
.purchase-overlay { display: grid; gap: 12px; }
.purchase-overlay p { margin: 0; }
.purchase-subtitle { color: var(--muted); font-size: 1rem; overflow-wrap: anywhere; }
.purchase-tabs { display: flex; border-bottom: 1px solid var(--line); }
.purchase-tabs button { flex: 1; min-width: 0; min-height: 44px; padding: 10px; font: inherit; font-weight: 650; color: var(--muted); background: transparent; border: 0; border-bottom: 3px solid transparent; cursor: pointer; }
.purchase-tabs button[aria-selected="true"] { color: var(--forest); border-bottom-color: var(--forest); }
.purchase-tab-error { display: inline-block; width: 8px; height: 8px; margin-left: 6px; border-radius: 50%; background: var(--color-danger); }
.purchase-tabs button:focus-visible { outline: 3px solid var(--forest); outline-offset: -3px; }
.purchase-overlay fieldset { margin: 16px 0; gap: 18px; }
.purchase-field { display: grid; gap: 6px; min-width: 0; }
.purchase-field input { box-sizing: border-box; min-height: 44px; }
.purchase-field .purchase-date { width: min(100%, 200px); }
.purchase-money-row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(100px, 128px); column-gap: 12px; row-gap: 6px; max-width: 420px; align-items: start; }
/* Share the label and control rows even if a label wraps on a phone. */
.purchase-money-row > .purchase-field, .purchase-money-row :deep(.currency-field) { display: contents; }
.purchase-money-row label[for="purchase-amount"] { grid-area: 1 / 1; }
.purchase-money-field { grid-area: 2 / 1; }
.purchase-money-row :deep(label[for="purchase-currency"]) { grid-area: 1 / 2; }
.purchase-money-row :deep(#purchase-currency) { grid-area: 2 / 2; }
.purchase-money-row > .purchase-field-error, .purchase-money-row #purchase-amount-error { grid-area: 3 / 1; }
.purchase-money-row :deep(.currency-search) { grid-column: 1 / -1; }
.purchase-money-field { display: flex; align-items: center; gap: 8px; border: 1px solid var(--line); border-radius: 8px; padding-left: 12px; background: var(--surface); }
.purchase-money-field span { flex-shrink: 0; color: var(--muted); }
.purchase-money-field input { height: 42px; min-height: 42px; padding-block: 8px; padding-left: 0; border: 0; background: transparent; font-variant-numeric: tabular-nums; }
.purchase-money-field:focus-within { outline: 3px solid var(--forest); outline-offset: 3px; }
.purchase-money-field input:focus-visible { outline: none; }
.purchase-money-field:has([aria-invalid="true"]) { border-color: var(--color-danger, #a32626); }
.purchase-field :deep(input[aria-invalid="true"]) { border-color: var(--color-danger); }
.purchase-field-error { color: var(--color-danger, #a32626); font-size: .875rem; }
.purchase-hints { display: grid; gap: 4px; }
.purchase-warranty-row { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
.purchase-warranty-row :deep(.select-field) { width: auto; min-width: 110px; }
.purchase-coverage { display: flex; align-items: center; gap: 8px; }
.purchase-coverage p { flex: 1; font-size: .875rem; }
.purchase-info { flex: none; min-width: 44px; min-height: 44px; font-size: 20px; }
.purchase-save { width: 100%; min-height: 44px; position: sticky; bottom: 0; z-index: 1; }
.purchase-estimate-tip { font-size: .875rem; }
.purchase-policy { gap: 8px; margin-bottom: 0; }
.purchase-policy h3 { font-size: 14px; font-weight: 650; }
.purchase-policy :deep(.local-record-picker button), .purchase-policy-actions button { min-height: 44px; }
.purchase-policy-actions { margin-top: 4px; gap: 8px; }
.purchase-close { min-height: 44px; }
.purchase-prompt-actions { display: flex; flex-wrap: wrap; gap: 10px; justify-content: flex-end; margin-top: 16px; }
.purchase-prompt-actions button { min-height: 44px; }
</style>
