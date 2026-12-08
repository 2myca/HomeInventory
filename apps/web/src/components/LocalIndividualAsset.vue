<script setup lang="ts">
import LocalModal from './LocalModal.vue'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

const props = defineProps<{
  placementId: string
  itemName: string
  inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']>
}>()
const emit = defineEmits<{ saved: []; review: []; cancel: []; expired: [] }>()
const state = shallowRef<LocalInventory['PlacementAssetState'] | null>(null)
const serial = ref('')
const model = ref('')
const busy = ref(false)
const blocked = ref(false)
const closeBlocked = computed(() => busy.value || blocked.value || (state.value !== null && state.value.quantity !== 1))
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
    const result = await props.inventory.placementAsset(props.placementId)
    if (!active) return
    if (result.data.placementId !== props.placementId) throw new Error('Unexpected placement')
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
  if (!original || original.quantity !== 1 || busy.value || blocked.value) return
  if (serial.value.length > 200 || model.value.length > 200) {
    error.value = 'Use at most 200 characters per field.'
    return
  }
  busy.value = true
  error.value = ''
  try {
    await props.inventory.setPlacementAsset(props.placementId, {
      serialNumber: serial.value.trim() || null, modelNumber: model.value.trim() || null,
    }, original.version)
    if (active) emit('saved')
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
  <LocalModal :title="'Serial & model — ' + itemName" :close-blocked="closeBlocked" @close="emit('cancel')">
  <section class="detail local-container-form">
    <h2>Serial &amp; model — {{ itemName }}</h2>
    <p class="subtle">Track this particular physical unit, not every item in the catalogue. No quantity or location change. Ordinary household information only.</p>
    <p v-if="busy && !state" role="status">Loading asset details…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="!state && !busy" type="button" class="small-action" @click="load">Retry</button>
    <p v-if="state && state.quantity !== 1" role="alert">This placement is no longer a single unit. Review current stock.</p>
    <form v-if="state && state.quantity === 1" aria-label="Individual asset details" @submit.prevent="save">
      <p>{{ state.asset ? 'Individually tracked' : 'Not individually tracked' }}</p>
      <fieldset :disabled="busy || blocked">
        <label for="asset-serial">Serial number (optional)</label>
        <input id="asset-serial" v-model="serial" maxlength="200" />
        <label for="asset-model">Model number (optional)</label>
        <input id="asset-model" v-model="model" maxlength="200" />
        <p class="subtle">Clearing a field does not remove the asset identity. Both fields may be blank.</p>
      </fieldset>
      <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy">{{ busy ? 'Saving…' : state.asset ? 'Save details' : 'Save details for this unit' }}</button>
    </form>
    <button v-if="blocked || (state && state.quantity !== 1)" type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current stock</button>
    <button v-else type="button" class="small-action" :disabled="busy" @click="emit('cancel')">Cancel</button>
  </section>
  </LocalModal>
</template>
