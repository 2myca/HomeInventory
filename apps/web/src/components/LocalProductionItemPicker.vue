<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { assertPackingItem, isCandidate, type InventoryClient, type PackingItem } from '../packingQuantity'
import { isStoredBarcode } from '../productBarcode'
import LocalRecordPicker from './LocalRecordPicker.vue'
import LocalPageNav from './LocalPageNav.vue'
import LocalCodePicker from './LocalCodePicker.vue'
import LocalPackingItemCreate from './LocalPackingItemCreate.vue'

type Item = PackingItem
const props = defineProps<{ id: string; label: string; inventory: InventoryClient; modelValue: string; initialLabel?: string; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [string]; expired: []; selected: [Item] }>()
const query = ref(props.initialLabel ?? '')
const picker = ref<InstanceType<typeof LocalRecordPicker> | null>(null)
const page = shallowRef<LocalInventory['CatalogueItemPage'] | V2['CatalogueItemPage'] | null>(null)
const loading = ref(false)
const error = ref('')
const barcode = ref('')
const scanning = ref(false)
const creating = ref(false)
const scanError = ref('')
let active = true
let generation = 0
let timer: ReturnType<typeof setTimeout> | undefined
const options = computed(() => (page.value?.data ?? []).map(row => ({
  id: row.id, label: row.name, detail: [row.category, row.upc, 'quantityUnit' in row ? row.quantityUnit : ''].filter(Boolean).join(' · '),
})))
function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) { active = false; emit('expired'); return true }
  return false
}
async function search(number = 1) {
  clearTimeout(timer)
  const request = ++generation
  loading.value = true
  error.value = ''
  page.value = null
  try {
    const result = barcode.value
      ? await props.inventory.catalogueByBarcode({ q: barcode.value, page: number, pageSize: 16 })
      : await props.inventory.catalogue({ page: number, pageSize: 16, ...(query.value.trim() ? { q: query.value.trim() } : {}) })
    if (!active || generation !== request) return
    if (result.data.some(row => row.groupId !== props.inventory.groupId || (barcode.value && row.upc !== barcode.value))) throw new Error('Unexpected catalogue response')
    for (const row of result.data) assertPackingItem(row, isCandidate(props.inventory))
    page.value = result
  } catch (cause) {
    if (active && generation === request && !expired(cause)) error.value = 'Item lookup failed. Retry.'
  } finally { if (active && generation === request) loading.value = false }
}
function changed(value: string) {
  query.value = value
  barcode.value = ''
  emit('update:modelValue', '')
  ++generation
  page.value = null
  clearTimeout(timer)
  loading.value = true
  timer = setTimeout(() => { if (active) void search() }, 200)
}
function select(row: Item) {
  if (props.disabled || row.groupId !== props.inventory.groupId) return
  assertPackingItem(row, isCandidate(props.inventory))
  query.value = row.name
  emit('update:modelValue', row.id)
  emit('selected', row)
  picker.value?.close()
}
function choose(id: string) {
  const row = page.value?.data.find(item => item.id === id)
  if (row) select(row)
}
function scan(code: string) {
  if (!isStoredBarcode(code)) { scanError.value = 'Enter a numeric product barcode. Box labels do not select a recipe item.'; return }
  scanning.value = false
  barcode.value = code
  query.value = code
  emit('update:modelValue', '')
  picker.value?.focus()
  void search()
}
onMounted(() => { void search() })
onBeforeUnmount(() => { active = false; ++generation; clearTimeout(timer) })
</script>
<template>
  <LocalRecordPicker ref="picker" :id="id" :label="label" :query="query" :selected-id="modelValue"
    :options="options" :loading="loading" :disabled="disabled" scannable
    @query="changed" @choose="choose" @search="search()" @scan="scanError = ''; scanning = true">
    <template #results>
      <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="search()">Retry</button></p>
      <template v-else-if="page">
        <p v-if="!page.data.length" class="subtle">No matching catalogue items.</p>
        <LocalPageNav :meta="page.meta" :label="label" @page="search" />
        <button type="button" class="small-action" @click="creating = true">+ New item</button>
      </template>
    </template>
  </LocalRecordPicker>
  <LocalCodePicker v-if="scanning" :busy="false" :error="scanError" @code="scan" @close="scanning = false" />
  <LocalPackingItemCreate v-if="creating" :inventory="inventory" :initial-name="barcode ? '' : query" :initial-upc="barcode"
    @created="creating = false; select($event)" @cancel="creating = false" @review="creating = false; changed($event)" @expired="emit('expired')" />
</template>
