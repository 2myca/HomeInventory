<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, type createLocalApi, type LocalInventory } from '../localApi'
import LocalPageNav from './LocalPageNav.vue'
import LocalContainerForm from './LocalContainerForm.vue'
import LocalReferenceManager from './LocalReferenceManager.vue'
import LocalMovementForm from './LocalMovementForm.vue'
import { locationPath } from '../locationPath'

type InventoryClient = ReturnType<ReturnType<typeof createLocalApi>['forSession']>
type Container = LocalInventory['Container']
type Location = LocalInventory['Location']
type CatalogueItem = LocalInventory['CatalogueItem']

const props = defineProps<{ inventory: InventoryClient }>()
const emit = defineEmits<{ expired: [] }>()
const query = ref('')
const submitted = ref('')
const view = ref<'boxes' | 'search'>('boxes')
const boxes = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const matches = shallowRef<LocalInventory['SearchMatchPage'] | null>(null)
const described = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const selected = shallowRef<Container | null>(null)
const placements = shallowRef<LocalInventory['PlacementPage'] | null>(null)
const locations = shallowRef<Location[]>([])
const catalogue = shallowRef<CatalogueItem[]>([])
const lookupLimited = ref(false)
const loading = ref(false)
const detailLoading = ref(false)
const error = ref('')
const lookupError = ref('')
const form = shallowRef<{ container: Container | null } | null>(null)
const lookupLoading = ref(true)
const manager = ref<'locations' | 'catalogue' | null>(null)
const movement = shallowRef<{ kind: 'pack'; box: Container } | { kind: 'relocate'; box: Container } | { kind: 'transfer'; placement: LocalInventory['Placement']; itemName: string } | null>(null)
let lookupGeneration = 0
let active = true
let viewGeneration = 0
let detailGeneration = 0

function failed(cause: unknown) {
  if (!active) return
  if (cause instanceof LocalApiError && cause.status === 401) {
    // Invalidate every outstanding request, not just the failed request.
    active = false
    form.value = null
    manager.value = null
    movement.value = null
    boxes.value = null
    matches.value = null
    described.value = null
    selected.value = null
    placements.value = null
    locations.value = []
    catalogue.value = []
    query.value = ''
    submitted.value = ''
    emit('expired')
  } else {
    error.value = cause instanceof LocalApiError ? cause.message : 'Inventory could not be loaded. Try again.'
  }
}

function locationName(id: string | null | undefined) {
  if (!id) return 'Location not assigned'
  return locationPath(id, locations.value)
}
function itemName(id: string) {
  return catalogue.value.find(item => item.id === id)?.name ?? 'Item name unavailable'
}
function physicalDescription(box: Container) {
  return [box.size, box.containerType, box.bodyColor, box.lidColor ? box.lidColor + ' lid' : null].filter(Boolean).join(' · ')
}
function contentsDescription(box: Container) {
  return box.contentsStatus === null ? 'Contents status not recorded' : ({ unknown: 'Contents unknown', summary: 'Summary only', partial: 'Partially itemized', itemized: 'Itemized' } as const)[box.contentsStatus]
}
function qrDescription(box: Container) {
  return box.qrStatus === 'labelled' ? 'Labelled' : box.qrStatus === 'unlabelled' ? 'Unlabelled' : 'Label status not recorded'
}

// No individual location/catalogue lookup API yet. Read bounded pages for
// display names, separately from authoritative result pagination. Never
// call an absent name an absent record or an empty box.
async function lookupNames<T>(read: (page: { page: number; pageSize: number }) =>
  Promise<{ data: T[]; meta: LocalInventory['PageMeta'] }>): Promise<T[]> {
  const records: T[] = []
  for (let page = 1; page <= 100 && active; page++) {
    const result = await read({ page, pageSize: 200 })
    if (!active) return []
    records.push(...result.data)
    if (result.meta.page * result.meta.pageSize >= result.meta.totalCount) return records
    if (page === 100) lookupLimited.value = true
  }
  return records
}
async function loadLookups() {
  const request = ++lookupGeneration
  lookupLoading.value = true
  lookupError.value = ''
  lookupLimited.value = false
  try {
    const [rooms, items] = await Promise.all([
      lookupNames(props.inventory.locations), lookupNames(props.inventory.catalogue),
    ])
    if (!active || request !== lookupGeneration) return
    locations.value = rooms
    catalogue.value = items
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) failed(cause)
    else if (request === lookupGeneration) lookupError.value = 'Some location or item names could not be loaded. Refresh the page to retry.'
  } finally {
    if (active && request === lookupGeneration) lookupLoading.value = false
  }
}

function contentsPage(page: number) {
  if (selected.value) void openBox(selected.value.id, page)
}
function itemResultsPage(page: number) {
  if (described.value) void search(page, described.value.meta.page, submitted.value)
}
function boxResultsPage(page: number) {
  if (matches.value) void search(matches.value.meta.page, page, submitted.value)
}

function openManager(kind: 'locations' | 'catalogue') {
  ++viewGeneration
  closeBox()
  loading.value = false
  manager.value = kind
}
function closeManager() {
  manager.value = null
  void browse()
  void loadLookups()
}

function startMovement(action: NonNullable<typeof movement.value>) {
  ++viewGeneration
  ++detailGeneration
  loading.value = false
  detailLoading.value = false
  error.value = ''
  movement.value = action
}
async function refreshMovement() {
  const current = movement.value
  const detailId = selected.value?.id
  const term = submitted.value
  const wasSearch = view.value === 'search'
  movement.value = null
  if (!active || !current) return
  // Replay snapshots are historical, not necessarily the current state.
  // Read current records instead of treating mutation response as a list.
  const refresh = wasSearch ? search(1, 1, term) : browse()
  const request = viewGeneration
  const detail = detailGeneration
  await refresh
  if (active && !movement.value && !manager.value && !form.value && request === viewGeneration && detail === detailGeneration && detailId) {
    await openBox(detailId)
  }
}
function cancelMovement() { movement.value = null }

function startForm(container: Container | null) {
  ++viewGeneration
  ++detailGeneration
  loading.value = false
  detailLoading.value = false
  error.value = ''
  form.value = { container }
}

async function saved(box: Container) {
  if (!active) return
  form.value = null
  // Refresh browse data and then display the authoritative record.
  const refreshing = browse()
  const request = viewGeneration
  const detail = detailGeneration
  await refreshing
  if (active && !form.value && request === viewGeneration && detail === detailGeneration) await openBox(box.id)
}
function cancelForm() {
  form.value = null
  if (!selected.value && !boxes.value && !matches.value) void browse()
}
async function review(id: string | null) {
  form.value = null
  if (id) await openBox(id)
  else await browse()
}

function closeBox() {
  ++detailGeneration
  selected.value = null
  placements.value = null
  detailLoading.value = false
  error.value = ''
}

async function browse(page = 1) {
  closeBox()
  const request = ++viewGeneration
  view.value = 'boxes'
  submitted.value = ''
  matches.value = null
  described.value = null
  boxes.value = null
  loading.value = true
  try {
    const result = await props.inventory.containers({ page, pageSize: 24 })
    if (active && request === viewGeneration) boxes.value = result
  } catch (cause) {
    if (active && (request === viewGeneration || cause instanceof LocalApiError && cause.status === 401)) failed(cause)
  } finally {
    if (active && request === viewGeneration) loading.value = false
  }
}

async function search(itemPage = 1, boxPage = 1, term = query.value.trim()) {
  if (!term) { await browse(); return }
  if (term.length > 200) { error.value = 'Search must be 200 characters or fewer.'; return }
  closeBox()
  const request = ++viewGeneration
  submitted.value = term
  view.value = 'search'
  matches.value = null
  described.value = null
  boxes.value = null
  loading.value = true
  try {
    const [items, containers] = await Promise.all([
      props.inventory.search({ q: term, page: itemPage, pageSize: 24 }),
      props.inventory.containers({ q: term, page: boxPage, pageSize: 24 }),
    ])
    if (active && request === viewGeneration) {
      matches.value = items
      described.value = containers
    }
  } catch (cause) {
    if (active && (request === viewGeneration || cause instanceof LocalApiError && cause.status === 401)) failed(cause)
  } finally {
    if (active && request === viewGeneration) loading.value = false
  }
}

async function openBox(id: string, page = 1) {
  const request = ++detailGeneration
  selected.value = null
  placements.value = null
  detailLoading.value = true
  error.value = ''
  try {
    const [box, contents] = await Promise.all([
      props.inventory.container(id), props.inventory.placements(id, { page, pageSize: 24 }),
    ])
    if (active && request === detailGeneration) {
      selected.value = box.data
      placements.value = contents
    }
  } catch (cause) {
    if (active && (request === detailGeneration || cause instanceof LocalApiError && cause.status === 401)) failed(cause)
  } finally {
    if (active && request === detailGeneration) detailLoading.value = false
  }
}

onMounted(() => { void browse(); void loadLookups() })
onBeforeUnmount(() => { active = false; ++viewGeneration; ++detailGeneration })
</script>

<template>
  <div class="app-layout">
    <aside class="sidebar">
      <span class="sidebar-label">WORKSPACE</span>
      <nav v-if="!form && !manager && !movement" aria-label="Main navigation" class="nav">
        <button class="nav-link" :class="{ active: view === 'search' }" type="button"
          @click="search()"><span class="nav-icon" aria-hidden="true">⌕</span> Find inventory</button>
        <button class="nav-link" :class="{ active: view === 'boxes' }" type="button"
          @click="browse()"><span class="nav-icon" aria-hidden="true">▢</span> My boxes</button>
        <button class="nav-link" type="button" @click="openManager('locations')">Storage locations</button>
        <button class="nav-link" type="button" @click="openManager('catalogue')">Item catalogue</button>
      </nav>
      <div class="sidebar-foot"><span class="sidebar-label">CONNECTED TO</span>
        <strong>Authenticated local API</strong><span>Authenticated interface preview</span></div>
    </aside>
    <main class="main">
      <LocalReferenceManager v-if="manager" :key="manager" :kind="manager" :inventory="inventory"
        :locations="locations" :location-warning="lookupLoading || lookupLimited || !!lookupError"
        @close="closeManager" @changed="loadLookups" @expired="failed(new LocalApiError(401, undefined, null))" />
      <template v-else>
      <div class="welcome">
        <div class="eyebrow">YOUR INVENTORY, ONE SEARCH AWAY</div>
        <h1>Find what you own.</h1>
        <p>Find a particular item or describe the box you are looking for.</p>
      </div>
      <template v-if="!form && !movement">
      <div class="local-form-actions"><button class="local-primary" type="button" @click="startForm(null)">+ Add a box</button></div>
      <form class="search-form" role="search" @submit.prevent="search()">
        <label for="modern-search" class="sr-only">Search your inventory</label>
        <span class="search-glyph" aria-hidden="true">⌕</span>
        <input id="modern-search" v-model="query" type="search" maxlength="200" autocomplete="off"
          placeholder="Item, UPC, box description, colour…" />
        <button type="submit">Find it</button>
      </form>
      <p v-if="error" role="alert" class="alert">{{ error }}</p>
      <p v-if="lookupError || lookupLimited" class="subtle" role="status">{{ lookupError || 'Some names are beyond the current lookup limit.' }}</p>
      <p v-if="detailLoading" class="loading-card" role="status">Opening box…</p>
      <section v-else-if="selected && placements" class="detail" aria-label="Selected box details">
        <div class="local-form-actions"><button type="button" class="text-button back" @click="closeBox">← Back to results</button>
          <button type="button" class="small-action" @click="startForm(selected)">Edit details</button>
          <button type="button" class="small-action" @click="selected && startMovement({ kind: 'relocate', box: selected })">Move whole box</button>
          <button type="button" class="small-action" @click="selected && startMovement({ kind: 'pack', box: selected })">Add newly counted items</button></div>
        <div class="detail-heading">
          <div class="box-number-large" aria-label="Box number">{{ selected.number }}</div>
          <div><div class="eyebrow">BOX {{ selected.number }}</div>
            <h2>{{ selected.label || 'Untitled box' }}</h2><p>{{ selected.description || 'No summary recorded.' }}</p></div>
        </div>
        <div class="detail-meta">
          <div><span class="meta-label">Expected location</span><strong>{{ locationName(selected.locationId) }}</strong></div>
          <div><span class="meta-label">Physical description</span><strong>{{ physicalDescription(selected) || 'Not recorded' }}</strong></div>
          <div><span class="meta-label">Stored for</span><strong>{{ selected.storedFor || 'Not recorded' }}</strong></div>
          <div><span class="meta-label">Label</span><strong>{{ qrDescription(selected) }}</strong></div>
          <div><span class="meta-label">Contents knowledge</span><strong>{{ contentsDescription(selected) }}</strong></div>
          <div><span class="meta-label">Recorded placements</span><strong>{{ placements.meta.totalCount }}</strong></div>
        </div>
        <h3>Recorded contents</h3>
        <p v-if="!placements.data.length" class="empty-note">No recorded contents on this page. This does not establish that the box is empty.</p>
        <ul v-else class="content-list">
          <li v-for="placement in placements.data" :key="placement.id">
            <span class="item-mark" aria-hidden="true">◈</span>
            <div class="item-info"><strong>{{ itemName(placement.itemId) }}</strong><span v-if="placement.notes">{{ placement.notes }}</span></div>
            <span class="quantity">× {{ placement.quantity }}</span>
            <button v-if="placement.quantity > 0" type="button" class="small-action" @click="startMovement({ kind: 'transfer', placement, itemName: itemName(placement.itemId) })">Move items</button>
          </li>
        </ul>
        <LocalPageNav :meta="placements.meta" label="Contents" @page="contentsPage" />
      </section>
      <template v-else>
        <p v-if="loading" class="loading-card" role="status">Loading inventory…</p>
        <template v-else-if="view === 'search' && matches && described">
          <section aria-label="Item results">
            <div class="section-heading"><h2>Items matching “{{ submitted }}”</h2><span class="subtle">{{ matches.meta.totalCount }} matches</span></div>
            <p v-if="!matches.data.length" class="empty-note">No recorded item placements matched.</p>
            <ul v-else class="results-list">
              <li v-for="match in matches.data" :key="match.placement.id">
                <span class="result-symbol" aria-hidden="true">◈</span>
                <div class="result-info"><strong>{{ match.item.name }}</strong>
                  <span>{{ match.container ? 'Box ' + match.container.number + ' · ' : '' }}{{ locationName(match.effectiveLocationId) }}</span>
                </div>
                <span class="quantity">× {{ match.placement.quantity }}</span>
                <button v-if="match.container" type="button" class="small-action" @click="match.container && openBox(match.container.id)">Open box</button>
                <button v-if="match.placement.quantity > 0" type="button" class="small-action" @click="startMovement({ kind: 'transfer', placement: match.placement, itemName: match.item.name })">Move items</button>
              </li>
            </ul>
            <LocalPageNav :meta="matches.meta" label="Item results" @page="itemResultsPage" />
          </section>
          <section class="local-result-section" aria-label="Descriptive box results">
            <div class="section-heading"><h2>Matching boxes</h2><span class="subtle">{{ described.meta.totalCount }} matches</span></div>
            <p v-if="!described.data.length" class="empty-note">No descriptive boxes matched.</p>
            <div v-else class="box-grid">
              <button v-for="box in described.data" :key="box.id" class="box-card" type="button" @click="openBox(box.id)">
                <span class="box-card-icon" aria-hidden="true">▣</span><span class="box-card-num">BOX {{ box.number }}</span>
                <strong>{{ box.label || 'Untitled box' }}</strong>
                <span class="box-location">{{ box.description || physicalDescription(box) }}</span>
                <span class="box-location">{{ locationName(box.locationId) }}</span>
                <span class="box-card-open">{{ qrDescription(box) }} · {{ contentsDescription(box) }}</span>
              </button>
            </div>
            <LocalPageNav :meta="described.meta" label="Box results" @page="boxResultsPage" />
          </section>
        </template>
        <section v-else-if="boxes" aria-label="Inventory boxes">
          <div class="section-heading"><h2>All boxes</h2><span class="subtle">{{ boxes.meta.totalCount }} boxes</span></div>
          <p v-if="!boxes.data.length" class="empty-note">No boxes on this page.</p>
          <div v-else class="box-grid">
            <button v-for="box in boxes.data" :key="box.id" class="box-card" type="button" @click="openBox(box.id)">
              <span class="box-card-icon" aria-hidden="true">▣</span><span class="box-card-num">BOX {{ box.number }}</span>
              <strong>{{ box.label || 'Untitled box' }}</strong>
              <span class="box-location">{{ locationName(box.locationId) }}</span>
              <span class="box-location">{{ physicalDescription(box) }}</span>
              <span class="box-card-open">{{ qrDescription(box) }} · {{ contentsDescription(box) }}</span>
            </button>
          </div>
          <LocalPageNav :meta="boxes.meta" label="All boxes" @page="browse($event)" />
        </section>
      </template>
      </template>
      <LocalMovementForm v-else-if="movement" :action="movement" :inventory="inventory"
        :locations="locations" :catalogue="catalogue" :lookup-warning="lookupLoading || lookupLimited || !!lookupError"
        @saved="refreshMovement" @review="refreshMovement" @cancel="cancelMovement"
        @expired="failed(new LocalApiError(401, undefined, null))" />
      <LocalContainerForm v-else-if="form" :container="form.container" :inventory="inventory"
        :locations="locations" :location-warning="lookupLoading || lookupLimited || !!lookupError"
        @saved="saved" @cancel="cancelForm" @review="review"
        @expired="failed(new LocalApiError(401, undefined, null))" />
      </template>
      <footer class="page-foot">BoxTrack · Authenticated local preview</footer>
    </main>
  </div>
</template>
