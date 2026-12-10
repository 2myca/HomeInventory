<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, catalogueBasis, assertPackingItem, assertPackingMatch, positivePackingAmount,
  packingAmountText, packingItemText, type PackingClient, type PackingItem, type PackingMatch, type PackingHistory } from '../packingQuantity'
import { entryUnits, parseQuantityEntry, convertQuantityEntry, compareQuantities, type EntryUnit, type CanonicalQuantity } from '../quantity'
import LocalQuantityInput from './LocalQuantityInput.vue'
import { locationPath } from '../locationPath'
import LocalPageNav from './LocalPageNav.vue'
import LocalIcon from './LocalIcon.vue'
import LocalModal from './LocalModal.vue'
import LocalPackingItemCreate from './LocalPackingItemCreate.vue'
import LocalMediaGallery from './LocalMediaGallery.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import LocalRecordPicker from './LocalRecordPicker.vue'
import LocalCodePicker from './LocalCodePicker.vue'
import { isLabelCode } from '../labelCode'
import { isStoredBarcode } from '../productBarcode'

type Item = PackingItem
type Match = PackingMatch
type Box = LocalInventory['Container']
const props = defineProps<{
  box: Box
  sessionId: string | null
  inventory: PackingClient
  locations: LocalInventory['Location'][]
  finishing: boolean
  packingError: string
}>()
const emit = defineEmits<{ cancel: []; review: []; finish: []; expired: []; catalogueChanged: [] }>()
const query = ref('')
const barcode = ref('')
const scopedBox = shallowRef<Box | null>(null)
const scanning = ref(false)
const scanBusy = ref(false)
const scanError = ref('')
let scanGeneration = 0
const submitted = ref('')
const searchInput = ref<InstanceType<typeof LocalRecordPicker> | null>(null)
const catalogue = shallowRef<LocalInventory['CatalogueItemPage'] | V2['CatalogueItemPage'] | null>(null)
const item = shallowRef<Item | null>(null)
const mode = ref<'add' | 'move'>('add')
const sources = shallowRef<{ data: Match[]; first: number; last: number; pages: number } | null>(null)
const sourcePicker = ref<InstanceType<typeof LocalRecordPicker> | null>(null)
const sourceQuery = ref('')
const sourceTerm = ref('')
const sourceExact = ref('')
const sourceBatchSize = 4
let sourceTimer: ReturnType<typeof setTimeout> | undefined
const source = shallowRef<Match | null>(null)
const quantity = ref('1')
const notes = ref('')
const searching = ref(false)
const sourceLoading = ref(false)
const searchError = ref('')
const sourceError = ref('')
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const notice = ref('')
const history = shallowRef<LocalInventory['PackingAdditionPage'] | V2['PackingAdditionPage'] | null>(null)
const historyLoading = ref(false)
const historyError = ref('')
const sessionUnavailable = ref(false)
let historyGeneration = 0
const creating = ref(false)
const photosOpen = ref(false)
const photoEditing = ref(false)
const undoChoice = shallowRef<PackingHistory | null>(null)
const pending = shallowRef<{ send: () => Promise<unknown>; started: number; label: string; undo?: boolean; attempted?: boolean } | null>(null)
const locked = computed(() => !props.sessionId || sessionUnavailable.value || busy.value || !!pending.value || blocked.value || props.finishing || !!props.packingError || creating.value || photosOpen.value || scanning.value || !!undoChoice.value)
const options = computed(() => {
  const rows = catalogue.value?.data ?? []
  return item.value && !rows.some(row => row.id === item.value?.id) ? [item.value, ...rows] : rows
})
const candidate = computed(() => isCandidate(props.inventory))
const basis = computed(() => candidate.value && item.value ? catalogueBasis(item.value) : 'count')
const entryUnit = ref<EntryUnit>('count')
watch(item, () => { entryUnit.value = basis.value }, { flush: 'sync' })
const unitOptions = computed(() => entryUnits[basis.value].map(unit => ({ value: unit, label: unit === 'count' ? 'Count' : unit })))
const maximum = computed(() => mode.value === 'move'
  ? typeof source.value?.placement.quantity === 'number' ? source.value.placement.quantity : 0
  : 2147483647)
const exactMaximum = computed<CanonicalQuantity | undefined>(() => {
  const amount = source.value?.placement.quantity
  return mode.value === 'move' && amount !== undefined && typeof amount !== 'number' ? amount : undefined
})
const eligible = computed(() => (sources.value?.data ?? []).filter(row =>
  positivePackingAmount(row.placement.quantity) && row.placement.containerId !== props.box.id))
function chooseEntryUnit(unit: EntryUnit) {
  if (locked.value || unit === entryUnit.value) return
  try {
    quantity.value = convertQuantityEntry(quantity.value, basis.value, entryUnit.value, unit, { max: exactMaximum.value })
    entryUnit.value = unit
    error.value = ''
  } catch {
    error.value = 'This quantity cannot be represented exactly in that unit. Edit the quantity before changing units.'
  }
}
let active = true
let queryGeneration = 0
let sourceGeneration = 0
let searchTimer: ReturnType<typeof setTimeout> | undefined
function cancelSourceTimer() {
  if (sourceTimer !== undefined) clearTimeout(sourceTimer)
  sourceTimer = undefined
}
function clearSourceSearch() {
  cancelSourceTimer()
  sourceQuery.value = ''
  sourceTerm.value = ''
  sourceExact.value = ''
}
function cancelSearchTimer() {
  if (searchTimer !== undefined) clearTimeout(searchTimer)
  searchTimer = undefined
}

function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    emit('expired')
    return true
  }
  return false
}
async function loadHistory(page = 1) {
  const token = props.sessionId
  if (!token) return
  const request = ++historyGeneration
  historyLoading.value = true
  historyError.value = ''
  history.value = null
  try {
    const result = await props.inventory.packingAdditions(token, { page, pageSize: 10 })
    if (active && request === historyGeneration && token === props.sessionId) {
      for (const row of result.data) {
        if (candidate.value === (typeof row.quantity === 'number') || !positivePackingAmount(row.quantity))
          throw new Error('Unexpected packing history quantity')
        packingAmountText(row.quantity)
      }
      history.value = result
    }
  } catch (cause) {
    if (!active || expired(cause) || request !== historyGeneration) return
    if (cause instanceof LocalApiError && cause.status === 404) {
      sessionUnavailable.value = true
      historyError.value = 'Packing session changed. Review the current active box.'
    } else historyError.value = 'Packing history unavailable. Retry to refresh.'
  } finally { if (active && request === historyGeneration) historyLoading.value = false }
}
function resetSelection() {
  ++sourceGeneration
  clearSourceSearch()
  item.value = null
  source.value = null
  sources.value = null
  sourceLoading.value = false
  sourceError.value = ''
  quantity.value = '1'
  notes.value = ''
  error.value = ''
}
async function search(page = 1, term = query.value.trim(), selectUnique = false) {
  cancelSearchTimer()
  if (locked.value) return
  resetSelection()
  const request = ++queryGeneration
  catalogue.value = null
  searchError.value = ''
  submitted.value = term
  searching.value = true
  const exactCode = barcode.value
  try {
    const response = exactCode
      ? await props.inventory.catalogueByBarcode({ q: exactCode, page, pageSize: 16 })
      : await props.inventory.catalogue({ page, pageSize: 16, ...(term ? { q: term } : {}) })
    if (active && request === queryGeneration) {
      for (const row of response.data) {
        if (row.groupId !== props.box.groupId) throw new Error('Unexpected catalogue scope')
        assertPackingItem(row, candidate.value)
      }
      if (exactCode && response.data.some(row => row.upc !== exactCode || row.groupId !== props.box.groupId)) throw new Error('Unexpected barcode match')
      catalogue.value = response
      if (selectUnique && response.meta.totalCount === 1 && response.data.length === 1) {
        chooseItem(response.data[0]!.id)
        searchInput.value?.close()
      }
    }
  } catch (cause) {
    if (active && !expired(cause) && request === queryGeneration) searchError.value = 'Item search failed. Try again.'
  } finally { if (active && request === queryGeneration) searching.value = false }
}
function queryChanged(value: string) {
  query.value = value
  barcode.value = ''
  ++queryGeneration
  searching.value = false
  catalogue.value = null
  resetSelection()
  cancelSearchTimer()
  searchTimer = setTimeout(() => { if (active) void search() }, 250)
}
function invalidateSource() {
  ++sourceGeneration
  cancelSourceTimer()
  source.value = null
  if (scopedBox.value) item.value = null
  quantity.value = '1'
  sources.value = null
  sourceError.value = ''
  sourceLoading.value = false
}
function sourceText(row: Match) {
  return (scopedBox.value ? row.item.name + ' · ' : '') + sourceName(row)
}
function sourceMatches(row: Match, term: string, code: string) {
  if (code) return row.item.upc === code
  const words = term.toLowerCase().split(/\s+/).filter(Boolean)
  const haystack = [row.item.name, row.item.upc, row.item.category, sourceName(row),
    row.placement.locationNote, row.placement.notes].filter(Boolean).join(' ').toLowerCase()
  return words.every(word => haystack.includes(word))
}
function validateSource(row: Match, selected: Item | null, boxScope: Box | null) {
  assertPackingMatch(row, candidate.value)
  if (row.item.groupId !== props.box.groupId || row.placement.groupId !== props.box.groupId ||
      row.item.id !== row.placement.itemId ||
      (row.container && (row.container.id !== row.placement.containerId || row.container.groupId !== props.box.groupId)) ||
      (boxScope && (row.placement.containerId !== boxScope.id || row.container?.id !== boxScope.id)) ||
      (!boxScope && row.item.id !== selected?.id)) throw new Error('Unexpected source stock')
}
// Scoped APIs expose server pages, not a text filter. Read at most four
// scoped pages per search batch, retaining true server page boundaries.
// Never claim the entire scope is empty from one filtered batch.
async function loadSources(first = 1, term = sourceTerm.value, code = sourceExact.value) {
  const selected = item.value
  const boxScope = scopedBox.value
  if ((!selected && !boxScope) || mode.value !== 'move' || locked.value) return
  invalidateSource()
  const request = sourceGeneration
  sourceTerm.value = term
  sourceExact.value = code
  sourceLoading.value = true
  const maxPages = term || code ? sourceBatchSize : 1
  const data: Match[] = []
  let last = first
  let pages = first
  try {
    for (let number = first; number < first + maxPages; number++) {
      const response = boxScope
        ? await props.inventory.containerStock(boxScope.id, { page: number, pageSize: 16 })
        : await props.inventory.itemPlacements(selected!.id, { page: number, pageSize: 16 })
      if (!active || request !== sourceGeneration) return
      for (const row of response.data) {
        validateSource(row, selected, boxScope)
        if (positivePackingAmount(row.placement.quantity) && row.placement.containerId !== props.box.id &&
            sourceMatches(row, term, code) && !data.some(entry => entry.placement.id === row.placement.id)) data.push(row)
      }
      last = number
      pages = Math.max(1, Math.ceil(response.meta.totalCount / response.meta.pageSize))
      if (number >= pages) break
    }
    if (active && request === sourceGeneration) sources.value = { data, first, last, pages }
  } catch (cause) {
    if (active && request === sourceGeneration && !expired(cause)) sourceError.value = 'Recorded stock could not be loaded. Try again.'
  } finally { if (active && request === sourceGeneration) sourceLoading.value = false }
}
function sourceChanged(value: string) {
  if (locked.value) return
  invalidateSource()
  sourceQuery.value = value
  sourceTerm.value = value.trim()
  sourceExact.value = ''
  sourceLoading.value = true
  sourceTimer = setTimeout(() => { void loadSources(1) }, 250)
}
function searchSources() {
  if (source.value) return void loadSources(1, sourceQuery.value.trim(), '')
  void loadSources(1)
}
function previousSources() {
  const first = sources.value?.first ?? 1
  void loadSources(Math.max(1, first - (sourceTerm.value || sourceExact.value ? sourceBatchSize : 1)))
}
function nextSources() {
  if (sources.value) void loadSources(sources.value.last + 1)
}
function openCreation() {
  if (locked.value || mode.value !== 'add' || searching.value) return
  cancelSearchTimer()
  ++queryGeneration
  searching.value = false
  creating.value = true
}
function created(record: Item) {
  if (!active) return
  creating.value = false
  resetSelection()
  catalogue.value = null
  query.value = record.name
  barcode.value = ''
  submitted.value = record.name
  item.value = record
  searchInput.value?.close()
  notice.value = 'Created ' + record.name + '. No stock added yet.'
  emit('catalogueChanged')
}
function reviewCreation(name: string) {
  creating.value = false
  query.value = name
  barcode.value = ''
  notice.value = 'Review matching definitions before repeating creation.'
  emit('catalogueChanged')
  void search()
}
function openPhotos() {
  if (locked.value || !item.value) return
  cancelSearchTimer()
  photosOpen.value = true
}
function closePhotos() {
  if (photoEditing.value) return
  photosOpen.value = false
}
function chooseItem(id: string) {
  if (locked.value) return
  const selected = options.value.find(row => row.id === id) ?? null
  resetSelection()
  item.value = selected
  if (selected) query.value = selected.name
  if (mode.value === 'move') void loadSources()
}
function chooseMode(next: 'add' | 'move') {
  if (locked.value || mode.value === next) return
  ++sourceGeneration
  clearSourceSearch()
  mode.value = next
  if (scopedBox.value) {
    scopedBox.value = null
    resetSelection()
    query.value = ''
    barcode.value = ''
    void search()
  }
  source.value = null
  sources.value = null
  sourceLoading.value = false
  sourceError.value = ''
  quantity.value = '1'
  notes.value = ''
  error.value = ''
  if (next === 'move') void loadSources()
}
function chooseSource(id: string) {
  if (locked.value || sourceLoading.value) return
  const row = eligible.value.find(entry => entry.placement.id === id)
  if (!row) return
  source.value = row
  if (scopedBox.value) item.value = row.item
  sourceQuery.value = sourceText(row)
  quantity.value = '1'
  entryUnit.value = basis.value
  if (candidate.value && exactMaximum.value &&
      compareQuantities(parseQuantityEntry('1', basis.value, basis.value), exactMaximum.value) > 0) {
    quantity.value = exactMaximum.value.amount
  }
  sourcePicker.value?.close()
}
function openScanner() {
  if (locked.value) return
  cancelSearchTimer()
  cancelSourceTimer()
  if (searching.value) { ++queryGeneration; searching.value = false }
  if (sourceLoading.value) { ++sourceGeneration; sourceLoading.value = false }
  scanError.value = ''
  scanning.value = true
}
function closeScanner() {
  if (scanBusy.value) return
  ++scanGeneration
  scanning.value = false
  if ((scopedBox.value || (item.value && mode.value === 'move')) && !sources.value && !source.value) void loadSources()
  else if (!scopedBox.value && !item.value && !catalogue.value && !searching.value) void search()
}
async function scan(code: string) {
  if (!scanning.value || scanBusy.value) return
  scanError.value = ''
  const request = ++scanGeneration
  if (!isLabelCode(code)) {
    if (!isStoredBarcode(code)) { scanError.value = 'Enter a numeric product barcode.'; return }
    if (scopedBox.value && mode.value === 'move') {
      scanning.value = false
      sourceQuery.value = code
      await loadSources(1, code, code)
      await nextTick()
      if (active && !locked.value) sourcePicker.value?.focus()
      return
    }
    scopedBox.value = null
    barcode.value = code
    query.value = code
    scanning.value = false
    await search(1, code, true)
    await nextTick()
    if (active && !item.value) searchInput.value?.focus()
    return
  }
  scanBusy.value = true
  try {
    const result = await props.inventory.resolveLabel(code)
    if (!active || request !== scanGeneration) return
    if (mode.value !== 'move' || result.data.kind !== 'container') {
      scanError.value = 'To select stock from a box QR, choose Move existing stock and scan a box label.'
      return
    }
    const found = result.data.container
    if (found.groupId !== props.box.groupId || found.id === props.box.id ||
        code !== 'boxtrack:v1:' + found.groupId + ':container:' + found.id) {
      scanError.value = 'Choose a different box in this inventory.'
      return
    }
    ++queryGeneration
    searching.value = false
    resetSelection()
    catalogue.value = null
    query.value = ''
    barcode.value = ''
    scopedBox.value = found
    scanning.value = false
    await loadSources()
    await nextTick()
    if (active && !locked.value) sourcePicker.value?.focus()
  } catch (cause) {
    if (active && request === scanGeneration && !expired(cause)) scanError.value = 'Box label could not be resolved in this inventory.'
  } finally {
    if (active && request === scanGeneration) scanBusy.value = false
  }
}
function clearScope() {
  if (locked.value) return
  scopedBox.value = null
  barcode.value = ''
  query.value = ''
  void search()
}
function sourceName(row: Match) {
  const path = row.effectiveLocationId ? locationPath(row.effectiveLocationId, props.locations) : 'Location not recorded'
  return row.container ? 'Box ' + row.container.number + (row.container.label ? ' · ' + row.container.label : '') + ' · ' + path : path
}
function makeAction() {
  const selected = item.value
  if (!selected) throw new Error('Choose an item first.')
  if (isCandidate(props.inventory)) {
    const inventory = props.inventory
    const packingSessionId = props.sessionId
    if (!packingSessionId || sessionUnavailable.value) throw new Error('Review the active packing session.')
    const destination = props.box.id
    const placement = source.value?.placement
    if (mode.value === 'move' && (!placement || placement.itemId !== selected.id || placement.containerId === destination ||
        !exactMaximum.value || !eligible.value.some(row => row.placement.id === placement.id && row.placement.version === placement.version)))
      throw new Error('Choose recorded stock outside this box.')
    const amount = parseQuantityEntry(quantity.value, catalogueBasis(selected), entryUnit.value, { max: exactMaximum.value })
    const key = newActionKey()
    if (mode.value === 'add') {
      const body: V2['CreatePackedPlacement'] = { itemId: selected.id, quantity: amount, notes: notes.value.trim() || null, packingSessionId }
      return { send: () => inventory.pack(destination, body, key), label: 'Added ' + packingItemText(amount, selected.name) }
    }
    if (!placement) throw new Error('Choose recorded stock outside this box.')
    const body: V2['TransferPlacement'] = { quantity: amount, containerId: destination, packingSessionId }
    return { send: () => inventory.transfer(placement.id, body, placement.version, key), label: 'Moved ' + packingItemText(amount, selected.name) }
  }
  const inventory = props.inventory
  const amount = Number(quantity.value)
  if (!/^[0-9]+$/.test(quantity.value) || !Number.isSafeInteger(amount) || amount < 1 || amount > maximum.value) {
    throw new Error('Enter a positive whole quantity within the available amount.')
  }
  const packingSessionId = props.sessionId
  if (!packingSessionId || sessionUnavailable.value) throw new Error('Review the active packing session.')
  const key = newActionKey()
  const destination = props.box.id
  if (mode.value === 'add') {
    const body: LocalInventory['CreatePackedPlacement'] = { itemId: selected.id, quantity: amount, notes: notes.value.trim() || null, packingSessionId }
    return { send: () => inventory.pack(destination, body, key), label: 'Added ' + amount + ' × ' + selected.name }
  }
  const placement = source.value?.placement
  if (!placement || placement.itemId !== selected.id || placement.containerId === destination ||
      !eligible.value.some(row => row.placement.id === placement.id && row.placement.version === placement.version)) throw new Error('Choose recorded stock outside this box.')
  const body: LocalInventory['TransferPlacement'] = { quantity: amount, containerId: destination, packingSessionId }
  return { send: () => inventory.transfer(placement.id, body, placement.version, key), label: 'Moved ' + amount + ' × ' + selected.name }
}
function confirmUndo(row: PackingHistory) {
  if (locked.value || row.undoneAt || historyLoading.value) return
  cancelSearchTimer()
  undoChoice.value = row
}
function undoConfirmed() {
  const row = undoChoice.value
  const packingSessionId = props.sessionId
  if (!row || !packingSessionId || pending.value || busy.value || blocked.value || sessionUnavailable.value || props.finishing || props.packingError) return
  const key = newActionKey()
  const body = { packingSessionId }
  pending.value = {
    send: () => props.inventory.undoPackingAddition(row.id, body, key),
    started: Date.now(), undo: true, label: 'Undid ' + packingItemText(row.quantity, row.itemName),
  }
  undoChoice.value = null
  void save()
}
async function save() {
  if (!props.sessionId || sessionUnavailable.value || busy.value || blocked.value || props.finishing || props.packingError || creating.value || photosOpen.value || scanning.value || undoChoice.value) return
  error.value = ''
  const priorUncertain = !!pending.value?.attempted
  if (pending.value) {
    const elapsed = Date.now() - pending.value.started
    if (elapsed < 0 || elapsed >= 23 * 60 * 60 * 1000) {
      blocked.value = true
      error.value = 'The safe retry window ended. Review current inventory before repeating this action.'
      return
    }
  } else {
    try { pending.value = { ...makeAction(), started: Date.now() } }
    catch (cause) { error.value = cause instanceof Error ? cause.message : 'Check item and quantity.'; return }
  }
  busy.value = true
  try {
    const operation = pending.value
    if (!operation) throw new Error('Missing stock operation')
    operation.attempted = true
    await operation.send()
    if (!active) return
    notice.value = operation.undo ? operation.label + '.' : operation.label + ' to Box ' + props.box.number + '.'
    pending.value = null
    query.value = ''
    barcode.value = ''
    resetSelection()
    busy.value = false
    await Promise.all([scopedBox.value ? loadSources() : search(), loadHistory()])
    await nextTick()
    if (active && !locked.value) {
      if (scopedBox.value) sourcePicker.value?.focus()
      else searchInput.value?.focus()
    }
  } catch (cause) {
    if (!active || expired(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === 409 || status === 412 || status === 428) {
      blocked.value = true
      error.value = pending.value?.undo ? 'Undo could not be applied: the inventory or session changed, or the action was already undone. Review current inventory.' : 'The inventory changed or the request conflicts. Review current inventory before repeating it.'
    } else if (priorUncertain || status === undefined || status >= 500) {
      error.value = 'The outcome could not be confirmed. Retry the exact same request or review current inventory.'
    } else {
      pending.value = null
      error.value = cause instanceof LocalApiError ? cause.message : 'Unable to save.'
    }
  } finally { if (active) busy.value = false }
}
onMounted(() => { void search(); void loadHistory(); searchInput.value?.focus() })
onBeforeUnmount(() => { active = false; cancelSearchTimer(); cancelSourceTimer(); ++queryGeneration; ++sourceGeneration; ++historyGeneration; ++scanGeneration })
</script>

<template>
  <section class="detail local-quick-pack" aria-label="Quick packing">
    <div class="quick-pack-heading">
      <div class="box-number-large">{{ box.number }}</div>
      <div><div class="eyebrow">ACTIVE PACKING BOX</div><h2>Packing Box {{ box.number }}</h2><p>{{ box.label || 'Untitled box' }} · {{ box.locationId ? locationPath(box.locationId, locations) : 'Location not assigned' }}</p></div>
    </div>
    <p v-if="packingError" class="alert" role="alert">{{ packingError }} <button type="button" class="small-action" @click="emit('review')">Review current inventory</button></p>
    <p v-if="notice" class="quick-pack-confirmation" role="status"><LocalIcon name="box" /> {{ notice }}</p>
    <fieldset :disabled="locked" class="quick-pack-fields">
      <LocalChoiceButtons :model-value="mode" label="Packing action" :options="[{ value: 'add', label: 'Add unrecorded stock' }, { value: 'move', label: 'Move existing stock' }]" @update:model-value="chooseMode" />
      <p class="subtle">{{ mode === 'add' ? 'Adds to inventory totals. Use only for items not already recorded.' : 'Moves recorded quantities into this box without changing the total.' }}</p>
      <LocalRecordPicker v-if="!scopedBox" id="movement-item" ref="searchInput" label="Item" :query="query" :selected-id="item?.id" :loading="searching" :disabled="locked"
        :options="options.map(row => ({ id: row.id, label: row.name, detail: [row.upc, row.category, candidate ? catalogueBasis(row) : ''].filter(Boolean).join(' · ') }))"
        placeholder="Search or select by name, UPC or category" scannable @scan="openScanner" @query="queryChanged" @choose="chooseItem" @search="search()">
        <template #results>
          <p v-if="searchError" role="alert">{{ searchError }} <button type="button" class="small-action" @click="search()">Retry</button></p>
          <LocalPageNav v-if="catalogue" :meta="catalogue.meta" label="Item matches" :busy="searching" @page="search($event, submitted)" />
          <p v-if="barcode" class="subtle">Exact barcode: {{ barcode }}</p>
          <p v-if="catalogue && !catalogue.data.length" class="subtle">No matching items.</p>
          <button v-if="mode === 'add' && catalogue && !searching" type="button" class="small-action" @click="openCreation">+ New item{{ query.trim() && !item ? ': ' + query.trim() : '' }}</button>
        </template>
      </LocalRecordPicker>
      <div v-if="scopedBox" class="local-form-actions" aria-label="Stock box filter">
        <strong>Stock in Box {{ scopedBox.number }} · {{ scopedBox.label || 'Untitled box' }}</strong>
        <button type="button" class="small-action" @click="clearScope">Clear box filter</button>
        <button type="button" class="small-action" aria-label="Scan another code" @click="openScanner"><LocalIcon name="qr" /></button>
      </div>
      <div v-if="item" class="local-form-actions">
        <button type="button" class="small-action" @click="openPhotos"><LocalIcon name="items" /> Item photos</button>
      </div>
      <LocalRecordPicker v-if="(item || scopedBox) && mode === 'move'" id="quick-pack-source" ref="sourcePicker"
        label="Choose where to move from" :query="sourceQuery" :selected-id="source?.placement.id"
        :options="eligible.map(row => ({ id: row.placement.id, label: sourceText(row),
          detail: packingAmountText(row.placement.quantity) + ' available' + (row.placement.locationNote ? ' · ' + row.placement.locationNote : '') + (row.item.upc ? ' · UPC ' + row.item.upc : '') }))"
        :loading="sourceLoading" :disabled="locked" scannable placeholder="Search product, box, location or notes"
        @query="sourceChanged" @choose="chooseSource" @search="searchSources" @scan="openScanner">
        <template #results>
          <p v-if="sourceExact" class="subtle">Exact barcode in this box: {{ sourceExact }}</p>
          <p v-if="sourceError" role="alert">{{ sourceError }} <button type="button" class="small-action" @click="loadSources(1)">Retry</button></p>
          <template v-if="sources && !sourceLoading">
            <p v-if="!eligible.length" class="subtle">{{ sources.first === 1 && sources.last >= sources.pages ? 'No matching movable stock in this scope.' : 'No matching movable stock on these source pages.' }} Stock already in this box is excluded.</p>
            <nav v-if="sources.pages > 1" class="local-pages" aria-label="Stock sources pages">
              <button type="button" class="small-action" :disabled="sources.first <= 1" @click="previousSources">Previous</button>
              <span class="subtle">Source {{ sources.first === sources.last ? 'page ' + sources.first : 'pages ' + sources.first + '–' + sources.last }} of {{ sources.pages }}</span>
              <button type="button" class="small-action" :disabled="sources.last >= sources.pages" @click="nextSources">Next</button>
            </nav>
            <button v-if="sourceTerm || sourceExact" type="button" class="small-action" @click="sourceChanged(''); searchSources()">Clear stock search</button>
          </template>
        </template>
      </LocalRecordPicker>
      <p v-if="source" class="subtle">Selected: {{ sourceText(source) }} · {{ packingAmountText(source.placement.quantity) }} available</p>
      <form class="quick-pack-stock-form" @submit.prevent="save">
        <template v-if="candidate && item">
          <LocalChoiceButtons v-if="unitOptions.length > 1" label="Entry unit" :model-value="entryUnit"
            :options="unitOptions" :disabled="locked || mode === 'move' && !source" @update:model-value="chooseEntryUnit" />
          <LocalQuantityInput id="movement-quantity" v-model="quantity" :label="mode === 'add' ? 'Quantity to add' : 'Quantity to move'"
            :basis="basis" :unit="entryUnit" :max="exactMaximum" :disabled="locked || mode === 'move' && !source" />
        </template>
        <template v-else-if="!candidate">
          <label for="movement-quantity">Quantity {{ mode === 'add' ? 'to add' : 'to move' }}</label>
          <LocalNumberStepper id="movement-quantity" v-model="quantity" label="quantity" :max="maximum" :digits="2" :disabled="locked || maximum < 1" />
        </template>
        <details v-if="mode === 'add'"><summary>Notes (optional)</summary><textarea id="movement-notes" v-model="notes" maxlength="2000" rows="2" aria-label="Packing notes" /></details>
        <button type="submit" :class="mode === 'add' ? 'local-scan-action' : 'local-primary'" :disabled="!item || mode === 'move' && !source">{{ mode === 'add' ? 'Add items to box' : 'Move items to box' }}</button>
      </form>
    </fieldset>
    <LocalCodePicker v-if="scanning" :busy="scanBusy" :error="scanError" @code="scan" @close="closeScanner" />
    <LocalPackingItemCreate v-if="creating" :inventory="inventory" :initial-name="barcode ? '' : query.trim()" :initial-upc="barcode" :lock-upc="!!barcode"
      @created="created" @cancel="creating = false" @review="reviewCreation" @expired="emit('expired')" />
    <section v-if="photosOpen && item" class="quick-pack-photo-panel" aria-label="Packing item photographs">
      <h3>{{ item.name }} — photographs</h3>
      <p class="subtle">Photographs are attached to the item definition, not to a stock count. Use the existing shared library or upload a new image.</p>
      <LocalMediaGallery :key="item.id" kind="item" :resource-id="item.id" :resource-title="item.name" :inventory="inventory"
        @editing="photoEditing = $event" @expired="emit('expired')" />
      <button type="button" class="local-primary" :disabled="photoEditing" @click="closePhotos">Back to packing</button>
    </section>
    <section class="quick-pack-history" aria-label="Packing additions">
      <h3>Recent additions <span v-if="history" class="subtle">· {{ history.meta.totalCount }} actions</span></h3>
      <p class="subtle">Confirmed actions in this session, not current box contents.</p>
      <p v-if="historyLoading" role="status">Loading packing history…</p>
      <p v-if="historyError" role="alert">{{ historyError }}
        <button v-if="sessionUnavailable" type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current inventory</button>
        <button v-else type="button" class="small-action" :disabled="busy" @click="loadHistory()">Retry history</button>
      </p>
      <p v-if="history && !history.data.length" class="subtle">No confirmed additions in this session yet.</p>
      <ul v-if="history?.data.length" class="results-list">
        <li v-for="row in history.data" :key="row.id">
          <div class="result-info"><strong>{{ typeof row.quantity === 'number' ? row.itemName + ' × ' + row.quantity : packingItemText(row.quantity, row.itemName) }}</strong>
            <span>{{ row.kind === 'acquire' ? 'Added unrecorded stock' : 'Moved existing stock' }}</span>
            <span v-if="row.undoneAt" class="subtle">Undone {{ new Date(row.undoneAt).toLocaleString() }}</span></div>
          <time :datetime="row.occurredAt">{{ new Date(row.occurredAt).toLocaleString() }}</time>
          <button v-if="!row.undoneAt" type="button" class="small-action" :aria-label="'Undo ' + (typeof row.quantity === 'number' ? row.itemName + ' × ' + row.quantity : packingItemText(row.quantity, row.itemName))" :disabled="locked || historyLoading" @click="confirmUndo(row)">Undo</button>
        </li>
      </ul>
      <LocalPageNav v-if="history" :meta="history.meta" label="Packing history" :busy="historyLoading || busy" @page="loadHistory" />
    </section>
    <LocalModal v-if="undoChoice" title="Undo packing action" @close="undoChoice = null">
      <p>Undo {{ packingItemText(undoChoice.quantity, undoChoice.itemName) }}?</p>
      <p class="subtle">{{ undoChoice.kind === 'acquire' ? 'This removes the newly recorded quantity, not the catalogue item or its photographs.' : 'This returns the recorded quantity to its original placement without changing total stock.' }} Only unchanged stock can be reversed. Make sure the physical items match the correction.</p>
      <div class="local-form-actions">
        <button type="button" class="local-primary" @click="undoConfirmed">Confirm undo</button>
        <button type="button" class="small-action" @click="undoChoice = null">Keep action</button>
      </div>
    </LocalModal>
    <p v-if="error" class="alert" role="alert">{{ error }}</p>
    <div class="local-form-actions" v-if="pending || blocked">
      <button v-if="!blocked" type="button" class="local-primary" :disabled="busy" @click="save">{{ busy ? 'Saving…' : 'Retry same request' }}</button>
      <button type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current inventory</button>
    </div>
    <p v-if="pending || blocked" class="subtle">Leaving discards the in-memory retry key. Review inventory before repeating an uncertain action.</p>
    <div v-else class="local-form-actions quick-pack-footer">
      <button type="button" class="small-action" :disabled="busy || finishing || creating || photosOpen || scanning || !!undoChoice" @click="emit('cancel')">Cancel</button>
      <button type="button" class="small-action" :disabled="busy || finishing || !!packingError || creating || photosOpen || scanning || sessionUnavailable || !!undoChoice" @click="emit('finish')">{{ finishing ? 'Finishing…' : 'Finish packing' }}</button>
      <span class="subtle">Cancel pauses packing. Saved stock stays in the box.</span>
    </div>
  </section>
</template>
