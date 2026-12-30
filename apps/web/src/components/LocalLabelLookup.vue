<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, onMounted, onBeforeUnmount } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { InventoryClient } from '../packingQuantity'
import { isLabelCode } from '../labelCode'
import { isStoredBarcode } from '../productBarcode'
import { locationPath } from '../locationPath'
import ModuleScanActions from './ModuleScanActions.vue'
import LocalCameraScanner from './LocalCameraScanner.vue'

const props = defineProps<{ inventory: InventoryClient; locations: LocalInventory['Location'][]; selectionKind?: 'container' | 'location'; openLocations?: boolean; searchMode?: boolean; hideClose?: boolean; autoStartCamera?: boolean; productCodes?: boolean }>()
const emit = defineEmits<{ box: [string]; location: [LocalInventory['Location']]; expired: []; close: []; selected: [LocalInventory['LabelResolution']]; barcode: [string] }>()
const expanded = ref(!!props.selectionKind || !!props.searchMode)
const input = ref('')
const manualInput = ref<HTMLInputElement | null>(null)
const camera = ref<InstanceType<typeof LocalCameraScanner> | null>(null)
const phone = ref(window.innerWidth <= 700)
const phoneScanner = computed(() => props.searchMode && phone.value)
const manual = ref(false)
function resize() { phone.value = window.innerWidth <= 700 }
const result = shallowRef<LocalInventory['LabelResolution'] | null>(null)
const resultPath = computed(() => {
  const resolved = result.value
  if (!resolved || resolved.kind !== 'location') return ''
  const location = resolved.location
  return locationPath(location.id, [...props.locations.filter(row => row.id !== location.id), location])
})
const busy = ref(false)
const autoCamera = ref(!!props.searchMode && props.autoStartCamera !== false)
async function typeCode() {
  autoCamera.value = false
  manual.value = true // Unmounting the scanner stops even an in-flight camera acquisition.
  await nextTick()
  manualInput.value?.focus()
}
async function useCamera() {
  autoCamera.value = true
  manual.value = false
  await nextTick()
  camera.value?.focusAction()
}
const error = ref('')
let generation = 0
function clear() {
  ++generation
  busy.value = false
  result.value = null
  error.value = ''
}
function toggle() {
  expanded.value = !expanded.value
  clear()
  input.value = ''
}
function scanned(code: string) {
  input.value = code
  void lookup()
}
async function lookup() {
  clear()
  autoCamera.value = false
  const code = input.value.trim()
  if (props.productCodes && !props.selectionKind && isStoredBarcode(code)) {
    emit('barcode', code)
    return
  }
  if (!isLabelCode(code)) {
    error.value = props.productCodes && !props.selectionKind
      ? 'Enter a Comb QR code or numeric product barcode. Legacy URLs and other labels are not supported.'
      : 'Enter a Comb QR code. Legacy URLs, UPCs and other labels are not supported here.'
    return
  }
  const request = generation
  busy.value = true
  try {
    const response = await props.inventory.resolveLabel(code)
    if (request === generation) {
      if (props.selectionKind && response.data.kind !== props.selectionKind) {
        error.value = props.selectionKind === 'container' ? 'Scan a box label.' : 'Scan a location label.'
      } else if (props.selectionKind || props.searchMode) emit('selected', response.data)
      else result.value = response.data
    }
  } catch (cause) {
    if (request !== generation) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = cause instanceof LocalApiError && cause.status === 404
      ? 'Label not found in this inventory.' : 'Unable to resolve label. Try again.'
  } finally {
    if (request === generation) busy.value = false
  }
}
onMounted(() => window.addEventListener('resize', resize))
onBeforeUnmount(() => { ++generation; window.removeEventListener('resize', resize) })
</script>
<template>
  <section class="local-label-lookup" aria-label="Find by QR code">
    <button v-if="searchMode && !hideClose" type="button" class="small-action" @click="emit('close')">Close scanner</button>
    <button v-else-if="!searchMode" type="button" class="small-action" :aria-expanded="expanded" @click="toggle">{{ expanded ? 'Close QR lookup' : 'Find by QR code' }}</button>
    <template v-if="expanded">
      <form v-if="!phoneScanner || manual" class="local-form-actions" @submit.prevent="lookup">
        <label for="local-qr-code">{{ productCodes && !selectionKind ? 'Paste or scan a QR code or product barcode' : 'Paste or scan a Comb label code' }}</label>
        <input ref="manualInput" id="local-qr-code" v-model="input" maxlength="100" autocomplete="off" @input="clear" required />
        <button type="submit" class="small-action" :disabled="busy">Find label</button>
      </form>
      <LocalCameraScanner v-if="!busy && (!phoneScanner || !manual)" ref="camera" :phone-layout="phoneScanner" :auto-start="autoCamera" :product-codes="productCodes && !selectionKind" @code="scanned" />
      <template v-if="phoneScanner">
        <button v-if="!manual" type="button" class="text-button scanner-mode-action" :disabled="busy" @click="typeCode">Type a code instead</button>
        <button v-else type="button" class="small-action scanner-mode-action" :disabled="busy" @click="useCamera">Use camera</button>
      </template>
      <p class="subtle">Camera, manual entry or keyboard scanner. Lookup never moves or confirms anything.</p>
      <p v-if="busy" role="status">Finding label…</p>
      <p v-if="error" class="alert" role="alert">{{ error }}</p>
      <div v-if="result" class="local-label-result">
        <template v-if="result.kind === 'container'">
          <strong>Box {{ result.container.number }} · {{ result.container.label || 'Untitled box' }}</strong>
          <button type="button" class="small-action" @click="result && result.kind === 'container' && emit('box', result.container.id)">Open box</button>
        </template>
        <template v-else>
          <strong>{{ result.location.name }}</strong>
          <p class="subtle">{{ resultPath }}</p>
          <button v-if="!selectionKind && openLocations" type="button" class="small-action" @click="result && result.kind === 'location' && emit('location', result.location)">Open location</button>
        </template>
        <ModuleScanActions v-if="!selectionKind" :resolution="result" :disabled="busy" />
      </div>
    </template>
  </section>
</template>
