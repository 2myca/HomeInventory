<script setup lang="ts">
import { ref } from 'vue'
import LocalModal from './LocalModal.vue'
import LocalCameraScanner from './LocalCameraScanner.vue'
import { isLabelCode } from '../labelCode'
import { isStoredBarcode } from '../productBarcode'
const props = defineProps<{ busy: boolean; error: string; boxOnly?: boolean; locationOnly?: boolean; packingNavigation?: boolean }>()
const emit = defineEmits<{ code: [string]; close: []; pause: [] }>()
const input = ref('')
const validation = ref('')
const autoCamera = ref(true)
function submit(value = input.value) {
  if (props.busy) return
  input.value = value
  autoCamera.value = false
  validation.value = ''
  const code = value.trim()
  if (!isLabelCode(code) && (props.boxOnly || props.locationOnly || !isStoredBarcode(code))) {
    validation.value = props.locationOnly ? 'Enter a Comb location QR code.' : props.boxOnly ? 'Enter a Comb box QR code.' : 'Enter a Comb QR code or numeric product barcode.'
    return
  }
  emit('code', code)
}
</script>
<template>
  <LocalModal title="Scan or enter code" :close-blocked="busy" :packing-navigation="packingNavigation" @close="emit('close')">
    <LocalCameraScanner v-if="!busy" :product-codes="!boxOnly && !locationOnly" :auto-start="autoCamera" @code="submit" />
    <form class="local-container-form" @submit.prevent="submit()">
      <label for="selector-code">{{ locationOnly ? 'Location QR code' : boxOnly ? 'Box QR code' : 'QR or product barcode' }}</label>
      <input id="selector-code" v-model="input" autocomplete="off" maxlength="100" :disabled="busy" @input="validation = ''" required />
      <button type="submit" class="local-primary" :disabled="busy">Find code</button>
      <p v-if="validation || error" role="alert">{{ validation || error }}</p>
      <p v-if="busy" role="status">Finding code…</p>
    </form>
    <button v-if="packingNavigation" type="button" class="small-action" @click="emit('pause')">Pause packing</button>
  </LocalModal>
</template>
