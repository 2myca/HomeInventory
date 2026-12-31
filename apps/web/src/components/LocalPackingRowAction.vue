<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import type { LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { LocalApiError, newActionKey } from '../localApi'
import { isCandidate, catalogueBasis, packingAmountText, packingItemText, type PackingClient, type PackingAmount } from '../packingQuantity'
import { compareQuantities, parseQuantityEntry } from '../quantity'
import { locationPath } from '../locationPath'
import type { ContentGroup, RowSaved } from '../packingRows'
import { usePackingStore } from '../stores/packing'
import { usePackingWrite } from '../composables/usePackingWrite'
import { canRetry } from '../packingRequest'
import BottomSheet from './ui/BottomSheet.vue'
import SearchField from './ui/SearchField.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import LocalQuantityInput from './LocalQuantityInput.vue'
import LocalPageNav from './LocalPageNav.vue'

const props = defineProps<{
  mode: 'move' | 'aside'; group: ContentGroup; box: LocalInventory['Container']
  locations: LocalInventory['Location'][]; inventory: PackingClient; sessionId: string
}>()
const emit = defineEmits<{ close: []; pause: []; saved: [RowSaved]; expired: []; review: []; writing: [boolean] }>()
const store = usePackingStore()
let active = true
let generation = 0
const write = usePackingWrite({ isActive: () => active, inventory: () => props.inventory })
const { busy, pending, blocked, error } = write
const sourceId = ref(props.group.sources.length === 1 ? props.group.sources[0]!.placement.id : '')
const source = computed(() => props.group.sources.find(row => row.placement.id === sourceId.value)?.placement)
const quantity = ref('1')
const basis = computed(() => isCandidate(props.inventory) ? catalogueBasis(props.group.item) : 'count')
const max = computed(() => source.value?.quantity)
function selectSource(id: string) {
  sourceId.value = id
  const amount = source.value?.quantity
  quantity.value = amount && typeof amount !== 'number' && compareQuantities(parseQuantityEntry('1', basis.value, basis.value), amount) > 0
    ? amount.amount : '1'
}
if (sourceId.value) selectSource(sourceId.value)
const query = ref('')
const area = computed(() => props.locations.find(row => row.id === store.areaId && row.groupId === props.box.groupId))
const destination = ref(props.mode === 'aside' ? area.value?.id ?? '' : '')
const remember = ref(false)
const boxes = shallowRef<LocalInventory['ContainerPage'] | null>(null)
const loading = ref(false)
const searchError = ref('')
const options = computed(() => {
  if (props.mode === 'move') return (boxes.value?.data ?? []).filter(row => row.id !== props.box.id && row.groupId === props.box.groupId)
    .map(row => ({ id: row.id, label: 'Box ' + row.number + ' · ' + (row.label || 'Untitled box') }))
  const term = query.value.toLowerCase()
  return props.locations.filter(row => row.groupId === props.box.groupId)
    .map(row => ({ id: row.id, label: row.name, detail: locationPath(row.id, props.locations) }))
    .filter(row => row.detail.toLowerCase().includes(term))
})
const selectedLabel = ref(area.value ? locationPath(area.value.id, props.locations) : '')
async function findBoxes(page = 1) {
  if (props.mode !== 'move') return
  const request = ++generation
  loading.value = true
  searchError.value = ''
  try {
    const result = await props.inventory.containers({ page, pageSize: 24, ...(query.value.trim() ? { q: query.value.trim() } : {}) })
    if (active && request === generation) boxes.value = result
  } catch (cause) {
    if (!active || request !== generation) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else searchError.value = 'Boxes unavailable. Retry search.'
  } finally { if (active && request === generation) loading.value = false }
}
function chooseDestination(id: string) {
  const row = options.value.find(row => row.id === id)
  if (!row) return
  destination.value = id
  selectedLabel.value = row.label
}
function changeQuery(value: string) {
  query.value = value
  destination.value = ''
  selectedLabel.value = ''
  void findBoxes()
}
let savedMeta: Omit<RowSaved, 'label'> | null = null
const preparing = ref(false)
const locked = computed(() => preparing.value || busy.value || !!pending.value || blocked.value)
async function save() {
  if (!active || preparing.value || busy.value || blocked.value) return
  preparing.value = true
  emit('writing', true)
  try {
    let reopenedBoxNumber: number | undefined
    if (!pending.value && props.mode === 'move' && destination.value) {
      const selectedBox = boxes.value?.data.find(row => row.id === destination.value)
      try {
        if ((await props.inventory.containerPackingState(destination.value)).data.state === 'closed') reopenedBoxNumber = selectedBox?.number
      } catch (cause) {
        if (cause instanceof LocalApiError && cause.status === 401) { emit('expired'); return }
      }
    }
    if (!active) return
    const result = await write.run(() => {
      const placement = source.value
      if (!placement || placement.containerId !== props.box.id || placement.groupId !== props.box.groupId ||
          !destination.value || destination.value === props.box.id || !props.sessionId) throw new Error('Choose stock and a destination.')
      const limit = placement.quantity
      const amount = typeof limit === 'number' ? Number(quantity.value) : parseQuantityEntry(quantity.value, basis.value, basis.value, { max: limit })
      if (typeof limit === 'number' && (!/^[0-9]+$/.test(quantity.value) || typeof amount !== 'number' ||
          !Number.isSafeInteger(amount) || amount < 1 || amount > limit)) throw new Error('Enter a positive quantity within the available amount.')
      const destinationBody = props.mode === 'move' ? { containerId: destination.value } : { locationId: destination.value }
      const body: LocalInventory['TransferPlacement'] | V2['TransferPlacement'] = typeof amount === 'number'
        ? { quantity: amount, ...destinationBody, packingSessionId: props.sessionId }
        : { quantity: amount, ...destinationBody, packingSessionId: props.sessionId }
      const inbound = props.mode === 'move' && store.session?.boxes.some(row => row.box.id === destination.value)
      savedMeta = { kind: inbound ? 'transfer' : 'transfer_out', itemId: props.group.itemId, amount: amount as PackingAmount,
        historyBoxId: inbound ? destination.value : props.box.id,
        ...(props.mode === 'aside' && remember.value ? { rememberArea: destination.value } : {}),
        ...(reopenedBoxNumber === undefined ? {} : { reopenedBoxNumber }) }
      const itemText = packingItemText(amount, props.group.item.name)
      const label = props.mode === 'move' ? itemText + ' → ' + selectedLabel.value : 'Set aside ' + itemText + ' in ' + selectedLabel.value
      return { kind: 'transfer', pathIds: [placement.id], body, ifMatch: placement.version, idempotencyKey: newActionKey(), label }
    })
    if (!active) return
    if (result.status === 'expired') emit('expired')
    if (result.status === 'done') {
      if (savedMeta) emit('saved', { ...savedMeta, label: result.label })
    }
  } finally { preparing.value = false; if (active) emit('writing', false) }
}
onMounted(() => { void findBoxes() })
onBeforeUnmount(() => { active = false; ++generation; emit('writing', false) })
</script>

<template>
  <BottomSheet :open="true" :title="mode === 'move' ? 'Move to another box' : 'Set aside'" :close-blocked="locked"
    packing-navigation @close="emit('close')">
    <p><strong>{{ group.item.name }}</strong></p>
    <fieldset v-if="group.sources.length > 1" :disabled="locked">
      <legend>Choose which stock to move</legend>
      <label v-for="row in group.sources" :key="row.placement.id" class="comb-pack-source">
        <input type="radio" name="pack-source" :value="row.placement.id" :checked="sourceId === row.placement.id" @change="selectSource(row.placement.id)" />
        {{ packingAmountText(row.placement.quantity) }} · {{ row.placement.notes || row.placement.locationNote || 'Stock ' + (group.sources.indexOf(row) + 1) }}
      </label>
    </fieldset>
    <div v-if="mode === 'aside' && area"><p>Set aside in {{ locationPath(area.id, locations) }}</p></div>
    <template v-else>
      <SearchField id="pack-row-destination" :label="mode === 'move' ? 'Destination box' : 'Set aside location'" :query="query"
        :selected-id="destination || undefined" :options="options" :loading="loading" :disabled="locked"
        placeholder="Search" @query="changeQuery" @choose="chooseDestination" @search="findBoxes()">
        <template #results>
          <p v-if="searchError" role="alert">{{ searchError }}</p>
          <LocalPageNav v-if="boxes" :meta="boxes.meta" label="Destination boxes" :busy="loading" @page="findBoxes" />
        </template>
      </SearchField>
      <label v-if="mode === 'aside'"><input v-model="remember" type="checkbox" :disabled="locked" /> Also use this as the packing area</label>
    </template>
    <div v-if="typeof max === 'number'">
      <label for="pack-row-quantity">Quantity</label>
      <LocalNumberStepper id="pack-row-quantity" v-model="quantity" label="quantity" :max="max" :digits="2" :disabled="locked" />
    </div>
    <LocalQuantityInput v-else-if="max" id="pack-row-quantity" v-model="quantity" label="Quantity" :basis="basis" :unit="basis" :max="max" :disabled="locked" />
    <p v-if="error" role="alert">{{ error }}</p>
    <div class="local-form-actions">
      <button type="button" class="local-primary" :disabled="preparing || busy || blocked || (!!pending && !canRetry(pending)) || !source || !destination" @click="save">
        {{ preparing || busy ? 'Saving…' : pending ? 'Retry same request' : mode === 'move' ? 'Move' : 'Set aside' }}</button>
      <button v-if="pending || blocked" type="button" class="small-action" :disabled="preparing || busy" @click="emit('review')">Review current inventory</button>
    </div>
    <button type="button" class="small-action" @click="emit('pause')">Pause packing</button>
    <p v-if="pending && !canRetry(pending)" role="alert">The safe retry window ended. Review current inventory before repeating this action.</p>
  </BottomSheet>
</template>
