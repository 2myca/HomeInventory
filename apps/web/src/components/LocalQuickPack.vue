<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, assertPackingMatch, positivePackingAmount, packingAmountText, packingItemText, quantityText,
  sameQuantity, countedOne, type PackingClient, type PackingHistory, type PackingItem, type PackingMatch } from '../packingQuantity'
import { groupBoxContents, contentsSignature, type CaptureSaved, type CaptureStart, type ContentGroup } from '../packingRows'
import { locationPath } from '../locationPath'
import { mediaPreview } from '../mediaPreview'
import { usePackingStore } from '../stores/packing'
import { useToastStore } from '../stores/toasts'
import { usePackingRefresh } from '../composables/usePackingRefresh'
import { usePackingWrite } from '../composables/usePackingWrite'
import LocalPageNav from './LocalPageNav.vue'
import LocalIcon from './LocalIcon.vue'
import LocalModal from './LocalModal.vue'
import LocalMediaGallery from './LocalMediaGallery.vue'
import LocalPackingCapture from './LocalPackingCapture.vue'
import BottomSheet from './ui/BottomSheet.vue'
import SearchField from './ui/SearchField.vue'

type Box = LocalInventory['Container']
const props = defineProps<{
  box: Box
  sessionId: string | null
  inventory: PackingClient
  locations: LocalInventory['Location'][]
  finishing: boolean
  packingError: string
  accountId?: string
}>()
const emit = defineEmits<{ cancel: []; review: []; finish: []; expired: []; catalogueChanged: [] }>()

let active = true
const store = usePackingStore()
const toasts = useToastStore()
const candidate = computed(() => isCandidate(props.inventory))
watch(() => [props.accountId, props.box.groupId, props.sessionId] as const,
  ([account, group, session]) => store.bindSession(account || 'local', group, session), { immediate: true })

function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    emit('expired')
    return true
  }
  return false
}

// Area: optional; it only orders search results and suggestions.
const areaOpen = ref(false)
const areaQuery = ref('')
const areaName = computed(() => store.areaId && props.locations.some(row => row.id === store.areaId)
  ? locationPath(store.areaId, props.locations) : '')
const areaOptions = computed(() => {
  const words = areaQuery.value.toLowerCase().split(/\s+/).filter(Boolean)
  return props.locations
    .map(row => ({ id: row.id, label: row.name, detail: locationPath(row.id, props.locations) }))
    .filter(row => words.every(word => row.detail.toLowerCase().includes(word)))
    .sort((a, b) => a.detail.localeCompare(b.detail))
    .slice(0, 40)
})
function chooseArea(id: string | null) {
  store.setArea(id)
  areaOpen.value = false
  areaQuery.value = ''
}

// Box contents, grouped per catalogue item, refreshed live.
const contents = shallowRef<ContentGroup[] | null>(null)
const contentsLoading = ref(false)
const contentsError = ref('')
const contentsTruncated = ref(false)
const updatedFlash = ref(false)
const thumbs = shallowRef<Record<string, string | null>>({})
let contentsGeneration = 0
let lastSignature: string | null = null
let updatedTimer: ReturnType<typeof setTimeout> | undefined
const thumbRequests = new Set<string>()
const created = computed(() => new Set(store.createdItemIds))

function validateMatch(row: PackingMatch, boxId: string) {
  assertPackingMatch(row, candidate.value)
  if (row.item.groupId !== props.box.groupId || row.placement.groupId !== props.box.groupId ||
      row.item.id !== row.placement.itemId || row.placement.containerId !== boxId ||
      (row.container && row.container.id !== boxId)) throw new Error('Unexpected box contents')
}
function flashUpdated() {
  updatedFlash.value = true
  if (updatedTimer !== undefined) clearTimeout(updatedTimer)
  updatedTimer = setTimeout(() => { updatedFlash.value = false }, 4000)
}
async function loadContents(own = false) {
  const boxId = props.box.id
  const request = ++contentsGeneration
  contentsLoading.value = contents.value === null
  try {
    const rows: PackingMatch[] = []
    let truncated = false
    for (let number = 1; number <= 5; number++) {
      const response = await props.inventory.containerStock(boxId, { page: number, pageSize: 200 })
      if (!active || request !== contentsGeneration || boxId !== props.box.id) return
      for (const row of response.data) {
        validateMatch(row, boxId)
        rows.push(row)
      }
      if (number * response.meta.pageSize >= response.meta.totalCount) break
      truncated = number === 5
    }
    const groups = groupBoxContents(rows, boxId)
    const signature = contentsSignature(groups)
    if (!own && lastSignature !== null && signature !== lastSignature) flashUpdated()
    lastSignature = signature
    contents.value = groups
    contentsTruncated.value = truncated
    contentsError.value = ''
    void loadThumbnails(groups)
  } catch (cause) {
    if (!active || request !== contentsGeneration || expired(cause)) return
    contentsError.value = 'Box contents unavailable. Retry to refresh.'
  } finally { if (active && request === contentsGeneration) contentsLoading.value = false }
}
async function loadThumbnails(groups: readonly ContentGroup[]) {
  for (const group of groups) {
    const id = group.itemId
    if (!active || id in thumbs.value || thumbRequests.has(id)) continue
    thumbRequests.add(id)
    try {
      const result = await props.inventory.mediaGallery('item', id, { page: 1, pageSize: 1 })
      const entry = result.data.photos[0]
      if (active) thumbs.value = { ...thumbs.value, [id]: entry ? mediaPreview(entry) ?? null : null }
    } catch (cause) {
      if (expired(cause)) return
      if (active) thumbs.value = { ...thumbs.value, [id]: null }
    } finally { thumbRequests.delete(id) }
  }
}
function forgetThumb(id: string) {
  const next = { ...thumbs.value }
  delete next[id]
  thumbs.value = next
}
function groupAmount(group: ContentGroup) {
  const amount = group.quantity
  return typeof amount === 'number' || amount.unit === 'count' ? '×' + quantityText(amount, true) : quantityText(amount, true)
}

// Confirmed actions of this personal session (existing history + undo).
const history = shallowRef<LocalInventory['PackingAdditionPage'] | V2['PackingAdditionPage'] | null>(null)
const historyLoading = ref(false)
const historyError = ref('')
const sessionUnavailable = ref(false)
let historyGeneration = 0
async function loadHistory(page = 1) {
  const token = props.sessionId
  if (!token) return
  const request = ++historyGeneration
  historyLoading.value = true
  historyError.value = ''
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
    history.value = null
    if (cause instanceof LocalApiError && cause.status === 404) {
      sessionUnavailable.value = true
      historyError.value = 'Packing session changed. Review the current active box.'
    } else historyError.value = 'Packing history unavailable. Retry to refresh.'
  } finally { if (active && request === historyGeneration) historyLoading.value = false }
}
function historyText(row: PackingHistory) {
  return typeof row.quantity === 'number' ? row.itemName + ' × ' + row.quantity : packingItemText(row.quantity, row.itemName)
}

// Screen-level writes: guarded undo (from the toast or the session list).
const write = usePackingWrite({
  isActive: () => active,
  conflict: () => 'Undo could not be applied: the inventory or session changed, or the action was already undone. Review current inventory.',
})
const { busy, pending, blocked, error } = write
const captureOpen = ref(false)
const captureStart = ref<CaptureStart>('add')
const captureFile = shallowRef<File | null>(null)
const captureWriting = ref(false)
const camera = ref<HTMLInputElement | null>(null)
const detailsItem = shallowRef<PackingItem | null>(null)
const photoEditing = ref(false)
const undoChoice = shallowRef<PackingHistory | null>(null)
const sessionLocked = computed(() => !props.sessionId || sessionUnavailable.value || props.finishing || !!props.packingError)
const locked = computed(() => sessionLocked.value || busy.value || !!pending.value || blocked.value ||
  captureOpen.value || areaOpen.value || !!detailsItem.value || !!undoChoice.value)

usePackingRefresh({
  paused: () => busy.value || captureWriting.value || props.finishing,
  refresh: () => loadContents(),
})

function openCapture(start: CaptureStart) {
  if (locked.value) return
  captureStart.value = start
  captureFile.value = null
  captureOpen.value = true
  // Camera first on phones: open it from this tap, while the gesture is live.
  if (start === 'add' && typeof window.matchMedia === 'function' && window.matchMedia('(pointer: coarse)').matches) camera.value?.click()
}
function cameraChosen(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  input.value = ''
  if (file && captureOpen.value) captureFile.value = file
}
function closeCapture() {
  captureOpen.value = false
  captureFile.value = null
}
function reviewFromCapture() {
  closeCapture()
  emit('review')
}
function itemCreated() {
  emit('catalogueChanged')
}

function saveLabel(saved: CaptureSaved) {
  const name = typeof saved.amount === 'number' ? (saved.amount === 1 ? saved.item.name : saved.amount + ' × ' + saved.item.name)
    : countedOne(saved.amount) ? saved.item.name : packingItemText(saved.amount, saved.item.name)
  return name + ' → Box ' + props.box.number
}
function newestAddition(before: Set<string>, saved: CaptureSaved): PackingHistory | null {
  const found = (history.value?.data ?? []).filter(row => !before.has(row.id) && !row.undoneAt &&
    row.itemId === saved.item.id && row.kind === saved.kind && sameQuantity(row.quantity, saved.amount))
  return found.length === 1 ? found[0]! : null
}
let lastSaveToast: number | null = null
async function captured(saved: CaptureSaved) {
  closeCapture()
  if (saved.created) store.markCreated(saved.item.id)
  const before = new Set((history.value?.data ?? []).map(row => row.id))
  await Promise.all([loadContents(true), loadHistory()])
  if (!active) return
  const addition = newestAddition(before, saved)
  // Rapid packing: a new save replaces the previous save's toast instead of
  // queueing behind it. Older actions stay undoable from "This session".
  if (lastSaveToast !== null) toasts.dismiss(lastSaveToast)
  lastSaveToast = toasts.show({ message: saveLabel(saved), timeout: 8000,
    ...(addition ? { action: { label: 'Undo', handler: () => undo(addition) } } : {}) })
  if (saved.photo) await attachPhoto(saved.item, saved.photo)
}

// Photos are linked after the stock save; a failure never loses the item.
async function attachPhoto(item: PackingItem, image: string, previous?: { version: number; uncertain: boolean }) {
  let version: number | undefined
  try {
    const gallery = await props.inventory.mediaGallery('item', item.id, { page: 1, pageSize: 1 })
    if (!active) return
    version = gallery.data.version
    if (previous?.uncertain && version !== previous.version) {
      // The earlier upload may have been stored; never add a duplicate blindly.
      toasts.show({ message: "The photo may already be saved. Check the item's photos." })
      forgetThumb(item.id)
      void loadThumbnails(contents.value ?? [])
      return
    }
    await props.inventory.changeMedia('item', item.id,
      { action: 'upload', title: item.name.slice(0, 200), image, visibility: 'household' }, version)
    if (!active) return
    forgetThumb(item.id)
    void loadThumbnails(contents.value ?? [])
  } catch (cause) {
    if (!active || expired(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === 400 || status === 413) {
      toasts.show({ message: 'Saved without photo. The photo was not accepted.' })
      return
    }
    const attempt = version === undefined ? undefined : { version, uncertain: status === undefined || status >= 500 }
    toasts.show({ message: 'Saved without photo', timeout: 10000,
      action: { label: 'Retry photo', handler: () => attachPhoto(item, image, attempt) } })
  }
}

async function undo(row: PackingHistory) {
  const packingSessionId = props.sessionId
  if (!active) return
  if (!packingSessionId || sessionLocked.value || busy.value || pending.value || blocked.value || captureOpen.value) {
    toasts.show({ message: 'Finish the current action, then undo from This session.' })
    return
  }
  const key = newActionKey()
  const body = { packingSessionId }
  const label = 'Undid ' + packingItemText(row.quantity, row.itemName)
  await afterUndo(await write.run(() => ({ send: () => props.inventory.undoPackingAddition(row.id, body, key), label })))
}
async function afterUndo(outcome: Awaited<ReturnType<typeof write.run>>) {
  if (outcome.status === 'expired') { active = false; emit('expired'); return }
  if (outcome.status === 'conflict') {
    // The strict server check refused it: someone moved or changed the stock.
    write.discard()
    toasts.show({ message: "Changed by someone else. Can't undo." })
    await Promise.all([loadContents(), loadHistory()])
    return
  }
  if (outcome.status !== 'done') return
  toasts.show({ message: outcome.label + '.' })
  await Promise.all([loadContents(true), loadHistory()])
}
async function retry() {
  await afterUndo(await write.run())
}
function confirmUndo(row: PackingHistory) {
  if (locked.value || row.undoneAt || historyLoading.value) return
  undoChoice.value = row
}
function undoConfirmed() {
  const row = undoChoice.value
  undoChoice.value = null
  if (row) void undo(row)
}

function openDetails(item: PackingItem) {
  if (!locked.value) detailsItem.value = item
}
function closeDetails() {
  if (photoEditing.value) return
  const item = detailsItem.value
  detailsItem.value = null
  if (item) { forgetThumb(item.id); void loadThumbnails(contents.value ?? []) }
}

onMounted(() => { void loadContents(); void loadHistory() })
onBeforeUnmount(() => {
  active = false
  ++contentsGeneration
  ++historyGeneration
  if (updatedTimer !== undefined) clearTimeout(updatedTimer)
})
</script>

<template>
  <section class="detail local-quick-pack comb-pack-screen" aria-label="Quick packing">
    <header class="comb-pack-header">
      <button type="button" class="comb-pack-area" :disabled="locked" @click="areaOpen = true">
        <LocalIcon name="location" />
        <span v-if="areaName">Packing from <strong>{{ areaName }}</strong></span>
        <span v-else>Packing from… <span class="subtle">(optional)</span></span>
      </button>
      <button type="button" class="small-action comb-pack-pause" :disabled="busy || finishing || captureOpen || !!undoChoice || !!pending || blocked" @click="emit('cancel')">Pause</button>
    </header>
    <div class="quick-pack-heading comb-pack-box">
      <div class="box-number-large">{{ box.number }}</div>
      <div>
        <div class="eyebrow">ACTIVE BOX</div>
        <h2>Packing Box {{ box.number }}</h2>
        <p>{{ box.label || 'Untitled box' }} · {{ box.locationId ? locationPath(box.locationId, locations) : 'Location not assigned' }}</p>
      </div>
    </div>
    <p v-if="packingError" class="alert" role="alert">{{ packingError }} <button type="button" class="small-action" @click="emit('review')">Review current inventory</button></p>
    <p v-if="error" class="alert" role="alert">{{ error }}</p>

    <section class="comb-pack-contents" aria-label="Box contents">
      <div class="comb-pack-contents-heading">
        <h3>In this box <span v-if="contents" class="subtle">· {{ contents.length }} {{ contents.length === 1 ? 'item' : 'items' }}</span></h3>
        <span v-if="updatedFlash" class="comb-pack-updated" role="status">Updated</span>
      </div>
      <p v-if="contentsLoading" role="status">Loading box contents…</p>
      <p v-if="contentsError" role="alert">{{ contentsError }} <button type="button" class="small-action" @click="loadContents()">Retry</button></p>
      <p v-if="contents && !contents.length" class="empty-note">Nothing recorded in this box yet. Tap Add item.</p>
      <ul v-if="contents?.length" class="comb-pack-rows">
        <li v-for="group in contents" :key="group.itemId" class="comb-pack-row" :class="{ 'comb-pack-row-new': created.has(group.itemId) }">
          <img v-if="thumbs[group.itemId]" class="comb-pack-thumb" :src="thumbs[group.itemId]!" alt="" />
          <span v-else class="comb-pack-thumb comb-pack-thumb-empty" aria-hidden="true"><LocalIcon name="items" /></span>
          <span class="comb-pack-row-name">{{ group.item.name }}</span>
          <button v-if="created.has(group.itemId)" type="button" class="comb-pack-new" :disabled="locked" @click="openDetails(group.item)">New · add details</button>
          <strong class="comb-pack-row-qty">{{ groupAmount(group) }}</strong>
        </li>
      </ul>
      <p v-if="contentsTruncated" class="subtle">Showing the first 1,000 records in this box.</p>
    </section>

    <details class="quick-pack-history" aria-label="Packing additions">
      <summary>This session <span v-if="history" class="subtle">· {{ history.meta.totalCount }} actions</span></summary>
      <p class="subtle">Confirmed actions in this session, not current box contents.</p>
      <p v-if="historyLoading" role="status">Loading packing history…</p>
      <p v-if="historyError" role="alert">{{ historyError }}
        <button v-if="sessionUnavailable" type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current inventory</button>
        <button v-else type="button" class="small-action" :disabled="busy" @click="loadHistory()">Retry history</button>
      </p>
      <p v-if="history && !history.data.length" class="subtle">No confirmed additions in this session yet.</p>
      <ul v-if="history?.data.length" class="results-list">
        <li v-for="row in history.data" :key="row.id">
          <div class="result-info"><strong>{{ historyText(row) }}</strong>
            <span>{{ row.kind === 'acquire' ? 'Added new' : 'Moved existing' }}</span>
            <span v-if="row.undoneAt" class="subtle">Undone {{ new Date(row.undoneAt).toLocaleString() }}</span></div>
          <time :datetime="row.occurredAt">{{ new Date(row.occurredAt).toLocaleString() }}</time>
          <button v-if="!row.undoneAt" type="button" class="small-action" :aria-label="'Undo ' + historyText(row)" :disabled="locked || historyLoading" @click="confirmUndo(row)">Undo</button>
        </li>
      </ul>
      <LocalPageNav v-if="history" :meta="history.meta" label="Packing history" :busy="historyLoading || busy" @page="loadHistory" />
    </details>

    <div class="comb-pack-bar" role="group" aria-label="Packing actions">
      <template v-if="pending || blocked">
        <button v-if="!blocked" type="button" class="local-primary" :disabled="busy" @click="retry">{{ busy ? 'Saving…' : 'Retry same request' }}</button>
        <button type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current inventory</button>
      </template>
      <template v-else>
        <button type="button" class="comb-pack-action comb-pack-add" :disabled="locked" @click="openCapture('add')"><LocalIcon name="plus" /> Add item</button>
        <button type="button" class="local-scan-action comb-pack-scan" :disabled="locked" @click="openCapture('scan')"><LocalIcon name="qr" /> Scan</button>
        <button type="button" class="local-primary comb-pack-finish" :disabled="busy || finishing || !!packingError || captureOpen || sessionUnavailable || !!undoChoice" @click="emit('finish')">{{ finishing ? 'Finishing…' : 'Finish' }}</button>
      </template>
    </div>
    <p v-if="pending || blocked" class="subtle">Leaving discards the in-memory retry key. Review inventory before repeating an uncertain action.</p>
    <input ref="camera" class="comb-visually-hidden" type="file" accept="image/*" capture="environment" tabindex="-1" aria-hidden="true" @change="cameraChosen" />

    <LocalPackingCapture v-if="captureOpen" :box="box" :session-id="sessionId" :session-locked="sessionLocked" :inventory="inventory"
      :locations="locations" :area-id="store.areaId" :start="captureStart" :photo-file="captureFile"
      @close="closeCapture" @saved="captured" @created="itemCreated" @writing="captureWriting = $event" @review="reviewFromCapture" @expired="emit('expired')" />
    <BottomSheet v-if="areaOpen" :open="true" title="Packing from" @close="areaOpen = false">
      <p class="subtle">Stock from this area is listed first when you add items. It never changes what Save does, and this box's recorded location stays the same.</p>
      <SearchField id="pack-area" label="Area" :query="areaQuery" :selected-id="store.areaId ?? undefined" :options="areaOptions"
        placeholder="Room, closet or shelf" @query="areaQuery = $event" @choose="chooseArea" @search="() => undefined" />
      <button v-if="store.areaId" type="button" class="small-action" @click="chooseArea(null)">Clear area</button>
    </BottomSheet>
    <BottomSheet v-if="detailsItem" :open="true" :title="detailsItem.name" :close-blocked="photoEditing" @close="closeDetails">
      <LocalMediaGallery :key="detailsItem.id" kind="item" :resource-id="detailsItem.id" :resource-title="detailsItem.name" :inventory="inventory"
        @editing="photoEditing = $event" @expired="emit('expired')" />
      <p class="subtle">Serial number, purchase date and condition are edited from the item in Items after you finish packing.</p>
    </BottomSheet>
    <LocalModal v-if="undoChoice" title="Undo packing action" @close="undoChoice = null">
      <p>Undo {{ packingItemText(undoChoice.quantity, undoChoice.itemName) }}?</p>
      <p class="subtle">{{ undoChoice.kind === 'acquire' ? 'This removes the newly recorded quantity, not the catalogue item or its photographs.' : 'This returns the recorded quantity to its original placement without changing total stock.' }} Only unchanged stock can be reversed. Make sure the physical items match the correction.</p>
      <div class="local-form-actions">
        <button type="button" class="local-primary" @click="undoConfirmed">Confirm undo</button>
        <button type="button" class="small-action" @click="undoChoice = null">Keep action</button>
      </div>
    </LocalModal>
  </section>
</template>
