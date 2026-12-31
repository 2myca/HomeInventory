<script setup lang="ts">
import DateText from './ui/DateText.vue'
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, assertPackingMatch, sameQuantity, positivePackingAmount, stockQuantitySuffix, type InventoryClient } from '../packingQuantity'
import type { StockViewRoute } from '../localRoutes'
import { isStoredBarcode } from '../productBarcode'
import { locationPath } from '../locationPath'
import { productionLinks, purposeLabel, stockPages, useFilterValues, useModuleStates, workspaceRouteEnabled } from '../workspaces'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalPageNav from './LocalPageNav.vue'
import LocalCodePicker from './LocalCodePicker.vue'
import LocalIcon from './LocalIcon.vue'

const props = defineProps<{ route: StockViewRoute; inventory: InventoryClient; locations: LocalInventory['Location'][] }>()
const emit = defineEmits<{ change: [StockViewRoute]; open: [string, string]; back: []; expired: []; production: ['recipes' | 'events']; producer: [string] }>()
const page = shallowRef<LocalInventory['StockViewPage'] | V2['StockViewPage'] | null>(null)
const q = ref('')
const cutoff = ref('')
const expiry = ref<'all' | 'before' | 'unknown'>('all')
const purpose = ref<'all' | 'household' | 'sale' | 'unassigned'>('all')
const loading = ref(false)
const error = ref('')
const scanning = ref(false)
const scanBusy = ref(false)
const scanError = ref('')
const scanTrigger = ref<HTMLButtonElement | null>(null)
let active = true
let generation = 0
let scanGeneration = 0
const modules = useModuleStates()
const pages = computed(() => stockPages(modules.value))
const workspace = computed(() => pages.value.find(({ page }) => page.view === props.route.view))
const title = computed(() => workspace.value?.page.purpose ? workspace.value.module.name : 'Recorded stock')
const scopePurpose = computed(() => workspace.value?.page.purpose ?? props.route.purpose)
const stockOptions = computed(() => pages.value.map(({ page }) => ({ value: page.view, label: page.label })))
const useOptions = computed(() => [{ value: 'all' as const, label: 'All' }, ...useFilterValues(modules.value)])
const production = computed(() => productionLinks(modules.value))
function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) { active = false; emit('expired'); return true }
  return false
}
async function load() {
  const request = ++generation
  const route = props.route
  const wantedPurpose = scopePurpose.value
  page.value = null
  loading.value = true
  error.value = ''
  if (!workspaceRouteEnabled(modules.value, route)) { loading.value = false; error.value = 'This workspace is unavailable.'; return }
  try {
    const result = await props.inventory.stockView({ page: route.page ?? 1, pageSize: 24,
      ...(wantedPurpose ? { purpose: wantedPurpose } : {}),
      ...(route.q ? { q: route.q } : {}), ...(route.expiresBy ? { expiresBy: route.expiresBy } : {}),
      ...(route.expiry ? { expiry: route.expiry } : {}), ...(route.barcode ? { barcode: route.barcode } : {}),
      ...(route.containerId ? { containerId: route.containerId } : {}), ...(route.itemId ? { itemId: route.itemId } : {}) })
    if (!active || request !== generation) return
    for (const row of result.data) assertPackingMatch(row.match, isCandidate(props.inventory))
    if (result.data.some(({ match, details }) => match.item.groupId !== props.inventory.groupId ||
      match.placement.groupId !== props.inventory.groupId || match.placement.itemId !== match.item.id ||
      details.placementId !== match.placement.id || details.itemId !== match.item.id ||
      details.version !== match.placement.version || !sameQuantity(details.quantity, match.placement.quantity) || !positivePackingAmount(details.quantity) ||
      (match.container ? match.container.groupId !== props.inventory.groupId || match.container.id !== match.placement.containerId : !!match.placement.containerId) ||
      (route.itemId && match.item.id !== route.itemId) || (route.containerId && match.placement.containerId !== route.containerId) ||
      (route.barcode && match.item.upc !== route.barcode) ||
      (wantedPurpose && details.purpose !== (wantedPurpose === 'unassigned' ? null : wantedPurpose)) ||
      (route.expiry && details.lot?.expiresOn != null) ||
      (route.expiresBy && (!details.lot?.expiresOn || details.lot.expiresOn > route.expiresBy)))) throw new Error('Unexpected stock response')
    page.value = result
  } catch (cause) {
    if (active && request === generation && !expired(cause)) error.value = 'Stock could not be loaded. The selected scope may be unavailable.'
  } finally { if (active && request === generation) loading.value = false }
}
watch(() => props.route, route => {
  q.value = route.q ?? ''
  purpose.value = route.purpose ?? 'all'
  expiry.value = route.expiry ? 'unknown' : route.expiresBy ? 'before' : 'all'
  cutoff.value = route.expiresBy ?? ''
  void load()
}, { immediate: true })
function localDate(days: number) {
  const date = new Date()
  date.setDate(date.getDate() + days)
  return [date.getFullYear(), String(date.getMonth() + 1).padStart(2, '0'), String(date.getDate()).padStart(2, '0')].join('-')
}
function chooseExpiry(value: typeof expiry.value) {
  expiry.value = value
  if (value === 'before' && !cutoff.value) cutoff.value = localDate(30)
}
function apply() {
  if (expiry.value === 'before' && !/^\d{4}-\d{2}-\d{2}$/.test(cutoff.value)) { error.value = 'Choose a cutoff date.'; return }
  const route = { ...props.route }
  delete route.purpose; delete route.q; delete route.expiresBy; delete route.expiry; delete route.page
  if (route.view === 'all' && purpose.value !== 'all' && useOptions.value.some(option => option.value === purpose.value)) route.purpose = purpose.value
  if (q.value.trim()) route.q = q.value.trim()
  if (expiry.value === 'unknown') route.expiry = 'unknown'
  else if (expiry.value === 'before') route.expiresBy = cutoff.value
  emit('change', route)
}
function changeView(view: StockViewRoute['view']) {
  const route = { ...props.route, view }
  delete route.purpose; delete route.page
  emit('change', route)
}
function clearScope(field: 'barcode' | 'containerId' | 'itemId') {
  const route = { ...props.route }
  delete route[field]
  delete route.page
  emit('change', route)
}
function closeScanner() {
  ++scanGeneration
  scanning.value = false
  scanBusy.value = false
  scanError.value = ''
  void nextTick(() => { if (active) scanTrigger.value?.focus() })
}
async function scan(code: string) {
  if (!scanning.value || scanBusy.value) return
  const request = ++scanGeneration
  scanError.value = ''
  if (isStoredBarcode(code)) {
    closeScanner()
    await nextTick()
    if (active) emit('change', { ...props.route, barcode: code, q: undefined, page: undefined })
    return
  }
  scanBusy.value = true
  try {
    const result = await props.inventory.resolveLabel(code)
    if (!active || request !== scanGeneration) return
    if (result.data.kind !== 'container' || result.data.container.groupId !== props.inventory.groupId ||
        code !== 'boxtrack:v1:' + props.inventory.groupId + ':container:' + result.data.container.id) {
      scanError.value = 'Scan an authorized box label or a numeric product barcode.'
      return
    }
    const containerId = result.data.container.id
    closeScanner()
    await nextTick()
    if (active) emit('change', { ...props.route, containerId, page: undefined })
  } catch (cause) {
    if (active && request === scanGeneration && !expired(cause)) scanError.value = 'Box label could not be resolved.'
  } finally { if (active && request === scanGeneration) scanBusy.value = false }
}
function where(row: LocalInventory['StockViewRow'] | V2['StockViewRow']) {
  const { match } = row
  return [match.container ? 'Box ' + match.container.number + (match.container.label ? ' · ' + match.container.label : '') : '',
    match.effectiveLocationId ? locationPath(match.effectiveLocationId, props.locations) : 'Location not recorded'].filter(Boolean).join(' · ')
}
onBeforeUnmount(() => { active = false; ++generation; ++scanGeneration })
</script>

<template>
  <section class="local-stock-view" :aria-label="title">
    <button type="button" class="text-button" @click="emit('back')">← Find</button>
    <h1>{{ title }}</h1>
    <p class="subtle">{{ workspace?.page.description }}</p>
    <div v-if="production.length" class="local-form-actions">
      <button v-for="link in production" :key="link.value" type="button" class="small-action" @click="emit('production', link.value)">{{ link.label }}</button>
    </div>
    <LocalChoiceButtons label="Stock workspace" :model-value="route.view" :options="stockOptions" @update:model-value="changeView" />
    <form class="detail local-container-form stock-view-filters" aria-label="Stock filters" @submit.prevent="apply">
      <label for="stock-view-query">Search stock</label>
      <div class="stock-view-query">
        <input id="stock-view-query" v-model="q" type="search" maxlength="200" placeholder="Item name, batch or box" />
        <button ref="scanTrigger" type="button" class="local-scan-action" aria-label="Scan stock code" :aria-expanded="scanning" @click="scanning = true"><LocalIcon name="qr" /></button>
      </div>
      <div class="local-form-actions" v-if="route.barcode || route.containerId || route.itemId">
        <button v-if="route.barcode" type="button" class="small-action" @click="clearScope('barcode')">Barcode {{ route.barcode }} ×</button>
        <button v-if="route.containerId" type="button" class="small-action" @click="clearScope('containerId')">Clear selected box ×</button>
        <button v-if="route.itemId" type="button" class="small-action" @click="clearScope('itemId')">Clear selected item ×</button>
      </div>
      <template v-if="route.view === 'all'">
        <LocalChoiceButtons label="Intended use" v-model="purpose" :options="useOptions" />
      </template>
      <LocalChoiceButtons label="Expiry filter" :model-value="expiry" :options="[{ value: 'all', label: 'Any expiry' }, { value: 'before', label: 'Expiring by date' }, { value: 'unknown', label: 'No expiry recorded' }]" @update:model-value="chooseExpiry" />
      <div v-if="expiry === 'before'" class="stock-view-cutoff">
        <label for="stock-view-cutoff">Expiry on or before</label>
        <input id="stock-view-cutoff" v-model="cutoff" type="date" min="1000-01-01" required />
        <div class="local-form-actions">
          <button type="button" class="small-action" @click="cutoff = localDate(0)">Today</button>
          <button type="button" class="small-action" @click="cutoff = localDate(30)">Next 30 days</button>
        </div>
      </div>
      <button type="submit" class="local-primary">Apply filters</button>
    </form>
    <LocalCodePicker v-if="scanning" :busy="scanBusy" :error="scanError" @code="scan" @close="closeScanner" />
    <p v-if="loading" role="status">Loading stock…</p>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load">Retry</button></p>
    <template v-if="page">
      <div class="section-heading"><h2>Stock records</h2><span class="subtle">{{ page.meta.totalCount }} matching placements</span></div>
      <p v-if="!page.data.length" class="empty-note">No positive stock matches these filters.</p>
      <ul v-else class="stock-view-results">
        <li v-for="row in page.data" :key="row.details.placementId" class="detail stock-view-row">
          <div class="stock-view-row-title"><strong>{{ row.match.item.name }}</strong><span>{{ stockQuantitySuffix(row.details.quantity) }}</span></div>
          <p class="subtle">{{ where(row) }}</p>
          <div class="item-field-grid">
            <div v-if="purposeLabel(modules, row.details.purpose)"><span>Intended use</span><strong>{{ purposeLabel(modules, row.details.purpose) }}</strong></div>
            <div><span>Expiry date</span><strong><DateText :value="row.details.lot?.expiresOn" absolute /></strong></div>
            <div><span>Batch</span><strong>{{ row.details.lot?.batchCode || 'Not recorded' }}</strong></div>
            <div><span>Production date</span><strong><DateText :value="row.details.lot?.producedOn" absolute /></strong></div>
          </div>
          <div class="local-form-actions">
            <button type="button" class="small-action" @click="emit('open', row.match.item.id, row.details.placementId)">View stock record</button>
            <button v-if="row.details.lot && production.some(link => link.value === 'events')" type="button" class="small-action" @click="emit('producer', row.details.lot.id)">Batch lineage</button>
          </div>
        </li>
      </ul>
      <LocalPageNav :meta="page.meta" label="Stock records" @page="emit('change', { ...route, page: $event })" />
    </template>
  </section>
</template>
