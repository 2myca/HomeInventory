<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, assertPackingItem, catalogueBasis, type InventoryClient, type PackingItem } from '../packingQuantity'
import { isStoredBarcode, hasTypeBarcode } from '../productBarcode'
import LocalRecordPicker from './LocalRecordPicker.vue'
import BarcodeSuggestionCard from './BarcodeSuggestionCard.vue'
import { lookupMatches, suggestionName, useBarcodeSuggestions, type Suggestion } from '../barcodeSuggestions'
import LocalPageNav from './LocalPageNav.vue'

type Item = PackingItem
const props = defineProps<{
  id: string; label: string; inventory: InventoryClient
  catalogue: Item[]; disabled?: boolean; lookupWarning?: boolean; allowCreate?: boolean
}>()
const emit = defineEmits<{ selected: [Item | null]; scan: []; create: [{ name: string; upc: string }]; expired: [] }>()
const picker = ref<InstanceType<typeof LocalRecordPicker> | null>(null)
const selected = shallowRef<Item | null>(null)
const query = ref('')
const exact = ref('')
const lookup = useBarcodeSuggestions()
const { loading: lookingUp, cards } = lookup
const foundTypes = shallowRef<Item[]>([])
let lookedUp = ''
const equivalent = ref(false)
const submitted = ref('')
const page = shallowRef<LocalInventory['CatalogueItemPage'] | V2['CatalogueItemPage'] | null>(null)
const loading = ref(false)
const error = ref('')
let active = true
let generation = 0
let timer: ReturnType<typeof setTimeout> | undefined
const eligible = (row: Item) => {
  try { assertPackingItem(row, isCandidate(props.inventory)) }
  catch { return false }
  return row.groupId === props.inventory.groupId && (!exact.value || (equivalent.value ? lookupMatches(row, exact.value) : hasTypeBarcode(row, exact.value)))
}
const rows = computed(() => (equivalent.value ? foundTypes.value : page.value?.data ?? (submitted.value || exact.value || error.value || loading.value ? [] : props.catalogue)).filter(eligible))
const options = computed(() => {
  const list = selected.value && !rows.value.some(row => row.id === selected.value?.id) ? [selected.value, ...rows.value] : rows.value
  return list.map(row => ({ id: row.id, label: row.name, detail: [row.upc ? 'UPC ' + row.upc : '', row.category, isCandidate(props.inventory) ? catalogueBasis(row) : ''].filter(Boolean).join(' · ') }))
})
function cancelTimer() { if (timer !== undefined) clearTimeout(timer); timer = undefined }
function invalidate() { lookup.cancel(); ++generation; cancelTimer(); loading.value = false }
function clearSelection() { selected.value = null; emit('selected', null) }
function select(row: Item) {
  if (!eligible(row)) return false
  invalidate()
  error.value = ''
  selected.value = row
  query.value = row.name
  emit('selected', row)
  picker.value?.close()
  return true
}
async function load(number = 1, term = query.value.trim(), unique = false) {
  if (!active || props.disabled || (equivalent.value && exact.value)) return
  cancelTimer()
  const request = ++generation
  const code = exact.value
  submitted.value = term
  loading.value = true
  error.value = ''
  page.value = null
  clearSelection()
  try {
    const response = code
      ? await props.inventory.catalogueByBarcode({ q: code, page: number, pageSize: 24 })
      : await props.inventory.catalogue({ page: number, pageSize: 24, ...(term ? { q: term } : {}) })
    if (active && request === generation) {
      if (response.data.some(row => !eligible(row))) throw new Error('Unexpected catalogue match')
      page.value = response
      if (code && response.meta.totalCount === 0 && props.allowCreate && lookedUp !== code) {
        lookedUp = code
        loading.value = false
        const answer = await lookup.lookup(props.inventory, code)
        if (!active || request !== generation || exact.value !== code) return
        if (answer && (answer.household.typeCount || answer.household.types.length)) {
          equivalent.value = true
          foundTypes.value = answer.household.types.filter(eligible)
        }
      }
      if (unique && response.meta.totalCount === 1 && response.data.length === 1) select(response.data[0]!)
    }
  } catch (cause) {
    if (!active || request !== generation) return
    if (cause instanceof LocalApiError && cause.status === 401) { active = false; emit('expired') }
    else error.value = 'Unable to load item definitions. Try again.'
  } finally { if (active && request === generation) loading.value = false }
}
function changed(value: string) {
  if (props.disabled) return
  invalidate()
  clearSelection()
  query.value = value
  exact.value = ''
  lookedUp = ''
  equivalent.value = false
  foundTypes.value = []
  page.value = null
  error.value = ''
  submitted.value = value.trim()
  loading.value = true
  timer = setTimeout(() => { void load() }, 250)
}
function choose(id: string) {
  if (props.disabled || loading.value) return
  const row = rows.value.find(row => row.id === id) ?? (selected.value?.id === id ? selected.value : null)
  if (row) select(row)
}
function openScanner() {
  if (props.disabled) return
  invalidate()
  picker.value?.close()
  emit('scan')
}
async function scanBarcode(code: string) {
  await nextTick()
  if (!active || props.disabled || !isStoredBarcode(code)) return
  changed(code)
  exact.value = code
  picker.value?.focus()
  await load(1, code, true)
}
function openCreation(suggestion?: Suggestion) {
  if (props.disabled || !props.allowCreate || loading.value || error.value) return
  invalidate()
  picker.value?.close()
  emit('create', { name: suggestion ? suggestionName(suggestion) : selected.value || exact.value ? '' : query.value.trim(), upc: exact.value })
}
async function reviewCreation(name: string, code = '') {
  await nextTick()
  if (!active || props.disabled) return
  changed(code || name)
  exact.value = code
  picker.value?.focus()
  await load(1, code || name)
}
function browse() { changed(''); void load(1, '') }
function validSelection() { return !!selected.value && eligible(selected.value) && selected.value.id !== '' }
onBeforeUnmount(() => { active = false; invalidate() })
defineExpose({ select, validSelection, scanBarcode, reviewCreation })
</script>
<template>
  <LocalRecordPicker :id="id" ref="picker" :label="label" :query="query" :selected-id="selected?.id" :options="options"
    :loading="loading" :disabled="disabled" :inline-results="!!exact && !options.length && !loading && !error" scannable placeholder="Search name, UPC or category"
    @query="changed" @choose="choose" @search="isStoredBarcode(query.trim()) && !exact ? scanBarcode(query.trim()) : (lookingUp ? undefined : load(1, exact || query.trim()))" @scan="openScanner">
    <template #results>
      <p v-if="exact" class="subtle">Exact barcode: {{ exact }}</p>
      <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load(1, submitted)">Retry</button></p>
      <template v-else-if="!loading">
        <p v-if="!options.length" class="subtle">No matching definitions.</p>
        <LocalPageNav v-if="page && !equivalent" :meta="page.meta" label="Item matches" @page="load($event, submitted)" />
        <button v-if="!page || submitted || exact" type="button" class="small-action" @click="browse">Browse all items</button>
        <p v-if="lookupWarning && !page" class="subtle">Cached choices may be incomplete. Search or browse all items.</p>
        <p v-if="lookingUp" role="status">Looking up…</p>
        <BarcodeSuggestionCard v-for="(suggestion, index) in cards" :key="index" :suggestion="suggestion" @create="openCreation(suggestion)" />
        <button v-if="allowCreate && !equivalent" type="button" class="small-action" @click="openCreation()">{{ exact && !options.length ? 'Type a name' : '+ New item' + (!selected && query.trim() ? ': ' + query.trim() : '') }}</button>
      </template>
    </template>
  </LocalRecordPicker>
</template>

