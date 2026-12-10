<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { assertPackingMatch, isCandidate, positivePackingAmount, sameQuantity, quantityText, type InventoryClient } from '../packingQuantity'
import { locationPath } from '../locationPath'
import { isStoredBarcode } from '../productBarcode'
import LocalRecordPicker from './LocalRecordPicker.vue'
import LocalPageNav from './LocalPageNav.vue'
import LocalCodePicker from './LocalCodePicker.vue'

type Selection = { id: string; label: string; detail?: string; stock?: LocalInventory['StockViewRow'] | V2['StockViewRow'] }
const props = defineProps<{ id: string; label: string; kind: 'stock' | 'location' | 'container'; inventory: InventoryClient; locations: LocalInventory['Location'][]; modelValue: Selection | null; exclude?: string[]; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [Selection | null]; expired: [] }>()
const query = ref(props.modelValue?.label ?? '')
const picker = ref<InstanceType<typeof LocalRecordPicker> | null>(null)
const rows = shallowRef<Selection[]>([])
const meta = shallowRef<LocalInventory['PageMeta'] | null>(null)
const loading = ref(false)
const error = ref('')
const scanning = ref(false)
const scanBusy = ref(false)
const scanError = ref('')
const barcode = ref('')
const box = shallowRef<LocalInventory['Container'] | null>(null)
let active = true
let generation = 0
let timer: ReturnType<typeof setTimeout> | undefined
const options = computed(() => rows.value.filter(row => !props.exclude?.includes(row.id)))
function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) { active = false; emit('expired'); return true }
  return false
}
function boxLabel(row: LocalInventory['Container']) { return 'Box ' + row.number + (row.label ? ' · ' + row.label : '') }
function roomLabel(row: LocalInventory['Location']) {
  return locationPath(row.id, [...props.locations.filter(x => x.groupId === props.inventory.groupId && x.id !== row.id), row])
}
function stockSelection(row: LocalInventory['StockViewRow'] | V2['StockViewRow']): Selection {
  const { match, details } = row
  return { id: details.placementId, label: match.item.name,
    detail: [quantityText(details.quantity) + ' available', match.container ? boxLabel(match.container) : '',
      match.effectiveLocationId ? locationPath(match.effectiveLocationId, props.locations) : 'Location not recorded',
      details.lot?.batchCode ? 'Batch ' + details.lot.batchCode : '', match.item.upc].filter(Boolean).join(' · '), stock: row }
}
async function load(page = 1) {
  if (props.disabled || !active) return
  clearTimeout(timer)
  const request = ++generation
  loading.value = true; error.value = ''; rows.value = []; meta.value = null
  const term = query.value.trim()
  const params = { page, pageSize: 16, ...(term && !barcode.value ? { q: term } : {}) }
  try {
    if (props.kind === 'stock') {
      const result = await props.inventory.stockView({ ...params, ...(barcode.value ? { barcode: barcode.value } : {}), ...(box.value ? { containerId: box.value.id } : {}) })
      if (!active || generation !== request) return
      if (isCandidate(props.inventory)) for (const row of result.data) assertPackingMatch(row.match, true)
      if (result.data.some(({ match, details }) => match.item.groupId !== props.inventory.groupId ||
        match.placement.groupId !== props.inventory.groupId || match.placement.itemId !== match.item.id ||
        details.placementId !== match.placement.id || details.itemId !== match.item.id ||
        details.version !== match.placement.version || !sameQuantity(details.quantity, match.placement.quantity) || !positivePackingAmount(details.quantity) ||
        (match.container ? match.container.groupId !== props.inventory.groupId || match.container.id !== match.placement.containerId : !!match.placement.containerId) ||
        (box.value && match.placement.containerId !== box.value.id) || (barcode.value && match.item.upc !== barcode.value))) throw new Error('Unexpected stock')
      rows.value = result.data.filter(row => row.details.assetId === null).map(stockSelection)
      meta.value = result.meta
    } else if (props.kind === 'location') {
      const result = await props.inventory.locations(params)
      if (!active || generation !== request) return
      if (result.data.some(row => row.groupId !== props.inventory.groupId)) throw new Error('Unexpected location')
      rows.value = result.data.map(row => ({ id: row.id, label: roomLabel(row) }))
      meta.value = result.meta
    } else {
      const result = await props.inventory.containers(params)
      if (!active || generation !== request) return
      if (result.data.some(row => row.groupId !== props.inventory.groupId)) throw new Error('Unexpected box')
      rows.value = result.data.map(row => ({ id: row.id, label: boxLabel(row),
        detail: row.locationId ? locationPath(row.locationId, props.locations) : 'Location not recorded' }))
      meta.value = result.meta
    }
  } catch (cause) {
    if (active && generation === request && !expired(cause)) error.value = 'Lookup failed. Retry.'
  } finally { if (active && generation === request) loading.value = false }
}
function changed(value: string) {
  if (props.disabled) return
  query.value = value; barcode.value = ''; emit('update:modelValue', null)
  ++generation; rows.value = []; meta.value = null; clearTimeout(timer); loading.value = true
  timer = setTimeout(() => { void load() }, 200)
}
function select(row: Selection) {
  if (props.disabled || props.exclude?.includes(row.id)) return
  ++generation; clearTimeout(timer); loading.value = false
  query.value = row.label; emit('update:modelValue', row); picker.value?.close()
}
function choose(id: string) {
  const row = options.value.find(x => x.id === id)
  if (!loading.value && row) select(row)
}
function closeScan() {
  scanning.value = false; scanBusy.value = false; loading.value = false; ++generation
  void nextTick(() => { if (active) picker.value?.focus() })
}
async function scan(code: string) {
  if (!scanning.value || scanBusy.value || props.disabled) return
  scanError.value = ''
  if (props.kind === 'stock' && isStoredBarcode(code)) {
    barcode.value = code; query.value = code; emit('update:modelValue', null); closeScan(); void load(); return
  }
  const request = ++generation
  scanBusy.value = true
  try {
    const { data } = await props.inventory.resolveLabel(code)
    if (!active || request !== generation) return
    if (data.kind === 'container' && props.kind !== 'location' && data.container.groupId === props.inventory.groupId &&
      code === 'boxtrack:v1:' + props.inventory.groupId + ':container:' + data.container.id) {
      closeScan()
      if (props.kind === 'stock') {
        box.value = data.container; query.value = ''; barcode.value = ''; emit('update:modelValue', null); void load()
      } else select({ id: data.container.id, label: boxLabel(data.container) })
    } else if (data.kind === 'location' && props.kind === 'location' && data.location.groupId === props.inventory.groupId &&
      code === 'boxtrack:v1:' + props.inventory.groupId + ':location:' + data.location.id) {
      closeScan(); select({ id: data.location.id, label: roomLabel(data.location) })
    } else scanError.value = 'Use an authorized code for this selection.'
  } catch (cause) { if (active && request === generation && !expired(cause)) scanError.value = 'Code could not be resolved.' }
  finally { if (active && request === generation) scanBusy.value = false }
}
function cancelScan() { closeScan(); if (!props.modelValue) void load() }
function clearScope() { box.value = null; changed(''); void load() }
onMounted(() => { void load() })
onBeforeUnmount(() => { active = false; ++generation; clearTimeout(timer) })
</script>
<template>
  <LocalRecordPicker ref="picker" :id="id" :label="label" :query="query" :selected-id="modelValue?.id"
    :options="options" :loading="loading" :disabled="disabled" scannable
    @query="changed" @choose="choose" @search="load()" @scan="scanError = ''; scanning = true">
    <template #results>
      <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load()">Retry</button></p>
      <template v-else-if="meta">
        <p v-if="!options.length" class="subtle">No eligible records on this page.</p>
        <LocalPageNav :meta="meta" :label="label" @page="load" />
        <button type="button" class="small-action" @click="changed(''); load()">Browse all{{ box ? ' in selected box' : '' }}</button>
      </template>
    </template>
  </LocalRecordPicker>
  <button v-if="box" type="button" class="small-action" :disabled="disabled" @click="clearScope">{{ boxLabel(box) }} · Clear box scope ×</button>
  <LocalCodePicker v-if="scanning" :busy="scanBusy" :error="scanError" :box-only="kind === 'container'" :location-only="kind === 'location'" @code="scan" @close="cancelScan" />
</template>
