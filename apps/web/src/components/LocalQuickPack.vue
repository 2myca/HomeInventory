<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory, type createLocalApi } from '../localApi'
import { locationPath } from '../locationPath'
import LocalPageNav from './LocalPageNav.vue'
import LocalIcon from './LocalIcon.vue'
import LocalModal from './LocalModal.vue'
import LocalPackingItemCreate from './LocalPackingItemCreate.vue'
import LocalMediaGallery from './LocalMediaGallery.vue'

type Item = LocalInventory['CatalogueItem']
type Match = LocalInventory['SearchMatch']
type Box = LocalInventory['Container']
const props = defineProps<{
  box: Box
  sessionId: string | null
  inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']>
  locations: LocalInventory['Location'][]
  finishing: boolean
  packingError: string
}>()
const emit = defineEmits<{ cancel: []; review: []; finish: []; expired: []; catalogueChanged: [] }>()
const query = ref('')
const submitted = ref('')
const searchInput = ref<HTMLInputElement | null>(null)
const catalogue = shallowRef<LocalInventory['CatalogueItemPage'] | null>(null)
const item = shallowRef<Item | null>(null)
const mode = ref<'add' | 'move'>('add')
const sources = shallowRef<LocalInventory['SearchMatchPage'] | null>(null)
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
const history = shallowRef<LocalInventory['PackingAdditionPage'] | null>(null)
const historyLoading = ref(false)
const historyError = ref('')
const sessionUnavailable = ref(false)
let historyGeneration = 0
const creating = ref(false)
const photosOpen = ref(false)
const photoEditing = ref(false)
const undoChoice = shallowRef<LocalInventory['PackingAddition'] | null>(null)
const pending = shallowRef<{ send: () => Promise<unknown>; started: number; label: string; undo?: boolean; attempted?: boolean } | null>(null)
const locked = computed(() => !props.sessionId || sessionUnavailable.value || busy.value || !!pending.value || blocked.value || props.finishing || !!props.packingError || creating.value || photosOpen.value || !!undoChoice.value)
const options = computed(() => {
  const rows = catalogue.value?.data ?? []
  return item.value && !rows.some(row => row.id === item.value?.id) ? [item.value, ...rows] : rows
})
const maximum = computed(() => mode.value === 'move' ? source.value?.placement.quantity ?? 0 : 2147483647)
const eligible = computed(() => (sources.value?.data ?? []).filter(row =>
  row.placement.quantity > 0 && row.placement.containerId !== props.box.id))
let active = true
let queryGeneration = 0
let sourceGeneration = 0
let searchTimer: ReturnType<typeof setTimeout> | undefined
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
    if (active && request === historyGeneration && token === props.sessionId) history.value = result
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
  item.value = null
  source.value = null
  sources.value = null
  sourceLoading.value = false
  sourceError.value = ''
  quantity.value = '1'
  notes.value = ''
  error.value = ''
}
async function search(page = 1, term = query.value.trim()) {
  cancelSearchTimer()
  if (locked.value) return
  resetSelection()
  const request = ++queryGeneration
  catalogue.value = null
  searchError.value = ''
  submitted.value = term
  searching.value = true
  try {
    const response = await props.inventory.catalogue({ page, pageSize: 16, ...(term ? { q: term } : {}) })
    if (active && request === queryGeneration) catalogue.value = response
  } catch (cause) {
    if (active && !expired(cause) && request === queryGeneration) searchError.value = 'Item search failed. Try again.'
  } finally { if (active && request === queryGeneration) searching.value = false }
}
function queryChanged() {
  ++queryGeneration
  searching.value = false
  catalogue.value = null
  resetSelection()
  cancelSearchTimer()
  searchTimer = setTimeout(() => { if (active) void search() }, 250)
}
async function loadSources(page = 1) {
  const selected = item.value
  if (!selected || mode.value !== 'move' || locked.value) return
  const request = ++sourceGeneration
  source.value = null
  quantity.value = '1'
  sources.value = null
  sourceLoading.value = true
  sourceError.value = ''
  try {
    const response = await props.inventory.itemPlacements(selected.id, { page, pageSize: 16 })
    if (active && request === sourceGeneration) sources.value = response
  } catch (cause) {
    if (active && !expired(cause) && request === sourceGeneration) sourceError.value = 'Recorded stock could not be loaded. Try again.'
  } finally { if (active && request === sourceGeneration) sourceLoading.value = false }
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
  submitted.value = record.name
  item.value = record
  notice.value = 'Created ' + record.name + '. No stock added yet.'
  emit('catalogueChanged')
}
function reviewCreation(name: string) {
  creating.value = false
  query.value = name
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
  if (mode.value === 'move') void loadSources()
}
function chooseMode(next: 'add' | 'move') {
  if (locked.value || mode.value === next) return
  ++sourceGeneration
  mode.value = next
  source.value = null
  sources.value = null
  sourceLoading.value = false
  sourceError.value = ''
  quantity.value = '1'
  notes.value = ''
  error.value = ''
  if (next === 'move') void loadSources()
}
function chooseSource(row: Match) {
  if (locked.value || !eligible.value.some(entry => entry.placement.id === row.placement.id)) return
  source.value = row
  quantity.value = '1'
}
function sourceName(row: Match) {
  const path = row.effectiveLocationId ? locationPath(row.effectiveLocationId, props.locations) : 'Location not recorded'
  return row.container ? 'Box ' + row.container.number + (row.container.label ? ' · ' + row.container.label : '') + ' · ' + path : path
}
function step(delta: number) {
  const value = Number(quantity.value)
  quantity.value = String(Math.max(1, Math.min(maximum.value, (Number.isInteger(value) ? value : 1) + delta)))
}
function makeAction() {
  const selected = item.value
  const amount = Number(quantity.value)
  if (!selected) throw new Error('Choose an item first.')
  if (!/^[0-9]+$/.test(quantity.value) || !Number.isSafeInteger(amount) || amount < 1 || amount > maximum.value) {
    throw new Error('Enter a positive whole quantity within the available amount.')
  }
  const packingSessionId = props.sessionId
  if (!packingSessionId || sessionUnavailable.value) throw new Error('Review the active packing session.')
  const key = newActionKey()
  const destination = props.box.id
  if (mode.value === 'add') {
    const body: LocalInventory['CreatePackedPlacement'] = { itemId: selected.id, quantity: amount, notes: notes.value.trim() || null, packingSessionId }
    return { send: () => props.inventory.pack(destination, body, key), label: 'Added ' + amount + ' × ' + selected.name }
  }
  const placement = source.value?.placement
  if (!placement || placement.itemId !== selected.id || placement.containerId === destination) throw new Error('Choose recorded stock outside this box.')
  const body: LocalInventory['TransferPlacement'] = { quantity: amount, containerId: destination, packingSessionId }
  return { send: () => props.inventory.transfer(placement.id, body, placement.version, key), label: 'Moved ' + amount + ' × ' + selected.name }
}
function confirmUndo(row: LocalInventory['PackingAddition']) {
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
    started: Date.now(), undo: true, label: 'Undid ' + row.quantity + ' × ' + row.itemName,
  }
  undoChoice.value = null
  void save()
}
async function save() {
  if (!props.sessionId || sessionUnavailable.value || busy.value || blocked.value || props.finishing || props.packingError || creating.value || photosOpen.value || undoChoice.value) return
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
    resetSelection()
    busy.value = false
    await Promise.all([search(), loadHistory()])
    await nextTick()
    if (active && !locked.value) searchInput.value?.focus()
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
onBeforeUnmount(() => { active = false; cancelSearchTimer(); ++queryGeneration; ++sourceGeneration; ++historyGeneration })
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
      <div class="quick-pack-mode" aria-label="Packing action">
        <button type="button" :aria-pressed="mode === 'add'" @click="chooseMode('add')">Add unrecorded stock</button>
        <button type="button" :aria-pressed="mode === 'move'" @click="chooseMode('move')">Move existing stock</button>
      </div>
      <p class="subtle">{{ mode === 'add' ? 'Adds to inventory totals. Use only for items not already recorded.' : 'Moves recorded quantities into this box without changing the total.' }}</p>
      <form class="quick-pack-search" @submit.prevent="search()">
        <label for="movement-item-filter">Find item</label>
        <div class="local-form-actions"><input id="movement-item-filter" ref="searchInput" v-model="query" maxlength="200" placeholder="Name, UPC or category" @input="queryChanged" />
          <button type="submit" class="small-action">Search</button></div>
      </form>
      <p v-if="searching" role="status">Finding items…</p>
      <p v-if="searchError" role="alert">{{ searchError }} <button type="button" class="small-action" @click="search()">Retry</button></p>
      <label for="movement-item">Item definition</label>
      <select id="movement-item" :value="item?.id ?? ''" @change="chooseItem(($event.target as HTMLSelectElement).value)">
        <option value="">Choose an item</option>
        <option v-for="row in options" :key="row.id" :value="row.id">{{ row.name }}{{ row.upc ? ' · ' + row.upc : '' }}</option>
      </select>
      <LocalPageNav v-if="catalogue" :meta="catalogue.meta" label="Item matches" :busy="searching" @page="search($event, submitted)" />
      <p v-if="catalogue && !catalogue.data.length" class="subtle">No matching definitions.</p>
      <div class="local-form-actions">
        <button v-if="mode === 'add'" type="button" class="small-action" :disabled="searching" @click="openCreation">+ Create catalogue item</button>
        <button v-if="item" type="button" class="small-action" @click="openPhotos"><LocalIcon name="items" /> Item photos</button>
      </div>
      <template v-if="item && mode === 'move'">
        <h3>Choose where to move from</h3>
        <p v-if="sourceLoading" role="status">Loading recorded stock…</p>
        <p v-if="sourceError" role="alert">{{ sourceError }} <button type="button" class="small-action" @click="loadSources()">Retry</button></p>
        <div v-for="row in eligible" :key="row.placement.id" class="local-destination-option">
          <label><input type="radio" name="quick-pack-source" :checked="source?.placement.id === row.placement.id" @change="chooseSource(row)" /> {{ sourceName(row) }} · {{ row.placement.quantity }} available</label>
        </div>
        <p v-if="sources && !eligible.length" class="subtle">No movable stock on this page. Stock already in this box is excluded.</p>
        <LocalPageNav v-if="sources" :meta="sources.meta" label="Stock sources" :busy="sourceLoading" @page="loadSources" />
      </template>
      <form class="quick-pack-stock-form" @submit.prevent="save">
        <label for="movement-quantity">Quantity {{ mode === 'add' ? 'to add' : 'to move' }}</label>
        <div class="quick-pack-quantity">
          <button type="button" aria-label="Decrease quantity" :disabled="Number(quantity) <= 1" @click="step(-1)">−</button>
          <input id="movement-quantity" v-model="quantity" inputmode="numeric" pattern="[0-9]+" maxlength="10" required />
          <button type="button" aria-label="Increase quantity" :disabled="Number(quantity) >= maximum" @click="step(1)">+</button>
        </div>
        <details v-if="mode === 'add'"><summary>Notes (optional)</summary><textarea id="movement-notes" v-model="notes" maxlength="2000" rows="2" aria-label="Packing notes" /></details>
        <button type="submit" class="local-primary" :disabled="!item || mode === 'move' && !source">{{ mode === 'add' ? 'Add items to box' : 'Move items to box' }}</button>
      </form>
    </fieldset>
    <LocalPackingItemCreate v-if="creating" :inventory="inventory" :initial-name="query.trim()"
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
          <div class="result-info"><strong>{{ row.itemName }} × {{ row.quantity }}</strong>
            <span>{{ row.kind === 'acquire' ? 'Added unrecorded stock' : 'Moved existing stock' }}</span>
            <span v-if="row.undoneAt" class="subtle">Undone {{ new Date(row.undoneAt).toLocaleString() }}</span></div>
          <time :datetime="row.occurredAt">{{ new Date(row.occurredAt).toLocaleString() }}</time>
          <button v-if="!row.undoneAt" type="button" class="small-action" :aria-label="'Undo ' + row.itemName + ' × ' + row.quantity" :disabled="locked || historyLoading" @click="confirmUndo(row)">Undo</button>
        </li>
      </ul>
      <LocalPageNav v-if="history" :meta="history.meta" label="Packing history" :busy="historyLoading || busy" @page="loadHistory" />
    </section>
    <LocalModal v-if="undoChoice" title="Undo packing action" @close="undoChoice = null">
      <p>Undo {{ undoChoice.quantity }} × {{ undoChoice.itemName }}?</p>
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
      <button type="button" class="small-action" :disabled="busy || finishing || creating || photosOpen || !!undoChoice" @click="emit('cancel')">Cancel</button>
      <button type="button" class="small-action" :disabled="busy || finishing || !!packingError || creating || photosOpen || sessionUnavailable || !!undoChoice" @click="emit('finish')">{{ finishing ? 'Finishing…' : 'Finish packing' }}</button>
      <span class="subtle">Cancel pauses packing. Saved stock stays in the box.</span>
    </div>
  </section>
</template>
