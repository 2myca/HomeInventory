<script setup lang="ts">
import LocalModal from './LocalModal.vue'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, eligibleAssetCount, countedOne, countedMultiple, sameQuantity, quantityText,
  type InventoryClient, type PackingAmount } from '../packingQuantity'
import { subtractQuantities } from '../quantity'

const props = defineProps<{
  placementId: string
  itemName: string
  expectedQuantity: PackingAmount
  itemId?: string
  inventory: InventoryClient
}>()
const emit = defineEmits<{ saved: [placementId: string]; review: []; cancel: []; expired: [] }>()
const state = shallowRef<LocalInventory['PlacementAssetState'] | V2['PlacementAssetState'] | null>(null)
const serial = ref('')
const model = ref('')
const busy = ref(false)
const blocked = ref(false)
const candidate = computed(() => isCandidate(props.inventory))
const eligible = computed(() => !!state.value && eligibleAssetCount(state.value.quantity, candidate.value) &&
  sameQuantity(state.value.quantity, props.expectedQuantity) && (countedOne(state.value.quantity) || !state.value.asset))
const grouped = computed(() => eligible.value && !!state.value && countedMultiple(state.value.quantity))
const remaining = computed(() => {
  const amount = state.value?.quantity
  if (!grouped.value || amount === undefined) return ''
  return typeof amount === 'number' ? String(amount - 1)
    : quantityText(subtractQuantities(amount, { amount: '1', unit: 'count' }))
})
const closeBlocked = computed(() => busy.value || blocked.value || (state.value !== null && !eligible.value))
const error = ref('')
let active = true

function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    emit('expired')
    return true
  }
  return false
}
async function load() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  state.value = null
  try {
    const inventory = props.inventory
    // Candidate row actions can originate from a list that has no lot metadata.
    // Read the authoritative stock before opening individual fields.
    const stock = isCandidate(inventory) ? (await inventory.stockDetails(props.placementId)).data : null
    if (!active) return
    if (isCandidate(inventory) && (!stock || !props.itemId || stock.itemId !== props.itemId ||
        stock.placementId !== props.placementId || stock.lot || !eligibleAssetCount(stock.quantity, true) ||
        !sameQuantity(stock.quantity, props.expectedQuantity) ||
        (countedMultiple(stock.quantity) && stock.assetId))) {
      blocked.value = true
      error.value = 'Individual details require positive counted stock without a batch. Review current stock.'
      return
    }
    const result = await inventory.placementAsset(props.placementId)
    if (!active) return
    if (result.data.placementId !== props.placementId ||
        (stock && (!sameQuantity(result.data.quantity, stock.quantity) || result.data.version !== stock.version ||
          (result.data.asset?.id ?? null) !== stock.assetId))) throw new Error('Unexpected placement')
    state.value = result.data
    serial.value = result.data.asset?.serialNumber ?? ''
    model.value = result.data.asset?.modelNumber ?? ''
  } catch (cause) {
    if (active && !expired(cause)) error.value = 'Asset details could not be loaded.'
  } finally {
    if (active) busy.value = false
  }
}
async function save() {
  const original = state.value
  if (!original || !eligible.value || busy.value || blocked.value) return
  if (serial.value.length > 200 || model.value.length > 200) {
    error.value = 'Use at most 200 characters per field.'
    return
  }
  busy.value = true
  error.value = ''
  try {
    const split = countedMultiple(original.quantity)
    const result = await props.inventory.setPlacementAsset(props.placementId, {
      serialNumber: serial.value.trim() || null, modelNumber: model.value.trim() || null,
      ...(split ? { identifyOne: true as const } : {}),
    }, original.version)
    const unit = result.data
    if (!unit.asset || !eligibleAssetCount(unit.quantity, candidate.value) || !countedOne(unit.quantity) ||
        (original.asset && unit.asset.id !== original.asset.id) ||
        (split ? unit.placementId === props.placementId || unit.version !== 1 :
          unit.placementId !== props.placementId || unit.version !== original.version + 1)) {
      throw new Error('Unexpected saved unit')
    }
    if (active) emit('saved', unit.placementId)
  } catch (cause) {
    if (!active || expired(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === undefined || status >= 500 || [404, 409, 412, 428].includes(status)) {
      blocked.value = true
      error.value = 'Save could not be confirmed or the placement changed. Review current stock before editing again.'
    } else {
      error.value = 'Unable to save asset details. Check the fields and your permission.'
    }
  } finally {
    if (active) busy.value = false
  }
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false })
</script>

<template>
  <LocalModal :title="(grouped ? 'Identify one item — ' : 'Serial & model — ') + itemName" :close-blocked="closeBlocked" @close="emit('cancel')">
  <section class="detail local-container-form">
    <h2>{{ grouped ? 'Identify one item' : 'Serial & model' }} — {{ itemName }}</h2>
    <p class="subtle">Track this particular physical unit, not every item in the catalogue. No change to total quantity or location. Ordinary household information only.</p>
    <p v-if="busy && !state" role="status">Loading asset details…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="!state && !busy && !blocked" type="button" class="small-action" @click="load">Retry</button>
    <p v-if="state && !eligible" role="alert">The recorded quantity or identity changed. Review current stock.</p>
    <form v-if="state && eligible" aria-label="Individual asset details" @submit.prevent="save">
      <p v-if="grouped">Separate one of {{ quantityText(state.quantity) }} units for individual details. {{ remaining }} will remain grouped at this location; the total stays {{ quantityText(state.quantity) }}. Nothing moves or is added.</p>
      <p v-else>{{ state.asset ? 'Individually tracked' : 'Not individually tracked' }}</p>
      <fieldset :disabled="busy || blocked">
        <label for="asset-serial">Serial number (optional)</label>
        <input id="asset-serial" v-model="serial" maxlength="200" />
        <label for="asset-model">Model number (optional)</label>
        <input id="asset-model" v-model="model" maxlength="200" />
        <p class="subtle">Clearing a field does not remove the asset identity. Both fields may be blank.</p>
      </fieldset>
      <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy">{{ busy ? 'Saving…' : grouped ? 'Identify one item' : state.asset ? 'Save details' : 'Save details for this unit' }}</button>
    </form>
    <button v-if="blocked || (state && !eligible)" type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current stock</button>
    <button v-else type="button" class="small-action" :disabled="busy" @click="emit('cancel')">Cancel</button>
  </section>
  </LocalModal>
</template>
