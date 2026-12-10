<script setup lang="ts">
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import type { QuantityBasis } from '../quantity'
defineProps<{ modelValue: QuantityBasis; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: QuantityBasis] }>()
const choices: { value: QuantityBasis; label: string }[] = [
  { value: 'count', label: 'Count' }, { value: 'g', label: 'Mass' },
  { value: 'mL', label: 'Volume' }, { value: 'mm', label: 'Length' },
]
</script>
<template>
  <div class="local-quantity-basis">
    <strong>Inventory measurement</strong>
    <LocalChoiceButtons label="Inventory measurement" :model-value="modelValue" :options="choices"
      :disabled="disabled" @update:model-value="emit('update:modelValue', $event)" />
    <p class="subtle">This basis is fixed after creation. {{ modelValue === 'count' ? 'Record whole units.' :
      modelValue === 'g' ? 'Enter mass in mg, g or kg.' : modelValue === 'mL' ? 'Enter volume in mL or L.' : 'Enter length in mm, cm or m.' }}</p>
  </div>
</template>
