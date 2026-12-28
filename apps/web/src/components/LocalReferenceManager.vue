<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, catalogueBasis, assertPackingItem, type InventoryClient, type PackingItem } from '../packingQuantity'
import type { QuantityBasis } from '../quantity'
import LocalQuantityBasis from './LocalQuantityBasis.vue'
import { locationPath } from '../locationPath'
import { locationTree } from '../locationTree'
import { labelCode } from '../labelCode'
import LocalPageNav from './LocalPageNav.vue'
import LocalModal from './LocalModal.vue'
import LocalLocationCreate from './LocalLocationCreate.vue'
import LocalLabelPreview from './LocalLabelPreview.vue'
import LocalLocationGallery from './LocalLocationGallery.vue'
import LocalMediaGallery from './LocalMediaGallery.vue'
import LocalItemInformation from './LocalItemInformation.vue'
import LocalLocationContents from './LocalLocationContents.vue'
import type { ItemSection, ItemStockFilters, ReferenceAction, StockAction } from '../localRoutes'

type Location = LocalInventory['Location']
type Item = PackingItem
type Kind = 'locations' | 'catalogue'
type Editor = { kind: 'locations'; original: Location | null } | { kind: 'catalogue'; original: Item | null }

const props = defineProps<{
  inventory: InventoryClient
  kind: Kind
  locations: Location[]
  locationWarning: boolean
  initialItem?: Item | null
  initialItemDetails?: boolean
  initialItemId?: string
  initialStockId?: string
  returnLabel?: string
  initialItemSection?: ItemSection
  stockFilters?: ItemStockFilters
  initialStockAction?: StockAction
  initialLocation?: Location | null
  editorOnly?: boolean
  initialAction?: ReferenceAction
  initialCreate?: boolean
  groupId?: string
}>()
const emit = defineEmits<{ close: []; changed: []; expired: []; editing: [boolean]; box: [string]; locationViewed: [Location]; itemViewed: [Item]; routeSelection: [string]; stockSelection: [string, string]; itemSection: [string, ItemSection]; stockFilters: [string, ItemStockFilters]; stockAction: [string, string, StockAction]; routeAction: [Kind, string, ReferenceAction]; routeCreate: [Kind]; actionClosed: []; stockList: [string?] }>()
const refreshKey = ref(0)
const selectedItemId = ref(props.initialItemDetails ? props.initialItem?.id ?? props.initialItemId ?? '' : '')
const selectedLocationId = ref(props.initialLocation?.id ?? '')
const locationPrintOpen = ref(props.kind === 'locations' && props.initialAction === 'print-label')
const exactLocation = shallowRef(props.initialLocation ?? null)
const hierarchy = computed(() => {
  const records = new Map(props.locations.map(row => [row.id, row]))
  if (props.kind === 'locations') for (const row of page.value?.data ?? []) if ('parentId' in row) records.set(row.id, row)
  const exact = exactLocation.value
  if (exact && (records.get(exact.id)?.version ?? 0) <= exact.version) records.set(exact.id, exact)
  return locationTree([...records.values()])
})
const selectedLocation = computed(() => hierarchy.value.find(row => row.location.id === selectedLocationId.value)?.location)
const page = shallowRef<LocalInventory['LocationPage'] | LocalInventory['CatalogueItemPage'] | V2['CatalogueItemPage'] | null>(null)
const editor = shallowRef<Editor | null>(null)
const name = ref('')
const upc = ref('')
const category = ref('')
const basis = ref<QuantityBasis>('count')
const candidate = computed(() => isCandidate(props.inventory))
const busy = ref(false)
const loading = ref(false)
const error = ref('')
const notice = ref('')
const blocked = ref(false)
// The closure captures the exact original body and action key. No mutable
// form values are read during replay, and nothing is persisted to storage.
const pending = shallowRef<{ send: () => Promise<unknown>; started: number } | null>(null)
const locked = computed(() => busy.value || !!pending.value || blocked.value)
const title = computed(() => props.kind === 'locations' ? 'Storage locations' : 'Item catalogue')
let active = true
let generation = 0
let lastPage = 1

function unauthorized(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    editor.value = null
    page.value = null
    emit('expired')
    return true
  }
  return false
}

async function load(number = lastPage) {
  const request = ++generation
  lastPage = number
  loading.value = true
  page.value = null
  error.value = ''
  try {
    const params = { page: number, pageSize: 24 }
    const result = await (props.kind === 'locations' ? props.inventory.locations(params) : props.inventory.catalogue(params))
    if (active && request === generation) {
      for (const row of result.data) {
        if (row.groupId !== props.inventory.groupId) throw new Error('Unexpected scope')
        if (props.kind === 'catalogue') {
          if ('parentId' in row) throw new Error('Unexpected catalogue record')
          assertPackingItem(row, candidate.value)
        }
      }
      page.value = result
    }
  } catch (cause) {
    if (!active || unauthorized(cause)) return
    if (request === generation) error.value = 'Records could not be loaded. Try again.'
  } finally {
    if (active && request === generation) loading.value = false
  }
}

function begin(record: Location | Item | null) {
  if (busy.value || editor.value) return
  if (props.kind === 'catalogue' && record && candidate.value) {
    try { assertPackingItem(record as Item, true); if (record.groupId !== props.inventory.groupId) throw new Error('Unexpected scope') }
    catch { error.value = 'Catalogue measurement basis unavailable. Refresh before editing.'; return }
  }
  basis.value = record && props.kind === 'catalogue' && candidate.value ? catalogueBasis(record as Item) : 'count'
  editor.value = props.kind === 'locations'
    ? { kind: 'locations', original: record as Location | null }
    : { kind: 'catalogue', original: record as Item | null }
  if (record && props.kind === 'catalogue') emit('itemViewed', record as Item)
  name.value = record?.name ?? ''
  upc.value = record && 'upc' in record ? record.upc ?? '' : ''
  category.value = record && 'category' in record ? record.category ?? '' : ''
  pending.value = null
  blocked.value = false
  error.value = ''
  notice.value = ''
  if (record) emit('routeAction', props.kind, record.id, 'edit')
  else emit('routeCreate', props.kind)
}

function locationPrintChanged(open: boolean) {
  locationPrintOpen.value = open
  if (open && selectedLocation.value) emit('routeAction', 'locations', selectedLocation.value.id, 'print-label')
  else if (!open) emit('actionClosed')
}
function itemTextChanged(open: boolean) {
  if (open && selectedItemId.value) emit('routeAction', 'catalogue', selectedItemId.value, 'edit-text')
  else if (!open) emit('actionClosed')
}

function cancel() {
  if (locked.value) return
  const hadEditor = !!editor.value
  editor.value = null
  error.value = ''
  if (hadEditor) emit('actionClosed')
  if (props.editorOnly) emit('close')
}

async function refreshExactLocation(original: Location) {
  if (exactLocation.value?.id !== original.id) return
  try {
    const result = await props.inventory.resolveLabel(labelCode('location', original))
    if (!active) return
    if (result.data.kind !== 'location' || result.data.location.id !== original.id ||
        result.data.location.groupId !== original.groupId) throw new Error('Unexpected location')
    exactLocation.value = result.data.location
  } catch (cause) {
    if (!active || unauthorized(cause)) return
    exactLocation.value = null
    notice.value = 'The linked location could not be refreshed. Review current records before editing again.'
  }
}

async function review() {
  if (busy.value) return
  const current = editor.value
  editor.value = null
  if (current) emit('actionClosed')
  pending.value = null
  blocked.value = false
  notice.value = 'Review the current records before repeating an unconfirmed action.'
  ++refreshKey.value
  emit('changed')
  if (!props.editorOnly) {
    if (current?.kind === 'locations' && current.original) await refreshExactLocation(current.original)
    if (active) await load()
  }
}

async function locationCreated() {
  if (!active || editor.value?.kind !== 'locations' || editor.value.original) return
  editor.value = null
  emit('actionClosed')
  notice.value = 'Saved to Comb.'
  ++refreshKey.value
  emit('changed')
  if (!props.editorOnly) await load(1)
}
async function save() {
  const current = editor.value
  if (!current || busy.value || blocked.value) return
  const priorUncertain = !!pending.value
  const elapsed = pending.value ? Date.now() - pending.value.started : 0
  if (pending.value && (elapsed < 0 || elapsed >= 23 * 60 * 60 * 1000)) {
    blocked.value = true
    error.value = 'The safe retry window ended. Review existing records before creating another.'
    return
  }
  const trimmed = name.value.trim()
  if (!pending.value && !trimmed) { error.value = 'Enter a name.'; return }
  busy.value = true
  error.value = ''
  try {
    if (current.original) {
      if (current.kind === 'locations') {
        if (trimmed === current.original.name.trim()) { error.value = 'No changes to save.'; return }
        const result = await props.inventory.updateLocation(current.original.id, { name: trimmed }, current.original.version)
        if (active && exactLocation.value?.id === current.original.id) exactLocation.value = result.data
      } else {
        const original = current.original
        const body: LocalInventory['UpdateCatalogueItem'] = {}
        if (trimmed !== original.name.trim()) body.name = trimmed
        const clean = (value: string | null | undefined) => value?.trim() || null
        if (clean(upc.value) !== clean(original.upc)) body.upc = clean(upc.value)
        if (clean(category.value) !== clean(original.category)) body.category = clean(category.value)
        if (!Object.keys(body).length) { error.value = 'No changes to save.'; return }
        const { data } = await props.inventory.updateCatalogueItem(original.id, body, original.version)
        if (candidate.value && (data.id !== original.id || data.groupId !== props.inventory.groupId ||
            catalogueBasis(data) !== catalogueBasis(original))) throw new Error('Unexpected catalogue update')
      }
    } else {
      if (!pending.value) {
        const key = newActionKey()
        if (current.kind !== 'catalogue') throw new Error('Use the location creation form.')
        const body: LocalInventory['CreateCatalogueItem'] = {
          name: trimmed, upc: upc.value.trim() || null, category: category.value.trim() || null,
        }
        const inventory = props.inventory
        if (isCandidate(inventory)) {
          const exact: V2['CreateCatalogueItem'] = { ...body, quantityUnit: basis.value }
          pending.value = { started: Date.now(), send: async () => {
            const { data } = await inventory.createCatalogueItem(exact, key)
            if (data.groupId !== inventory.groupId || !data.id || data.name !== exact.name ||
                data.upc !== exact.upc || data.category !== exact.category || catalogueBasis(data) !== exact.quantityUnit)
              throw new Error('Unexpected creation response')
            return data
          } }
        } else pending.value = { started: Date.now(), send: () => inventory.createCatalogueItem(body, key) }
      }
      if (pending.value) await pending.value.send()
      else throw new Error('Missing create action')
    }
    if (!active) return
    editor.value = null
    emit('actionClosed')
    pending.value = null
    notice.value = 'Saved to Comb.'
    ++refreshKey.value
    emit('changed')
    if (!props.editorOnly) await load(current.original ? lastPage : 1)
  } catch (cause) {
    if (!active || unauthorized(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    const uncertain = status === undefined || status >= 500
    if (current.original && (uncertain || status === 412 || status === 428)) {
      blocked.value = true
      error.value = 'Save could not be confirmed or the record changed. Review the current record before editing again.'
    } else if (!current.original && pending.value && (uncertain || priorUncertain || status === 409)) {
      error.value = 'Creation could not be confirmed. Retry the same request or review existing records.'
      if (status === 409) blocked.value = true
    } else {
      pending.value = null
      error.value = cause instanceof LocalApiError ? cause.message : 'Unable to save.'
    }
  } finally {
    if (active) busy.value = false
  }
}

function recordContext(record: Location | Item) {
  if ('parentId' in record && record.parentId) return locationPath(record.parentId, props.locations)
  if (props.kind === 'locations') return 'Top-level location'
  const item = record as Item
  return [item.category, item.upc ? 'UPC ' + item.upc : null, candidate.value ? 'Basis: ' + catalogueBasis(item) : null].filter(Boolean).join(' · ') || 'No category or UPC'
}

watch(selectedLocationId, id => {
  emit('routeSelection', id)
  if (selectedLocation.value) emit('locationViewed', selectedLocation.value)
})
watch(selectedItemId, id => emit('routeSelection', id))
watch(() => !!editor.value || busy.value, value => emit('editing', value), { flush: 'sync' })
onMounted(() => {
  if (!props.editorOnly) void load(1)
  if (props.kind === 'catalogue' && props.initialItem && !props.initialItemDetails) begin(props.initialItem)
  if (props.kind === 'locations' && props.initialLocation && props.initialAction === 'edit') begin(props.initialLocation)
  if (props.initialCreate && !props.editorOnly) begin(null)
})
onBeforeUnmount(() => { active = false; ++generation })
</script>

<template>
  <section class="local-reference-manager" :aria-label="title">
    <LocalItemInformation v-if="!editorOnly && kind === 'catalogue' && selectedItemId"
      :key="selectedItemId" :back-label="returnLabel" :refresh-key="refreshKey" :item-id="selectedItemId" :initial-stock-id="initialStockId" :initial-stock-action="initialStockAction" :initial-section="initialItemSection" :stock-filters="stockFilters" :initial-action="initialAction === 'edit' || initialAction === 'edit-text' ? initialAction : undefined" :group-id="groupId" :inventory="inventory" :locations="locations" :location-warning="locationWarning"
      @stock-filters="emit('stockFilters', selectedItemId, $event)" @back="returnLabel ? emit('close') : (selectedItemId = '', load())" @edit="begin" @box="emit('box', $event)" @viewed="emit('itemViewed', $event)"
      @expired="emit('expired')" @changed="emit('changed')" @editing="emit('editing', $event)" @text-open="itemTextChanged" @section-selection="emit('itemSection', selectedItemId, $event)" @stock-selection="emit('stockSelection', selectedItemId, $event)" @stock-action="(id, operation) => emit('stockAction', selectedItemId, id, operation)" @stock-action-closed="emit('actionClosed')" />
    <template v-else-if="!editorOnly">
      <h1 class="comb-visually-hidden">{{ title }}</h1>
      <div class="local-form-actions">
        <button type="button" class="text-button" :disabled="busy" @click="emit('close')">← Back to inventory</button>
        <button type="button" class="local-primary" :disabled="busy || loading" @click="begin(null)">
          {{ kind === 'locations' ? '+ Add location' : '+ Add catalogue item' }}
        </button>
      </div>
      <div class="section-heading"><h2>{{ title }}</h2><span v-if="page" class="subtle">{{ page.meta.totalCount }} records</span></div>
      <p class="subtle">{{ kind === 'locations' ? 'Create rooms, shelves and nested storage locations.' : 'Define items once, then record quantities when packing. Creating a definition does not add stock.' }}</p>
      <slot v-if="kind === 'locations'" name="location-actions" />
      <button v-else type="button" class="small-action" @click="emit('stockList')">Browse recorded stock</button>
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="error && !editor" class="alert" role="alert">{{ error }} <button type="button" class="text-button" @click="load()">Retry list</button></p>
      <p v-if="loading" class="loading-card" role="status">Loading records…</p>
      <template v-else-if="kind === 'locations' && (page || exactLocation)">
        <p v-if="locationWarning" role="status">Location hierarchy may be incomplete. Missing parent paths are not assumed to be top-level locations.</p>
        <div class="local-location-layout">
          <div>
            <h3>Location hierarchy</h3>
            <p v-if="!hierarchy.length" class="empty-note">No locations recorded.</p>
            <ul v-else class="results-list local-location-tree">
              <li v-for="row in hierarchy" :key="row.location.id" :style="{ paddingInlineStart: Math.min(row.depth, 8) * 16 + 'px' }">
                <div class="result-info"><strong>{{ row.location.name }}</strong><span>{{ row.incomplete ? 'Parent path unavailable' : recordContext(row.location) }}</span></div>
                <button type="button" class="small-action" @click="begin(row.location)">Edit</button>
                <button type="button" class="small-action" :aria-pressed="selectedLocationId === row.location.id" @click="selectedLocationId = row.location.id">Details</button>
              </li>
            </ul>
            <LocalPageNav v-if="locationWarning && page" :meta="page.meta" :label="title" :busy="busy" @page="load" />
          </div>
          <section v-if="selectedLocation" class="detail" aria-label="Location details">
            <h3>{{ selectedLocation.name }}</h3>
            <p>{{ locationPath(selectedLocation.id, hierarchy.map(row => row.location)) }}</p>
            <LocalLocationGallery :key="selectedLocation.id + ':' + selectedLocation.version" :location-id="selectedLocation.id" :location-name="selectedLocation.name" :inventory="inventory" @changed="emit('changed'); load()" @expired="emit('expired')" />
            <details class="location-additional-photos">
              <summary>More location photographs</summary>
              <LocalMediaGallery :key="selectedLocation.id + ':' + selectedLocation.version" kind="location"
                :resource-id="selectedLocation.id" :resource-title="selectedLocation.name" :inventory="inventory"
                @changed="emit('changed'); load()" @expired="emit('expired')" />
            </details>
            <h4>Child locations</h4>
            <button v-for="child in hierarchy.filter(row => row.location.parentId === selectedLocation?.id)" :key="child.location.id" type="button" class="small-action" @click="selectedLocationId = child.location.id">{{ child.location.name }}</button>
            <p v-if="!hierarchy.some(row => row.location.parentId === selectedLocation?.id)" class="subtle">{{ locationWarning ? 'Child locations may be unavailable.' : 'No recorded child locations.' }}</p>
            <LocalLabelPreview :key="selectedLocation.id" kind="location" :record="selectedLocation" :heading="selectedLocation.name"
              :route-controlled="true" :route-open="locationPrintOpen" @open-change="locationPrintChanged"
              :description="selectedLocation.parentId ? locationPath(selectedLocation.parentId, hierarchy.map(row => row.location)) : null" />
            <LocalLocationContents :key="selectedLocation.id" :location-id="selectedLocation.id" :inventory="inventory" @box="emit('box', $event)" @expired="emit('expired')" />
          </section>
          <p v-else class="empty-note">Select a location to view its details.</p>
        </div>
      </template>
      <template v-else-if="page">
        <p v-if="!page.data.length" class="empty-note">No records on this page.</p>
        <ul v-else class="results-list">
          <li v-for="record in page.data" :key="record.id">
            <div class="result-info"><button type="button" class="item-name-link" @click="selectedItemId = record.id">{{ record.name }}</button><span>{{ recordContext(record) }}</span></div>
            <button type="button" class="small-action" :disabled="busy" @click="begin(record)">Edit</button>
            <button type="button" class="small-action" :disabled="busy" @click="selectedItemId = record.id">Details</button>
            <LocalLabelPreview v-if="'parentId' in record" kind="location" :record="record" :heading="record.name"
              :description="record.parentId ? locationPath(record.parentId, locations) : null" />
          </li>
        </ul>
        <LocalPageNav :meta="page.meta" :label="title" :busy="busy" @page="load" />
      </template>
    </template>
    <LocalLocationCreate v-if="editor?.kind === 'locations' && !editor.original" :inventory="inventory" :locations="locations"
      :lookup-warning="locationWarning" initial-name="" @created="locationCreated" @cancel="cancel" @review="review" @expired="emit('expired')" />
    <LocalModal v-else-if="editor" :title="(editor.original ? 'Edit ' : 'Add ') + (editor.kind === 'locations' ? 'location' : 'catalogue item')" :close-blocked="locked" @close="cancel">
    <section class="detail local-container-form" aria-label="Edit reference record">
      <h2>{{ editor.original ? 'Edit' : 'Add' }} {{ editor.kind === 'locations' ? 'location' : 'catalogue item' }}</h2>
      <form @submit.prevent="save">
        <fieldset :disabled="locked">
          <label for="reference-name">Name</label>
          <input id="reference-name" v-model="name" maxlength="200" required />
          <template v-if="editor.kind === 'locations'">
            <p class="subtle">Renaming does not move the location or its contents.</p>
          </template>
          <template v-else>
            <label for="reference-upc">UPC / barcode (optional)</label>
            <input id="reference-upc" v-model="upc" maxlength="64" autocomplete="off" />
            <label for="reference-category">Category (optional)</label>
            <input id="reference-category" v-model="category" maxlength="200" />
            <LocalQuantityBasis v-if="candidate && !editor.original" v-model="basis" :disabled="locked" />
            <p v-else-if="candidate" class="subtle">Inventory measurement: {{ basis === 'count' ? 'Count' : basis }} (fixed after creation).</p>
            <p class="subtle">Changes to this item definition apply wherever the item is recorded. To change its location, use Move items.</p>
          </template>
        </fieldset>
        <p v-if="error" role="alert" class="alert">{{ error }}</p>
        <div class="local-form-actions">
          <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy">{{ busy ? 'Saving…' : pending ? 'Retry same request' : 'Save' }}</button>
          <button v-if="!pending && !blocked" type="button" class="small-action" :disabled="busy" @click="cancel">Cancel</button>
          <button v-else type="button" class="small-action" :disabled="busy" @click="review">Review existing records</button>
        </div>
        <p v-if="pending || blocked" class="subtle">Leaving loses the in-memory draft and retry key. Review existing records before repeating an uncertain action.</p>
      </form>
    </section>
    </LocalModal>
  </section>
</template>
