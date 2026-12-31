<script setup lang="ts">
import { ref } from 'vue'
import LocalModal from './LocalModal.vue'
import LocalCameraScanner from './LocalCameraScanner.vue'
import { isLabelCode } from '../labelCode'
import { isStoredBarcode } from '../productBarcode'
const props = defineProps<{ busy: boolean; error: string; boxOnly?: boolean; locationOnly?: boolean; barcodeOnly?: boolean; packingNavigation?: boolean }>()
const emit = defineEmits<{ code: [string]; close: []; pause: [] }>()
const input = ref('')
const validation = ref('')
const autoCamera = ref(true)
function submit(value = input.value) {
  if (props.busy) return
  input.value = value
  autoCamera.value = false
  validation.value = ''
  const code = props.barcodeOnly ? value : value.trim()
  if (props.barcodeOnly && !isStoredBarcode(code)) { validation.value = 'Enter 1–64 digits'; return }
  if (!isLabelCode(code) && (props.boxOnly || props.locationOnly || !isStoredBarcode(code))) {
    validation.value = props.locationOnly ? 'Enter a Comb place label.' : props.boxOnly ? 'Enter a Comb box label.' : 'Enter a Comb label or barcode.'
    return
  }
  emit('code', code)
}
</script>
<template>
  <LocalModal title="Scan or enter code" :close-blocked="busy" :packing-navigation="packingNavigation" @close="emit('close')">
    <LocalCameraScanner v-if="!busy" :product-codes="!boxOnly && !locationOnly" :auto-start="autoCamera" @code="submit" />
    <form class="local-container-form" @submit.prevent="submit()">
      <label for="selector-code">{{ locationOnly ? 'Place label' : boxOnly ? 'Box label' : barcodeOnly ? 'Barcode' : 'Comb label or barcode' }}</label>
      <input id="selector-code" v-model="input" autocomplete="off" maxlength="100" :inputmode="barcodeOnly ? 'numeric' : undefined" :disabled="busy" @input="validation = ''" required />
      <button type="submit" class="local-primary" :disabled="busy">{{ barcodeOnly ? 'Add' : 'Find' }}</button>
      <p v-if="validation || error" role="alert">{{ validation || error }}</p>
      <p v-if="busy" role="status">{{ barcodeOnly ? 'Saving…' : 'Looking up…' }}</p>
    </form>
    <button v-if="packingNavigation" type="button" class="small-action" @click="emit('pause')">Pause packing</button>
  </LocalModal>
</template>

