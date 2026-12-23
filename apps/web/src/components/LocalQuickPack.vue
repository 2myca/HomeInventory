<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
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
import { canRetry, inPackingSession } from '../packingRequest'
import { usePackingWrite, expiredMessage } from '../composables/usePackingWrite'
import LocalPageNav from './LocalPageNav.vue'
import LocalIcon from './LocalIcon.vue'
import LocalModal from './LocalModal.vue'
import LocalMediaGallery from './LocalMediaGallery.vue'
import LocalPackingCapture from './LocalPackingCapture.vue'
import ActionMenu from './ui/ActionMenu.vue'
import LocalPackingRowAction from './LocalPackingRowAction.vue'
import BottomSheet from './ui/BottomSheet.vue'
import SearchField from './ui/SearchField.vue'
import BoxPackingBadges from './BoxPackingBadges.vue'
import LocalContainerForm from './LocalContainerForm.vue'
import { type SessionChange } from '../packingSession'
import type { RowSaved } from '../packingRows'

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
const emit = defineEmits<{ cancel: []; review: []; summaryAction: [action: 'print' | 'place' | 'another' | 'done', box: Box]; details: [itemId: string, placementId?: string]; expired: []; catalogueChanged: [] }>()

let active = true
const store = usePackingStore()
const toasts = useToastStore()
const candidate = computed(() => isCandidate(props.inventory))
const box = computed(() => store.activeBox ?? props.box)
const openBoxes = computed(() => store.session?.boxes ?? [])
const openIds = computed(() => openBoxes.value.length ? openBoxes.value.map(row => row.box.id) : [box.value.id])
const sessionError = ref('')
async function change(operation: SessionChange) {
  sessionError.value = ''
  const ok = await store.change(props.inventory, operation, expired)
  if (!ok) sessionError.value = store.error || "Couldn't confirm. Try again"
  return ok
}
const allBoxesOpen = ref(false)
const addBoxOpen = ref(false)
const createBoxOpen = ref(false)
const chipRow = ref<HTMLElement | null>(null)
const overflow = ref(false)
let observer: ResizeObserver | undefined
function measureChips() {
  overflow.value = !!chipRow.value && chipRow.value.scrollWidth > chipRow.value.clientWidth + 1
}
watch(openBoxes, async () => { await nextTick(); measureChips() })
watch(chipRow, row => {
  observer?.disconnect()
  if (row && typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(measureChips)
    observer.observe(row)
  }
  measureChips()
}, { flush: 'post' })
const boxQuery = ref('')
const boxPage = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const boxSearchError = ref('')
let boxSearchGeneration = 0
async function findBoxes(page = 1) {
  const request = ++boxSearchGeneration
  boxSearchError.value = ''
  try {
    const result = await props.inventory.containers({ page, pageSize: 24, ...(boxQuery.value.trim() ? { q: boxQuery.value.trim() } : {}) })
    if (active && request === boxSearchGeneration) boxPage.value = result
  } catch (cause) {
    if (active && request === boxSearchGeneration && !expired(cause)) boxSearchError.value = 'Boxes unavailable. Try again.'
  }
}
function addBox() {
  if (locked.value) return
  addBoxOpen.value = true
  boxQuery.value = ''
  void findBoxes()
}
async function selectBox(id: string, opening = false) {
  if (await change({ kind: opening ? 'open' : 'active', containerId: id })) {
    allBoxesOpen.value = false
    addBoxOpen.value = false
    createBoxOpen.value = false
    summary.value = null
  }
}
async function createdBox(record: Box) {
  createBoxOpen.value = false
  if (record.groupId !== box.value.groupId) { sessionError.value = 'Review the created box before packing.'; return }
  await selectBox(record.id, true)
}
const finishOpen = ref(false)
const closeBoxes = ref(true)
async function finishSession() {
  if (await change({ kind: 'finish', closeBoxes: closeBoxes.value })) { finishOpen.value = false; emit('cancel') }
}
const suggestionHistory = shallowRef<PackingHistory[]>([])
let suggestionGeneration = 0
async function loadSuggestions() {
  const token = props.sessionId
  if (!token) return
  const request = ++suggestionGeneration
  try {
    const rows: PackingHistory[] = []
    for (let page = 1; ; page++) {
      const result = await props.inventory.packingAdditions(token, { page, pageSize: 100 })
      if (!active || request !== suggestionGeneration || token !== props.sessionId) return
      rows.push(...result.data)
      if (page * result.meta.pageSize >= result.meta.totalCount) break
    }
    suggestionHistory.value = rows
  } catch (cause) { if (active && request === suggestionGeneration) expired(cause) }
}

watch(() => [props.accountId, box.value.groupId, props.sessionId] as const,
  ([account, group, session]) => { if (session) store.bindSession(account || 'local', group, session) }, { immediate: true })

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
async function chooseArea(id: string | null) {
  if (await change({ kind: 'area', locationId: id })) {
    areaOpen.value = false
    areaQuery.value = ''
  }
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
  if (row.item.groupId !== box.value.groupId || row.placement.groupId !== box.value.groupId ||
      row.item.id !== row.placement.itemId || row.placement.containerId !== boxId ||
      (row.container && row.container.id !== boxId)) throw new Error('Unexpected box contents')
}
function flashUpdated() {
  updatedFlash.value = true
  if (updatedTimer !== undefined) clearTimeout(updatedTimer)
  updatedTimer = setTimeout(() => { updatedFlash.value = false }, 4000)
}
async function loadContents(own = false) {
  const boxId = box.value.id
  const request = ++contentsGeneration
  contentsLoading.value = contents.value === null
  try {
    const rows: PackingMatch[] = []
    let truncated = false
    for (let number = 1; number <= 5; number++) {
      const response = await props.inventory.containerStock(boxId, { page: number, pageSize: 200 })
      if (!active || request !== contentsGeneration || boxId !== box.value.id) return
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
    return true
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
  inventory: () => props.inventory,
  conflict: () => store.pending?.kind === 'undo'
    ? 'Undo could not be applied: the inventory or session changed, or the action was already undone. Review current inventory.'
    : 'The inventory changed or the request conflicts. Review current inventory before repeating it.',
})
const { busy, pending, blocked, error } = write
const rowAction = shallowRef<{ mode: 'move' | 'aside'; group: ContentGroup } | null>(null)
const rowWriting = ref(false)
const summary = shallowRef<{ box: Box; items: number; packedItems: number; newItems: number; truncated: boolean } | null>(null)
const summarizing = ref(false)
const summaryError = ref('')
const summaryOpen = computed(() => !!summary.value && !summarizing.value)
const now = ref(Date.now())
let retryTimer: ReturnType<typeof setInterval> | undefined
const earlier = computed(() => !captureOpen.value && !rowAction.value ? store.pending : null)
const requiresReview = computed(() => !captureOpen.value && !rowAction.value && store.reviewRequired)
const retryAvailable = computed(() => {
  void now.value // Re-evaluate on the timer as well as each new descriptor.
  return !!earlier.value && !requiresReview.value && inPackingSession(earlier.value, props.sessionId, box.value.id, openIds.value) && canRetry(earlier.value)
})
const captureOpen = ref(false)
const captureStart = ref<CaptureStart>('add')
const captureFile = shallowRef<File | null>(null)
const captureWriting = ref(false)
const camera = ref<HTMLInputElement | null>(null)
const detailsItem = shallowRef<PackingItem | null>(null)
const photoEditing = ref(false)
const undoChoice = shallowRef<PackingHistory | null>(null)
const sessionLocked = computed(() => !props.sessionId || sessionUnavailable.value || props.finishing || store.busy || (!store.session && !!props.packingError))
const locked = computed(() => sessionLocked.value || busy.value || !!pending.value || blocked.value ||
  captureOpen.value || areaOpen.value || !!detailsItem.value || !!undoChoice.value || !!rowAction.value || !!store.pending || store.reviewRequired || summarizing.value || summaryOpen.value || allBoxesOpen.value || addBoxOpen.value || createBoxOpen.value || finishOpen.value)

usePackingRefresh({
  paused: () => busy.value || captureWriting.value || rowWriting.value || props.finishing || store.busy || !!store.pending || summarizing.value,
  refresh: () => refreshContents(),
})

async function refreshContents(own = false) {
  const changed = await store.refreshStates(props.inventory, expired, own)
  if (!active || (!own && (busy.value || captureWriting.value || rowWriting.value || store.busy || !!store.pending))) return
  if (changed && !own) flashUpdated()
  return loadContents(own)
}
watch(() => box.value.id, () => {
  ++contentsGeneration
  contents.value = null
  lastSignature = null
  contentsError.value = ''
  void loadContents(true)
})

function openCapture(start: CaptureStart) {
  if (locked.value) return
  captureStart.value = start
  captureFile.value = null
  captureOpen.value = true
  void loadSuggestions()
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
async function reviewPending() {
  if (busy.value || captureWriting.value || rowWriting.value) return
  closeCapture()
  rowAction.value = null
  const request = store.pending
  const target = request?.kind === 'acquire' ? request.pathIds[0] : request?.kind === 'transfer' && 'containerId' in request.body ? request.body.containerId : null
  if (target && target !== box.value.id) {
    try {
      const result = await props.inventory.containerStock(target, { page: 1, pageSize: 200 })
      for (const row of result.data) validateMatch(row, target)
    } catch (cause) {
      if (!expired(cause)) error.value = 'Destination contents unavailable. Retry review.'
      return
    }
  }
  const refreshed = await refreshContents(true)
  await loadHistory()
  if (active && refreshed && !historyError.value) write.discard()
}
function reviewFromCapture() { void reviewPending() }
function itemCreated() {
  emit('catalogueChanged')
}

function saveLabel(saved: CaptureSaved) {
  const name = typeof saved.amount === 'number' ? (saved.amount === 1 ? saved.item.name : saved.amount + ' × ' + saved.item.name)
    : countedOne(saved.amount) ? saved.item.name : packingItemText(saved.amount, saved.item.name)
  return name + ' → Box ' + (openBoxes.value.find(row => row.box.id === saved.boxId)?.box.number ?? box.value.number)
}
function newestAddition(before: Set<string>, saved: CaptureSaved): PackingHistory | null {
  const found = (history.value?.data ?? []).filter(row => !before.has(row.id) && !row.undoneAt &&
    row.itemId === saved.item.id && (!row.containerId || row.containerId === saved.boxId) && row.kind === saved.kind && sameQuantity(row.quantity, saved.amount))
  return found.length === 1 ? found[0]! : null
}
let lastSaveToast: number | null = null
async function captured(saved: CaptureSaved) {
  closeCapture()
  if (saved.created) store.markCreated(saved.item.id)
  const before = new Set((history.value?.data ?? []).map(row => row.id))
  await Promise.all([refreshContents(true), loadHistory()])
  if (!active) return
  const addition = newestAddition(before, saved)
  // Rapid packing: a new save replaces the previous save's toast instead of
  // queueing behind it. Older actions stay undoable from "This session".
  if (lastSaveToast !== null) toasts.dismiss(lastSaveToast)
  lastSaveToast = toasts.show({ message: saveLabel(saved), timeout: 8000,
    ...(addition ? { action: { label: 'Undo', handler: () => undo(addition) } } : {}) })
  if (saved.wasClosed) toasts.show({ message: 'Box ' + (openBoxes.value.find(row => row.box.id === saved.boxId)?.box.number ?? box.value.number) + ' reopened' })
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
  await afterUndo(await write.run(() => ({ kind: 'undo', pathIds: [row.id], body, ifMatch: null, idempotencyKey: key, label })))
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
  await Promise.all([refreshContents(true), loadHistory()])
}
async function retry() {
  const request = earlier.value
  if (!request || !retryAvailable.value || !canRetry(request) || !inPackingSession(request, props.sessionId, box.value.id, openIds.value)) return
  const result = await write.run(undefined, request)
  if (request.kind === 'undo') { await afterUndo(result); return }
  if (result.status === 'expired') { active = false; emit('expired'); return }
  if (result.status !== 'done' || !active) return
  if (request.kind === 'create') {
    const item = (result.result as { data: PackingItem }).data
    if (item.groupId !== box.value.groupId || item.name !== request.body.name || item.upc !== request.body.upc) {
      store.setPending(null, true)
      error.value = 'Creation response did not match the requested item. Review existing items.'
      return
    }
    store.markCreated(item.id)
    emit('catalogueChanged')
    toasts.show({ message: result.label + '. Choose add another to record stock.' })
  } else toasts.show({ message: result.label + '. Review This session for any available Undo.' })
  await Promise.all([refreshContents(true), loadHistory()])
}
function rowActions(group: ContentGroup) {
  return [
    { label: 'Move to another box', disabled: locked.value, onSelect: () => { if (!locked.value) rowAction.value = { mode: 'move', group } } },
    { label: areaName.value ? 'Set aside in ' + areaName.value : 'Set aside', disabled: locked.value, onSelect: () => { if (!locked.value) rowAction.value = { mode: 'aside', group } } },
    { label: 'Details', disabled: locked.value, onSelect: () => { if (!locked.value) emit('details', group.itemId, group.sources.length === 1 ? group.sources[0]!.placement.id : undefined) } },
  ]
}
async function rowSaved(saved: RowSaved) {
  rowAction.value = null
  const before = new Set((history.value?.data ?? []).map(row => row.id))
  await Promise.all([refreshContents(true), loadHistory()])
  if (!active) return
  const added = (history.value?.data ?? []).filter(row => !before.has(row.id) && !row.undoneAt &&
    row.itemId === saved.itemId && row.kind === saved.kind && (!row.containerId || row.containerId === saved.historyBoxId) &&
    sameQuantity(row.quantity, saved.amount))
  if (lastSaveToast !== null) toasts.dismiss(lastSaveToast)
  lastSaveToast = toasts.show({ message: saved.label, timeout: 8000,
    ...(added.length === 1 ? { action: { label: 'Undo', handler: () => undo(added[0]!) } } : {}) })
  if (saved.reopenedBoxNumber !== undefined) toasts.show({ message: 'Box ' + saved.reopenedBoxNumber + ' reopened' })
  if (saved.rememberArea) await chooseArea(saved.rememberArea)
}
async function doneWithBox() {
  if (locked.value || !props.sessionId) return
  summarizing.value = true
  summaryError.value = ''
  const token = props.sessionId
  try {
    if (!await loadContents(true) || !active || token !== props.sessionId) return
    const currentBox = (await props.inventory.container(box.value.id)).data
    if (!active || token !== props.sessionId) return
    if (currentBox.id !== box.value.id || currentBox.groupId !== box.value.groupId) throw new Error('Unexpected box')
    let newItems = 0
    let packedItems = 0
    // Count confirmed, non-undone acquisition actions across all pages.
    // Types and measured/count quantities must not be summed together.
    for (let page = 1; ; page++) {
      const response = await props.inventory.packingAdditions(token, { page, pageSize: 100 })
      if (!active || token !== props.sessionId) return
      packedItems += response.data.filter(row => row.containerId === currentBox.id && row.kind !== 'transfer_out' && !row.undoneAt).length
      newItems += response.data.filter(row => row.containerId === currentBox.id && row.kind === 'acquire' && !row.undoneAt).length
      if (page * response.meta.pageSize >= response.meta.totalCount) break
    }
    const result = { box: currentBox, items: contents.value?.length ?? 0, packedItems, newItems, truncated: contentsTruncated.value }
    if (await change({ kind: 'close', containerId: currentBox.id })) summary.value = result
  } catch (cause) {
    if (active && !expired(cause)) summaryError.value = 'Could not load the box summary. Retry before finishing.'
  } finally { if (active) summarizing.value = false }
}
function summaryAction(action: 'print' | 'place' | 'another' | 'done') {
  if (!summary.value) return
  const closedBox = summary.value.box
  summary.value = null
  if (store.activeBox && action === 'done') return
  if (store.activeBox && action === 'another') { addBox(); return }
  emit('summaryAction', action, closedBox)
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

onMounted(() => { store.screenOpen = true; measureChips(); retryTimer = setInterval(() => { now.value = Date.now() }, 1000); void loadContents(); void loadHistory() })
onBeforeUnmount(() => {
  active = false
  observer?.disconnect()
  ++suggestionGeneration
  ++boxSearchGeneration
  store.screenOpen = false
  if (retryTimer !== undefined) clearInterval(retryTimer)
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
      <button type="button" class="small-action comb-pack-pause" :disabled="summaryOpen" @click="emit('cancel')">Pause</button>
    </header>
    <div class="comb-open-boxes" v-if="openBoxes.length">
      <div class="comb-box-chip-strip">
      <div class="comb-box-chip-row" ref="chipRow" aria-label="Open boxes">
        <button v-for="entry in openBoxes" :key="entry.box.id" type="button" class="comb-box-chip" :aria-pressed="entry.box.id === box.id" :disabled="locked" @click="selectBox(entry.box.id)">
          <span><strong>Box {{ entry.box.number }}</strong> · {{ entry.box.label || 'Untitled box' }} · {{ entry.itemKinds }}</span>
          <BoxPackingBadges :state="entry" />
        </button>
      </div>
      <button class="small-action" type="button" aria-label="Add open box" :disabled="locked" @click="addBox">+</button>
      </div>
      <div class="comb-pack-session-tools">
        <button v-if="overflow || (openBoxes.length > 2 && !chipRow?.clientWidth)" type="button" class="small-action" :disabled="locked" @click="allBoxesOpen = true">All open boxes</button>
        <button type="button" class="small-action" :disabled="locked" @click="closeBoxes = true; finishOpen = true">Finish packing</button>
        <ActionMenu v-if="openBoxes.find(entry => entry.box.id === box.id)?.state === 'closed'" label="More box actions" :items="[{ label: 'Reopen', disabled: locked, onSelect: () => change({ kind: 'reopen', containerId: box.id }).then(() => undefined) }]" />
      </div>
    </div>
    <div class="quick-pack-heading comb-pack-box">
      <div class="box-number-large">{{ box.number }}</div>
      <div>
        <div class="eyebrow">ACTIVE BOX</div>
        <h2>Packing Box {{ box.number }}</h2>
        <p>{{ box.label || 'Untitled box' }} · {{ box.locationId ? locationPath(box.locationId, locations) : 'Location not assigned' }}</p>
      </div>
    </div>
    <p v-if="sessionError" role="alert">{{ sessionError }}</p>
    <p v-if="packingError && !sessionError" class="alert" role="alert">{{ packingError }} <button type="button" class="small-action" @click="emit('review')">Review current inventory</button></p>
    <p v-if="error" class="alert" role="alert">{{ error }}</p>
    <p v-if="summaryError" class="alert" role="alert">{{ summaryError }}</p>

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
          <ActionMenu :label="'More actions for ' + group.item.name" :items="rowActions(group)" />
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
      <template v-if="earlier || requiresReview">
        <p class="comb-pack-recovery" role="alert">An earlier save couldn't be confirmed. <span v-if="requiresReview">Review current inventory before repeating this action.</span><span v-else-if="earlier && !retryAvailable">{{ inPackingSession(earlier, sessionId, box.id, openIds) ? expiredMessage : 'The packing session changed. Review current inventory.' }}</span></p>
        <button type="button" class="local-primary" :disabled="busy || !retryAvailable" @click="retry">Retry</button>
        <button type="button" class="small-action" :disabled="busy" @click="reviewPending">Review</button>
      </template>
      <template v-else>
        <button type="button" class="comb-pack-action comb-pack-add" :disabled="locked" @click="openCapture('add')"><LocalIcon name="plus" /> Add item</button>
        <button type="button" class="local-scan-action comb-pack-scan" :disabled="locked" @click="openCapture('scan')"><LocalIcon name="qr" /> Scan</button>
        <button type="button" class="local-primary comb-pack-finish" :disabled="locked" @click="doneWithBox">{{ finishing || summarizing ? 'Finishing…' : 'Done with this box' }}</button>
      </template>
    </div>
    <input ref="camera" class="comb-visually-hidden" type="file" accept="image/*" capture="environment" tabindex="-1" aria-hidden="true" @change="cameraChosen" />

    <LocalPackingCapture v-if="captureOpen" :box="box" :session-id="sessionId" :session-locked="sessionLocked" :inventory="inventory"
      :locations="locations" :area-id="store.areaId" :open-boxes="openBoxes" :history="suggestionHistory" :start="captureStart" :photo-file="captureFile"
      @close="closeCapture" @pause="emit('cancel')" @saved="captured" @created="itemCreated" @writing="captureWriting = $event" @review="reviewFromCapture" @expired="emit('expired')" />
    <LocalPackingRowAction v-if="rowAction && sessionId" :mode="rowAction.mode" :group="rowAction.group"
      :box="box" :inventory="inventory" :locations="locations" :session-id="sessionId"
      @close="rowAction = null" @pause="emit('cancel')" @saved="rowSaved" @review="reviewPending" @expired="emit('expired')" @writing="rowWriting = $event" />
    <BottomSheet v-if="summaryOpen && summary" :open="true" :title="'Box ' + summary.box.number + ' · ' + (summary.box.label || 'Untitled box')" @close="summaryAction('done')">
      <p>{{ summary.truncated ? 'At least ' : '' }}{{ summary.items }} item types in this box</p>
      <p>{{ summary.packedItems }} items packed · {{ summary.newItems }} new-item additions this session</p>
      <p>{{ summary.box.locationId ? locationPath(summary.box.locationId, locations) : 'Location not assigned' }}</p>
      <div class="comb-pack-summary-actions">
        <button type="button" class="local-primary" @click="summaryAction('print')">Print label</button>
        <button type="button" class="small-action" @click="summaryAction('place')">Place it</button>
        <button type="button" class="comb-pack-action" @click="summaryAction('another')">Pack another box</button>
        <button type="button" class="small-action" @click="summaryAction('done')">Done</button>
      </div>
    </BottomSheet>
    <BottomSheet v-if="areaOpen" :open="true" title="Packing from" :close-blocked="finishing" @close="areaOpen = false">
      <p v-if="sessionError" role="alert">{{ sessionError }}</p>
      <p class="subtle">Stock from this area is listed first when you add items. It never changes what Save does, and this box's recorded location stays the same.</p>
      <SearchField id="pack-area" label="Area" :query="areaQuery" :selected-id="store.areaId ?? undefined" :options="areaOptions"
        placeholder="Room, closet or shelf" @query="areaQuery = $event" @choose="chooseArea" @search="() => undefined" />
      <button v-if="store.areaId" type="button" class="small-action" @click="chooseArea(null)">Clear area</button>
    </BottomSheet>
    <BottomSheet v-if="allBoxesOpen" :open="true" title="All open boxes" :close-blocked="finishing" @close="allBoxesOpen = false">
      <p v-if="sessionError" role="alert">{{ sessionError }}</p>
      <div class="comb-box-sheet-list">
        <button v-for="entry in openBoxes" :key="entry.box.id" class="comb-box-chip" type="button" :aria-pressed="entry.box.id === box.id" :disabled="finishing" @click="selectBox(entry.box.id)">
          <span>Box {{ entry.box.number }} · {{ entry.box.label || 'Untitled box' }} · {{ entry.itemKinds }}</span><BoxPackingBadges :state="entry" />
        </button>
      </div>
    </BottomSheet>
    <BottomSheet v-if="addBoxOpen && !createBoxOpen" :open="true" title="Open another box" :close-blocked="finishing" @close="addBoxOpen = false">
      <p v-if="sessionError" role="alert">{{ sessionError }}</p>
      <button type="button" class="comb-pack-action" :disabled="finishing" @click="createBoxOpen = true">Create next box</button>
      <SearchField id="open-packing-box" label="Choose existing box" :query="boxQuery"
        :options="(boxPage?.data ?? []).filter(entry => !openIds.includes(entry.id)).map(entry => ({ id: entry.id, label: 'Box ' + entry.number + ' · ' + (entry.label || 'Untitled box') }))"
        :disabled="finishing" placeholder="Search boxes" @query="boxQuery = $event; findBoxes()" @search="findBoxes()" @choose="id => selectBox(id, true)">
        <template #results>
          <p v-if="boxSearchError" role="alert">{{ boxSearchError }}</p>
          <LocalPageNav v-if="boxPage" :meta="boxPage.meta" label="Existing boxes" :busy="finishing" @page="findBoxes" />
        </template>
      </SearchField>
    </BottomSheet>
    <LocalContainerForm v-if="createBoxOpen" :container="null" :inventory="inventory" :locations="locations" :location-warning="false"
      @saved="createdBox" @cancel="createBoxOpen = false" @review="createBoxOpen = false; findBoxes()" @expired="emit('expired')" />
    <BottomSheet v-if="finishOpen" :open="true" title="Finish packing" :close-blocked="finishing" @close="finishOpen = false">
      <p v-if="sessionError" role="alert">{{ sessionError }}</p>
      <label><input v-model="closeBoxes" type="checkbox" :disabled="finishing" /> Close these {{ openBoxes.length }} boxes?</label>
      <p class="subtle">Leave unchecked to keep the boxes open for later.</p>
      <button type="button" class="local-primary" :disabled="finishing" @click="finishSession">Finish session</button>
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
