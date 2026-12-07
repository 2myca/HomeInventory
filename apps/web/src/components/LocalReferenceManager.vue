<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { LocalApiError, newActionKey, type createLocalApi, type LocalInventory } from '../localApi'
import { locationPath } from '../locationPath'
import LocalPageNav from './LocalPageNav.vue'
import LocalLabelPreview from './LocalLabelPreview.vue'

type Location = LocalInventory['Location']
type Item = LocalInventory['CatalogueItem']
type Kind = 'locations' | 'catalogue'
type Editor = { kind: 'locations'; original: Location | null } | { kind: 'catalogue'; original: Item | null }
type InventoryClient = ReturnType<ReturnType<typeof createLocalApi>['forSession']>

const props = defineProps<{
  inventory: InventoryClient
  kind: Kind
  locations: Location[]
  locationWarning: boolean
  initialItem?: Item | null
}>()
const emit = defineEmits<{ close: []; changed: []; expired: []; editing: [boolean] }>()
const page = shallowRef<LocalInventory['LocationPage'] | LocalInventory['CatalogueItemPage'] | null>(null)
const editor = shallowRef<Editor | null>(null)
const name = ref('')
const parentId = ref('')
const upc = ref('')
const category = ref('')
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
    if (active && request === generation) page.value = result
  } catch (cause) {
    if (!active || unauthorized(cause)) return
    if (request === generation) error.value = 'Records could not be loaded. Try again.'
  } finally {
    if (active && request === generation) loading.value = false
  }
}

function begin(record: Location | Item | null) {
  if (busy.value || editor.value) return
  editor.value = props.kind === 'locations'
    ? { kind: 'locations', original: record as Location | null }
    : { kind: 'catalogue', original: record as Item | null }
  name.value = record?.name ?? ''
  parentId.value = record && 'parentId' in record ? record.parentId ?? '' : ''
  upc.value = record && 'upc' in record ? record.upc ?? '' : ''
  category.value = record && 'category' in record ? record.category ?? '' : ''
  pending.value = null
  blocked.value = false
  error.value = ''
  notice.value = ''
}

function cancel() {
  if (locked.value) return
  editor.value = null
  error.value = ''
}

async function review() {
  if (busy.value) return
  editor.value = null
  pending.value = null
  blocked.value = false
  notice.value = 'Review the current records before repeating an unconfirmed action.'
  emit('changed')
  await load()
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
        await props.inventory.updateLocation(current.original.id, { name: trimmed }, current.original.version)
      } else {
        const original = current.original
        const body: LocalInventory['UpdateCatalogueItem'] = {}
        if (trimmed !== original.name.trim()) body.name = trimmed
        const clean = (value: string | null | undefined) => value?.trim() || null
        if (clean(upc.value) !== clean(original.upc)) body.upc = clean(upc.value)
        if (clean(category.value) !== clean(original.category)) body.category = clean(category.value)
        if (!Object.keys(body).length) { error.value = 'No changes to save.'; return }
        await props.inventory.updateCatalogueItem(original.id, body, original.version)
      }
    } else {
      if (!pending.value) {
        const key = newActionKey()
        if (current.kind === 'locations') {
          const body: LocalInventory['CreateLocation'] = { name: trimmed, parentId: parentId.value || null }
          pending.value = { started: Date.now(), send: () => props.inventory.createLocation(body, key) }
        } else {
          const body: LocalInventory['CreateCatalogueItem'] = {
            name: trimmed, upc: upc.value.trim() || null, category: category.value.trim() || null,
          }
          pending.value = { started: Date.now(), send: () => props.inventory.createCatalogueItem(body, key) }
        }
      }
      if (pending.value) await pending.value.send()
      else throw new Error('Missing create action')
    }
    if (!active) return
    editor.value = null
    pending.value = null
    notice.value = 'Saved to BoxTrack.'
    emit('changed')
    await load(current.original ? lastPage : 1)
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
  return [item.category, item.upc ? 'UPC ' + item.upc : null].filter(Boolean).join(' · ') || 'No category or UPC'
}

watch(() => !!editor.value || busy.value, value => emit('editing', value), { flush: 'sync' })
onMounted(() => {
  void load(1)
  if (props.kind === 'catalogue' && props.initialItem) begin(props.initialItem)
})
onBeforeUnmount(() => { active = false; ++generation })
</script>

<template>
  <section class="local-reference-manager" :aria-label="title">
    <template v-if="!editor">
      <div class="local-form-actions">
        <button type="button" class="text-button" :disabled="busy" @click="emit('close')">← Back to inventory</button>
        <button type="button" class="local-primary" :disabled="busy || loading" @click="begin(null)">
          {{ kind === 'locations' ? '+ Add location' : '+ Add catalogue item' }}
        </button>
      </div>
      <div class="section-heading"><h2>{{ title }}</h2><span v-if="page" class="subtle">{{ page.meta.totalCount }} records</span></div>
      <p class="subtle">{{ kind === 'locations' ? 'Create rooms, shelves and nested storage locations.' : 'Define items once, then record quantities when packing. Creating a definition does not add stock.' }}</p>
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="error" class="alert" role="alert">{{ error }} <button type="button" class="text-button" @click="load()">Retry list</button></p>
      <p v-if="loading" class="loading-card" role="status">Loading records…</p>
      <template v-else-if="page">
        <p v-if="!page.data.length" class="empty-note">No records on this page.</p>
        <ul v-else class="results-list">
          <li v-for="record in page.data" :key="record.id">
            <div class="result-info"><strong>{{ record.name }}</strong><span>{{ recordContext(record) }}</span></div>
            <button type="button" class="small-action" :disabled="busy" @click="begin(record)">Edit</button>
            <LocalLabelPreview v-if="'parentId' in record" kind="location" :record="record" :heading="record.name"
              :description="record.parentId ? locationPath(record.parentId, locations) : null" />
          </li>
        </ul>
        <LocalPageNav :meta="page.meta" :label="title" :busy="busy" @page="load" />
      </template>
    </template>
    <section v-else class="detail local-container-form" aria-label="Edit reference record">
      <h2>{{ editor.original ? 'Edit' : 'Add' }} {{ editor.kind === 'locations' ? 'location' : 'catalogue item' }}</h2>
      <form @submit.prevent="save">
        <fieldset :disabled="locked">
          <label for="reference-name">Name</label>
          <input id="reference-name" v-model="name" maxlength="200" required />
          <template v-if="editor.kind === 'locations'">
            <template v-if="!editor.original">
              <label for="reference-parent">Parent location</label>
              <select id="reference-parent" v-model="parentId">
                <option value="">Top-level location</option>
                <option v-for="location in locations" :key="location.id" :value="location.id">{{ locationPath(location.id, locations) }}</option>
              </select>
              <p v-if="locationWarning" class="subtle">The parent list may be incomplete.</p>
            </template>
            <p v-else class="subtle">Renaming does not move the location or its contents.</p>
          </template>
          <template v-else>
            <label for="reference-upc">UPC / barcode (optional)</label>
            <input id="reference-upc" v-model="upc" maxlength="64" autocomplete="off" />
            <label for="reference-category">Category (optional)</label>
            <input id="reference-category" v-model="category" maxlength="200" />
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
  </section>
</template>
