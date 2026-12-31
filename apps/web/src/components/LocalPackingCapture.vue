<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, catalogueBasis, assertPackingItem, assertPackingMatch, packingAmountText,
  type PackingAmount, type PackingClient, type PackingItem, type PackingMatch } from '../packingQuantity'
import { entryUnits, parseQuantityEntry, convertQuantityEntry, compareQuantities, type CanonicalQuantity, type EntryUnit, type QuantityBasis } from '../quantity'
import { buildCaptureRows, rowEffect, type CaptureRow, type CaptureSaved, type CaptureStart } from '../packingRows'
import { encodePhoto, PACKING_PHOTO, photoDecodeError } from '../imageUpload'
import { isLabelCode } from '../labelCode'
import { isStoredBarcode, hasTypeBarcode } from '../productBarcode'
import { lookupMatches, suggestionName, useBarcodeSuggestions, type Suggestion } from '../barcodeSuggestions'
import BarcodeSuggestionCard from './BarcodeSuggestionCard.vue'
import { usePackingStore } from '../stores/packing'
import { suggestedBox, type SessionBox } from '../packingSession'
import type { PackingHistory } from '../packingQuantity'
import BoxPackingBadges from './BoxPackingBadges.vue'
import { usePackingWrite, conflictMessage, type PackingOperation } from '../composables/usePackingWrite'
import { useWorkInProgress } from '../composables/useWorkInProgress'
import BottomSheet from './ui/BottomSheet.vue'
import SearchField from './ui/SearchField.vue'
import LocalPageNav from './LocalPageNav.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import LocalQuantityInput from './LocalQuantityInput.vue'
import LocalQuantityBasis from './LocalQuantityBasis.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalCodePicker from './LocalCodePicker.vue'

type Box = LocalInventory['Container']
type Location = LocalInventory['Location']
type StockMeta = { kind: 'acquire' | 'transfer'; item: PackingItem; amount: PackingAmount; boxId: string; wasClosed: boolean }

const props = defineProps<{
  box: Box
  sessionId: string | null
  sessionLocked: boolean
  inventory: PackingClient
  locations: Location[]
  areaId: string | null
  openBoxes?: readonly SessionBox[]
  history?: readonly PackingHistory[]
  start: CaptureStart
  photoFile: File | null
}>()
const emit = defineEmits<{ close: []; pause: []; saved: [CaptureSaved]; created: [PackingItem]; writing: [boolean]; review: []; expired: [] }>()

let active = true
const candidate = computed(() => isCandidate(props.inventory))
const step = ref<'photo' | 'what'>(props.start === 'add' ? 'photo' : 'what')
const photo = ref<string | null>(null)
const photoMessage = ref('')
const preparing = ref(false)
const field = ref<InstanceType<typeof SearchField> | null>(null)

// "What is it?" search state.
const query = ref('')
const barcode = ref('')
const lookup = useBarcodeSuggestions()
const { loading: lookingUp, cards: barcodeCards } = lookup
let lookedUp = ''
watch(barcode, () => { lookup.cancel(); lookedUp = '' }, { flush: 'sync' })
const scopedBox = shallowRef<Box | null>(null)
const types = shallowRef<PackingItem[]>([])
const stock = shallowRef<PackingMatch[]>([])
const typeMeta = shallowRef<LocalInventory['PageMeta'] | null>(null)
// Scoped box reads are server pages; read at most four per batch and never
// claim the whole box is empty from one batch.
const scopePages = shallowRef<{ first: number; last: number; pages: number } | null>(null)
const loading = ref(false)
const searchError = ref('')
let searchGeneration = 0
let searchTimer: ReturnType<typeof setTimeout> | undefined
const rows = computed(() => buildCaptureRows({ stock: stock.value, types: types.value, typed: query.value,
  activeBoxId: props.box.id, areaId: props.areaId, locations: props.locations }))

// The tapped row is the decision; nothing is selected implicitly.
const selected = shallowRef<CaptureRow | null>(null)
const createdItem = shallowRef<PackingItem | null>(null)
const chosenBox = ref<string | null>(null)
const sourceBoxId = computed(() => selected.value?.kind === 'stock' ? selected.value.match.placement.containerId : null)
const intoBoxId = computed(() => {
  const available = (props.openBoxes ?? []).filter(entry => entry.box.id !== sourceBoxId.value)
  if (chosenBox.value && available.some(entry => entry.box.id === chosenBox.value)) return chosenBox.value
  return suggestedBox(props.history ?? [], selectedItem.value?.category ?? null, available, props.box.id)
})
watch(selected, () => { chosenBox.value = null }, { flush: 'sync' })
const quantity = ref('1')
const notes = ref('')
const basis = ref<QuantityBasis>('count')
const entryUnit = ref<EntryUnit>('count')
const stage = ref<'create' | 'stock'>('stock')
let createBody: LocalInventory['CreateCatalogueItem'] | null = null
let createBasis: QuantityBasis | undefined
let stockMeta: StockMeta | null = null

const write = usePackingWrite({
  isActive: () => active,
  inventory: () => props.inventory,
  conflict: () => stage.value === 'create'
    ? 'Creation could not be confirmed. Review existing items before creating another.' : conflictMessage,
})
const { busy: writing, pending, blocked, error } = write
watch(writing, value => emit('writing', value))

// Scanner (bottom-bar Scan, or the scan button inside "What is it?").
const scanning = ref(props.start === 'scan')
const scanBusy = ref(false)
const scanError = ref('')
let scanGeneration = 0

const locked = computed(() => writing.value || !!pending.value || blocked.value ||
  props.sessionLocked || !props.sessionId || scanning.value || preparing.value)
const closeBlocked = computed(() => writing.value || !!pending.value || blocked.value || scanBusy.value)

const selectedItem = computed<PackingItem | null>(() => {
  const row = selected.value
  if (!row) return null
  return row.kind === 'stock' ? row.match.item : row.kind === 'type' ? row.item : null
})
const quantityBasis = computed<QuantityBasis>(() => {
  if (!candidate.value) return 'count'
  const item = selectedItem.value
  return item ? catalogueBasis(item) : basis.value
})
const unitOptions = computed(() => entryUnits[quantityBasis.value].map(unit => ({ value: unit, label: unit === 'count' ? 'Count' : unit })))
watch(quantityBasis, value => { entryUnit.value = value }, { flush: 'sync' })
const legacyMaximum = computed(() => {
  const row = selected.value
  if (row?.kind !== 'stock') return 2147483647
  const amount = row.match.placement.quantity
  return typeof amount === 'number' ? amount : 0
})
const exactMaximum = computed<CanonicalQuantity | undefined>(() => {
  const row = selected.value
  const amount = row?.kind === 'stock' ? row.match.placement.quantity : undefined
  return amount !== undefined && typeof amount !== 'number' ? amount : undefined
})

function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    emit('expired')
    return true
  }
  return false
}

// Photo: camera first, resized on the device before any upload.
async function processFile(file: File) {
  preparing.value = true
  photoMessage.value = ''
  try {
    const encoded = await encodePhoto(file, PACKING_PHOTO)
    if (!active) return
    photo.value = encoded
  } catch {
    if (!active) return
    photo.value = null
    photoMessage.value = photoDecodeError
  } finally {
    if (active) {
      preparing.value = false
      step.value = 'what'
      await nextTick()
      field.value?.focus()
    }
  }
}
function chosen(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file && !locked.value) void processFile(file)
}
watch(() => props.photoFile, file => { if (file) void processFile(file) })
async function skipPhoto() {
  photo.value = null
  photoMessage.value = ''
  step.value = 'what'
  await nextTick()
  field.value?.focus()
}

function validateItem(row: PackingItem) {
  if (row.groupId !== props.box.groupId) throw new Error('Unexpected catalogue scope')
  assertPackingItem(row, candidate.value)
}
function validateMatch(row: PackingMatch, scope: Box | null, itemId?: string) {
  assertPackingMatch(row, candidate.value)
  if (row.item.groupId !== props.box.groupId || row.placement.groupId !== props.box.groupId ||
      row.item.id !== row.placement.itemId || (itemId && row.item.id !== itemId) ||
      (row.container && (row.container.id !== row.placement.containerId || row.container.groupId !== props.box.groupId)) ||
      (scope && row.placement.containerId !== scope.id)) throw new Error('Unexpected source stock')
}
function matchesTerm(row: PackingMatch, term: string, code: string) {
  if (code) return hasTypeBarcode(row.item, code)
  const words = term.toLowerCase().split(/\s+/).filter(Boolean)
  const haystack = [row.item.name, row.item.upc, row.item.category, row.placement.locationNote, row.placement.notes]
    .filter(Boolean).join(' ').toLowerCase()
  return words.every(word => haystack.includes(word))
}
function cancelSearchTimer() {
  if (searchTimer !== undefined) clearTimeout(searchTimer)
  searchTimer = undefined
}
async function search(page = 1) {
  cancelSearchTimer()
  if (locked.value) return
  const request = ++searchGeneration
  const term = query.value.trim()
  const code = barcode.value
  const scope = scopedBox.value
  selected.value = null
  loading.value = true
  searchError.value = ''
  try {
    let barcodeHasStock = false
    let nextTypes: PackingItem[] = []
    let nextStock: PackingMatch[] = []
    let meta: LocalInventory['PageMeta'] | null = null
    let nextPages: { first: number; last: number; pages: number } | null = null
    if (scope) {
      // A scanned box: list that box's actual stock, one batch of pages.
      let last = page
      let pages = page
      for (let number = page; number < page + 4; number++) {
        const response = await props.inventory.containerStock(scope.id, { page: number, pageSize: 50 })
        if (!active || request !== searchGeneration) return
        for (const row of response.data) {
          validateMatch(row, scope)
          if (matchesTerm(row, term, code)) nextStock.push(row)
        }
        last = number
        pages = Math.max(1, Math.ceil(response.meta.totalCount / response.meta.pageSize))
        if (number >= pages) break
      }
      nextPages = { first: page, last, pages }
    } else if (code && !term) {
      // Exact product barcode: matching types, plus their recorded stock.
      const response = await props.inventory.catalogueByBarcode({ q: code, page, pageSize: 16 })
      if (!active || request !== searchGeneration) return
      for (const row of response.data) {
        validateItem(row)
        if (!hasTypeBarcode(row, code)) throw new Error('Unexpected barcode match')
      }
      nextTypes = response.data
      meta = response.meta
      for (const item of nextTypes.slice(0, 5)) {
        const placements = await props.inventory.itemPlacements(item.id, { page: 1, pageSize: 50 })
        if (!active || request !== searchGeneration) return
        for (const row of placements.data) validateMatch(row, null, item.id)
        if (placements.meta.totalCount > 0) barcodeHasStock = true
        nextStock.push(...placements.data)
      }
    } else {
      const [catalogue, matches] = await Promise.all([
        props.inventory.catalogue({ page, pageSize: 16, ...(term ? { q: term } : {}) }),
        term && page === 1 ? props.inventory.search({ q: term, page: 1, pageSize: 50 }) : Promise.resolve(null),
      ])
      if (!active || request !== searchGeneration) return
      for (const row of catalogue.data) validateItem(row)
      nextTypes = catalogue.data
      meta = catalogue.meta
      if (matches) {
        for (const row of matches.data) validateMatch(row, null)
        nextStock = matches.data
      } else if (page > 1) nextStock = stock.value
    }
    types.value = nextTypes
    stock.value = nextStock
    typeMeta.value = meta
    scopePages.value = nextPages
    if (code && !term && !scope && meta?.totalCount === 0 && lookedUp !== code) {
      lookedUp = code
      loading.value = false
      const answer = await lookup.lookup(props.inventory, code)
      if (!active || request !== searchGeneration || query.value || barcode.value !== code) return
      if (answer && (answer.household.typeCount || answer.household.types.length)) {
        for (const row of answer.household.types) {
          validateItem(row)
          if (!lookupMatches(row, code)) throw new Error('Unexpected barcode match')
        }
        const ids = new Set(answer.household.types.map(row => row.id))
        const matchedStock = answer.household.stock.filter(row => ids.has(row.item.id))
        for (const row of matchedStock) validateMatch(row, null)
        types.value = answer.household.types
        stock.value = matchedStock
        typeMeta.value = null
      }
    }
    if (code && !term && !scope && meta?.totalCount === 1 && nextTypes.length === 1 && nextStock.length === 0 && !barcodeHasStock) {
      const item = nextTypes[0]!
      selected.value = { kind: 'type', id: 'type:' + item.id, item, label: item.name + ' · add another' }
      quantity.value = '1'
      notes.value = ''
      entryUnit.value = quantityBasis.value
    }
  } catch (cause) {
    if (!active || request !== searchGeneration || expired(cause)) return
    types.value = []
    stock.value = []
    typeMeta.value = null
    scopePages.value = null
    searchError.value = scope ? 'Recorded stock could not be loaded. Try again.' : 'Item search failed. Try again.'
  } finally { if (active && request === searchGeneration) loading.value = false }
}
function queryChanged(value: string) {
  if (locked.value) return
  lookup.cancel()
  query.value = value
  selected.value = null
  ++searchGeneration
  loading.value = true
  cancelSearchTimer()
  searchTimer = setTimeout(() => { if (active) void search() }, 250)
}
function submitSearch() {
  if (barcode.value && !query.value.trim() && lookedUp === barcode.value) return
  if (!locked.value && !scopedBox.value && isStoredBarcode(query.value.trim())) {
    barcode.value = query.value.trim()
    query.value = ''
    lookedUp = ''
  }
  void search()
}
function chooseSuggestion(suggestion: Suggestion) {
  if (locked.value || !barcode.value || query.value || lookingUp.value) return
  const name = suggestionName(suggestion)
  selected.value = { kind: 'new', id: 'new', name, label: '+ New item: ' + name }
  quantity.value = '1'
  notes.value = ''
  entryUnit.value = quantityBasis.value
  field.value?.close()
  void nextTick(() => document.getElementById('capture-new-name')?.focus())
}
function editNewName(event: Event) {
  if (locked.value || selected.value?.kind !== 'new') return
  const name = (event.target as HTMLInputElement).value
  const destination = chosenBox.value
  selected.value = { kind: 'new', id: 'new', name, label: '+ New item: ' + name }
  chosenBox.value = destination
}
function clearBarcode() {
  if (locked.value) return
  barcode.value = ''
  void search()
}
function clearScope() {
  if (locked.value) return
  scopedBox.value = null
  void search()
}

function choose(id: string) {
  if (locked.value || loading.value) return
  const row = rows.value.find(entry => entry.id === id) ?? null
  selected.value = row
  quantity.value = '1'
  notes.value = ''
  error.value = ''
  entryUnit.value = quantityBasis.value
  const max = exactMaximum.value
  if (candidate.value && max && compareQuantities(parseQuantityEntry('1', quantityBasis.value, quantityBasis.value), max) > 0) {
    quantity.value = max.amount
  }
}
function chooseEntryUnit(unit: EntryUnit) {
  if (locked.value || unit === entryUnit.value) return
  try {
    quantity.value = convertQuantityEntry(quantity.value, quantityBasis.value, entryUnit.value, unit, { max: exactMaximum.value })
    entryUnit.value = unit
    error.value = ''
  } catch {
    error.value = 'This quantity cannot be represented exactly in that unit. Edit the quantity before changing units.'
  }
}

function sessionToken() {
  const token = props.sessionId
  if (!token || props.sessionLocked) throw new Error('Review the active packing session.')
  return token
}
function createOperation(row: Extract<CaptureRow, { kind: 'new' }>): PackingOperation {
  const name = row.name.trim()
  if (!name || name.length > 200) throw new Error('Enter an item name up to 200 characters.')
  sessionToken()
  const body: LocalInventory['CreateCatalogueItem'] = { name, upc: barcode.value || null, category: null }
  const key = newActionKey()
  const inventory = props.inventory
  createBody = body
  if (isCandidate(inventory)) {
    const quantityUnit = basis.value
    createBasis = quantityUnit
    return { kind: 'create', pathIds: [], body: { ...body, quantityUnit }, ifMatch: null, idempotencyKey: key, label: 'Created ' + name }
  }
  createBasis = undefined
  return { kind: 'create', pathIds: [], body, ifMatch: null, idempotencyKey: key, label: 'Created ' + name }
}
// Mirrors the existing quick-pack validation: exact source version, never the
// active box, positive amount within what that placement holds.
function stockOperation(row: CaptureRow, item: PackingItem): PackingOperation {
  const packingSessionId = sessionToken()
  const destination = intoBoxId.value
  if (props.openBoxes?.length && !props.openBoxes.some(entry => entry.box.id === destination))
    throw new Error('Choose an open box.')
  const wasClosed = props.openBoxes?.find(entry => entry.box.id === destination)?.state === 'closed'
  const key = newActionKey()
  const notesText = row.kind === 'stock' ? null : notes.value.trim() || null
  if (notesText && notesText.length > 2000) throw new Error('Notes can be up to 2000 characters.')
  const source = row.kind === 'stock' ? row.match.placement : null
  if (source && (source.itemId !== item.id || source.containerId === destination ||
      !stock.value.some(entry => entry.placement.id === source.id && entry.placement.version === source.version)))
    throw new Error('Choose recorded stock outside this box.')
  const inventory = props.inventory
  if (isCandidate(inventory)) {
    const max = source ? source.quantity : undefined
    if (source && (max === undefined || typeof max === 'number')) throw new Error('Choose recorded stock outside this box.')
    const amount = parseQuantityEntry(quantity.value, catalogueBasis(item), entryUnit.value,
      { max: typeof max === 'number' ? undefined : max })
    if (source) {
      const body: V2['TransferPlacement'] = { quantity: amount, containerId: destination, packingSessionId }
      stockMeta = { kind: 'transfer', item, amount, boxId: destination, wasClosed }
      return { kind: 'transfer', pathIds: [source.id], body, ifMatch: source.version, idempotencyKey: key, label: 'Moved ' + item.name }
    }
    const body: V2['CreatePackedPlacement'] = { itemId: item.id, quantity: amount, notes: notesText, packingSessionId }
    stockMeta = { kind: 'acquire', item, amount, boxId: destination, wasClosed }
    return { kind: 'acquire', pathIds: [destination], body, ifMatch: null, idempotencyKey: key, label: 'Added ' + item.name }
  }
  const amount = Number(quantity.value)
  const maximum = source ? (typeof source.quantity === 'number' ? source.quantity : 0) : 2147483647
  if (!/^[0-9]+$/.test(quantity.value) || !Number.isSafeInteger(amount) || amount < 1 || amount > maximum)
    throw new Error('Enter a positive whole quantity within the available amount.')
  if (source) {
    const body: LocalInventory['TransferPlacement'] = { quantity: amount, containerId: destination, packingSessionId }
    stockMeta = { kind: 'transfer', item, amount, boxId: destination, wasClosed }
    return { kind: 'transfer', pathIds: [source.id], body, ifMatch: source.version, idempotencyKey: key, label: 'Moved ' + item.name }
  }
  const body: LocalInventory['CreatePackedPlacement'] = { itemId: item.id, quantity: amount, notes: notesText, packingSessionId }
  stockMeta = { kind: 'acquire', item, amount, boxId: destination, wasClosed }
  return { kind: 'acquire', pathIds: [destination], body, ifMatch: null, idempotencyKey: key, label: 'Added ' + item.name }
}

// Settling a save emits `saved`, and the packing screen starts its own work
// before that returns, so the two overlap without a gap.
const wholeSave = useWorkInProgress()
function save() { return wholeSave(sendSave) }
async function sendSave() {
  if (writing.value || blocked.value || props.sessionLocked) return
  if (pending.value) return void await settle(await write.run())
  const row = selected.value
  if (!row) return
  chosenBox.value = intoBoxId.value
  if (row.kind === 'new') {
    stage.value = 'create'
    return void await settle(await write.run(() => createOperation(row)))
  }
  stage.value = 'stock'
  await settle(await write.run(() => stockOperation(row, row.kind === 'stock' ? row.match.item : row.item)))
}
async function settle(outcome: Awaited<ReturnType<typeof write.run>>) {
  if (outcome.status === 'expired') { active = false; emit('expired'); return }
  if (outcome.status !== 'done' || !active) return
  if (stage.value === 'create') {
    const created = (outcome.result as { data: PackingItem }).data
    const body = createBody
    if (!body || created.groupId !== props.inventory.groupId || !created.id || created.name !== body.name ||
        created.upc !== body.upc || created.category !== body.category ||
        (createBasis !== undefined && catalogueBasis(created) !== createBasis)) {
      blocked.value = true
      usePackingStore().setPending(null, true)
      error.value = 'Creation response did not match the requested item. Review existing items.'
      return
    }
    createdItem.value = created
    emit('created', created)
    // The item now exists. Select it explicitly as "add another" so a
    // retry after a definite failure never creates a second definition.
    const row: CaptureRow = { kind: 'type', id: 'type:' + created.id, item: created, label: created.name + ' · add another' }
    const into = intoBoxId.value
    selected.value = row
    chosenBox.value = into
    stage.value = 'stock'
    await settle(await write.run(() => stockOperation(row, created)))
    return
  }
  const meta = stockMeta
  if (!meta) return
  emit('saved', { ...meta, photo: photo.value, created: createdItem.value?.id === meta.item.id })
}

// Scan: product barcode → exact lookup; another box's QR → that box's stock.
function openScanner() {
  if (locked.value) return
  lookup.cancel()
  cancelSearchTimer()
  scanError.value = ''
  scanning.value = true
}
function closeScanner() {
  if (scanBusy.value) return
  ++scanGeneration
  scanning.value = false
  void nextTick(() => field.value?.focus())
}
async function scan(code: string) {
  if (!scanning.value || scanBusy.value) return
  scanError.value = ''
  const request = ++scanGeneration
  if (!isLabelCode(code)) {
    if (!isStoredBarcode(code)) { scanError.value = 'Enter a numeric product barcode.'; return }
    // Inside a scanned box the barcode filters that box's stock only.
    scanning.value = false
    barcode.value = code
    lookedUp = ''
    query.value = ''
    void search()
    await nextTick()
    field.value?.focus()
    return
  }
  scanBusy.value = true
  try {
    const result = await props.inventory.resolveLabel(code)
    if (!active || request !== scanGeneration) return
    if (result.data.kind !== 'container') { scanError.value = 'Scan a box label or a product barcode.'; return }
    const found = result.data.container
    if (found.groupId !== props.box.groupId || code !== 'boxtrack:v1:' + found.groupId + ':container:' + found.id) {
      scanError.value = 'Choose a box in this inventory.'
      return
    }
    if (found.id === props.box.id) { scanError.value = "That's the box you're packing. Scan the box you're taking items from."; return }
    scopedBox.value = found
    barcode.value = ''
    query.value = ''
    scanning.value = false
    await search()
    await nextTick()
    field.value?.focus()
  } catch (cause) {
    if (active && request === scanGeneration && !expired(cause)) scanError.value = 'Box label could not be resolved in this inventory.'
  } finally {
    if (active && request === scanGeneration) scanBusy.value = false
  }
}

function close() {
  if (!closeBlocked.value) emit('close')
}
onMounted(() => {
  void search()
  if (step.value === 'what' && !scanning.value) void nextTick(() => field.value?.focus())
})
onBeforeUnmount(() => {
  active = false
  cancelSearchTimer()
  ++searchGeneration
  ++scanGeneration
  emit('writing', false)
})
defineExpose({ processFile })
</script>

<template>
  <BottomSheet :open="true" title="Add item" :close-blocked="closeBlocked" packing-navigation @close="close">
    <section class="comb-capture" aria-label="Quick capture">
      <div v-if="step === 'photo'" class="comb-capture-photo">
        <p class="subtle">Take a photo first, or skip it.</p>
        <label class="comb-capture-camera local-scan-action" for="capture-camera">Take photo</label>
        <input id="capture-camera" class="comb-visually-hidden" type="file" accept="image/*" capture="environment" :disabled="preparing" @change="chosen" />
        <button type="button" class="small-action comb-capture-skip" :disabled="preparing" @click="skipPhoto">Skip photo</button>
        <p v-if="preparing" role="status">Preparing photo…</p>
      </div>
      <template v-else>
        <div class="comb-capture-photo-row">
          <img v-if="photo" class="comb-capture-thumb" :src="'data:image/jpeg;base64,' + photo" alt="Photo to attach" />
          <span v-else class="subtle">No photo</span>
          <label class="small-action" for="capture-camera">{{ photo ? 'Retake' : 'Add photo' }}</label>
          <input id="capture-camera" class="comb-visually-hidden" type="file" accept="image/*" capture="environment" :disabled="locked" @change="chosen" />
          <button v-if="photo" type="button" class="small-action" :disabled="locked" @click="photo = null">Remove photo</button>
        </div>
        <p v-if="preparing" role="status">Preparing photo…</p>
        <p v-if="photoMessage" class="subtle" role="status">{{ photoMessage }}</p>
        <div v-if="scopedBox" class="comb-capture-scope" aria-label="Stock box filter">
          <strong>Stock in Box {{ scopedBox.number }} · {{ scopedBox.label || 'Untitled box' }}</strong>
          <button type="button" class="small-action" :disabled="locked" @click="clearScope">Clear box filter</button>
        </div>
        <div v-if="barcode" class="comb-capture-scope" aria-label="Barcode filter">
          <span>Barcode {{ barcode }}</span>
          <button type="button" class="small-action" :disabled="locked" @click="clearBarcode">Clear barcode</button>
        </div>
        <SearchField id="capture-what" ref="field" label="What is it?" :query="query" :selected-id="selected?.id" :loading="loading" :disabled="locked"
          :options="rows.map(row => ({ id: row.id, label: row.label, detail: rowEffect(row) }))"
          :inline-results="!!barcode && !query.trim() && !scopedBox && !selected && !types.length && !loading && !searchError"
          placeholder="Name, barcode or category" scannable @scan="openScanner" @query="queryChanged" @choose="choose" @search="submitSearch">
          <template #results>
            <p v-if="searchError" role="alert">{{ searchError }} <button type="button" class="small-action" @click="search()">Retry</button></p>
            <LocalPageNav v-if="typeMeta" :meta="typeMeta" label="Item matches" :busy="loading" @page="search($event)" />
            <template v-if="scopedBox && scopePages && !loading">
              <p v-if="!rows.some(row => row.kind === 'stock')" class="subtle">{{ scopePages.first === 1 && scopePages.last >= scopePages.pages ? 'No matching stock in this box.' : 'No matching stock on these box pages.' }}</p>
              <nav v-if="scopePages.pages > 1" class="local-pages" aria-label="Box stock pages">
                <button type="button" class="small-action" :disabled="scopePages.first <= 1" @click="search(Math.max(1, scopePages.first - 4))">Previous</button>
                <span class="subtle">Box {{ scopePages.first === scopePages.last ? 'page ' + scopePages.first : 'pages ' + scopePages.first + '–' + scopePages.last }} of {{ scopePages.pages }}</span>
                <button type="button" class="small-action" :disabled="scopePages.last >= scopePages.pages" @click="search(scopePages.last + 1)">Next</button>
              </nav>
            </template>

            <template v-if="barcode && !query.trim() && !scopedBox && !selected && !types.length && !loading && !searchError">
              <p v-if="lookingUp" role="status">Looking up…</p>
              <BarcodeSuggestionCard v-for="(suggestion, index) in barcodeCards" :key="index" :suggestion="suggestion" :disabled="locked" @create="chooseSuggestion(suggestion)" />
              <p class="subtle">Type a name</p>
            </template>
          </template>
        </SearchField>
        <div v-if="selected && openBoxes?.length" class="comb-open-boxes" aria-label="Into box">
          <strong>Into</strong>
          <div class="comb-box-chip-row">
            <button v-for="entry in openBoxes" :key="entry.box.id" class="comb-box-chip" type="button" :aria-pressed="intoBoxId === entry.box.id" :disabled="locked || entry.box.id === sourceBoxId" @click="chosenBox = entry.box.id">
              <span>Box {{ entry.box.number }} · {{ entry.box.label || 'Untitled box' }} · {{ entry.itemKinds }}</span>
              <BoxPackingBadges :state="entry" />
            </button>
          </div>
        </div>
        <div v-if="selected" class="comb-capture-choice" :class="'comb-capture-' + selected.kind">
          <strong>{{ selected.label }}</strong>
          <span class="subtle">{{ rowEffect(selected) }}</span>
        </div>
        <form class="comb-capture-form" @submit.prevent="save">
          <fieldset :disabled="locked || !selected">
            <template v-if="selected?.kind === 'new'">
              <label for="capture-new-name">Item type name</label>
              <input id="capture-new-name" :value="selected.name" maxlength="200" required @input="editNewName" />
            </template>
            <LocalQuantityBasis v-if="candidate && selected?.kind === 'new'" v-model="basis" :disabled="locked" />
            <template v-if="candidate && selected">
              <LocalChoiceButtons v-if="unitOptions.length > 1" label="Entry unit" :model-value="entryUnit"
                :options="unitOptions" :disabled="locked" @update:model-value="chooseEntryUnit" />
              <LocalQuantityInput id="capture-quantity" v-model="quantity" label="Quantity"
                :basis="quantityBasis" :unit="entryUnit" :max="exactMaximum" :disabled="locked" />
            </template>
            <template v-else>
              <label for="capture-quantity">Quantity</label>
              <LocalNumberStepper id="capture-quantity" v-model="quantity" label="quantity" :max="legacyMaximum" :digits="2" :disabled="locked || !selected || legacyMaximum < 1" />
            </template>
            <p v-if="selected?.kind === 'stock'" class="subtle">Up to {{ packingAmountText(selected.match.placement.quantity) }} from there. Moved stock keeps its notes.</p>
            <details v-else-if="selected" class="comb-capture-more">
              <summary>More details</summary>
              <label for="capture-notes">Description or notes (optional)</label>
              <textarea id="capture-notes" v-model="notes" maxlength="2000" rows="2" />
              <p class="subtle">Serial, purchase date and condition: tap "New · add details" on the item after saving, or open it from Items after packing.</p>
            </details>
          </fieldset>
          <p v-if="error" class="alert" role="alert">{{ error }}</p>
          <div class="comb-capture-actions">
            <button v-if="!blocked" type="submit" class="comb-pack-action" :disabled="writing || (!pending && (!selected || locked))" @click.prevent="save">
              {{ writing ? 'Saving…' : pending ? 'Retry same request' : 'Save' }}</button>
            <button v-if="pending || blocked" type="button" class="small-action" :disabled="writing" @click="emit('review')">Review current inventory</button>
          </div>
          <p v-if="pending || blocked" class="subtle">Review current inventory before repeating an uncertain save.</p>
        </form>
      </template>
    </section>
    <button type="button" class="small-action" @click="emit('pause')">Pause packing</button>
    <LocalCodePicker v-if="scanning" packing-navigation @pause="emit('pause')" :busy="scanBusy" :error="scanError" @code="scan" @close="closeScanner" />
  </BottomSheet>
</template>
