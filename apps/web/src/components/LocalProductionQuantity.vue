<script setup lang="ts">
import { computed, ref } from 'vue'
import LocalQuantityInput from './LocalQuantityInput.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import { convertQuantityEntry, entryUnits, type QuantityBasis, type EntryUnit, type CanonicalQuantity } from '../quantity'
const props = defineProps<{ id: string; label: string; basis: QuantityBasis; unit: EntryUnit; modelValue: string; max?: CanonicalQuantity; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [string]; 'update:unit': [EntryUnit] }>()
const options = computed(() => entryUnits[props.basis].map(value => ({ value, label: value })))
const error = ref('')
function change(unit: EntryUnit) {
  if (unit === props.unit || props.disabled) return
  try {
    const converted = convertQuantityEntry(props.modelValue, props.basis, props.unit, unit, { max: props.max })
    emit('update:modelValue', converted)
    emit('update:unit', unit)
    error.value = ''
  } catch { error.value = 'This amount cannot be represented exactly in the selected unit.' }
}
</script>
<template>
  <LocalChoiceButtons v-if="options.length > 1" :label="label + ' unit'" :options="options" :model-value="unit" :disabled="disabled" @update:model-value="change" />
  <LocalQuantityInput :id="id" :label="label" :basis="basis" :unit="unit" :model-value="modelValue" :max="max" :disabled="disabled" @update:model-value="error = ''; emit('update:modelValue', $event)" />
  <p v-if="error" role="alert">{{ error }}</p>
</template>
