<script setup lang="ts">
import { computed, ref, watchEffect } from 'vue'
import { parseQuantityEntry, stepQuantityEntry, type CanonicalQuantity, type QuantityBasis, type EntryUnit } from '../quantity'
const props = defineProps<{ id: string; label: string; modelValue: string; basis: QuantityBasis;
  unit: EntryUnit; max?: CanonicalQuantity; allowZero?: boolean; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const options = computed(() => ({ allowZero: props.allowZero, max: props.max }))
const error = computed(() => {
  try {
    parseQuantityEntry(props.modelValue, props.basis, props.unit, options.value)
    return ''
  } catch (cause) {
    return cause instanceof RangeError ? cause.message : 'Invalid quantity.'
  }
})
const input = ref<HTMLInputElement | null>(null)
watchEffect(() => input.value?.setCustomValidity(error.value))
const previous = computed(() => stepQuantityEntry(props.modelValue, props.basis, props.unit, -1, options.value))
const next = computed(() => stepQuantityEntry(props.modelValue, props.basis, props.unit, 1, options.value))
function step(value: string | null) {
  if (!props.disabled && value !== null) emit('update:modelValue', value)
}
</script>
<template>
  <div class="local-quantity-field">
    <label :for="id">{{ label }}<span v-if="unit !== 'count'"> ({{ unit }})</span></label>
    <div class="local-number-stepper local-quantity-stepper" :style="{ '--stepper-digits': Math.max(3, modelValue.length) }">
      <button type="button" :aria-label="'Decrease ' + label" :disabled="disabled || previous === null" @click="step(previous)">−</button>
      <input ref="input" :id="id" :value="modelValue" :disabled="disabled" :inputmode="basis === 'count' ? 'numeric' : 'decimal'"
        :aria-invalid="!!error" :aria-describedby="error ? id + '-error' : undefined" maxlength="22" required
        @input="emit('update:modelValue', ($event.target as HTMLInputElement).value)" />
      <button type="button" :aria-label="'Increase ' + label" :disabled="disabled || next === null" @click="step(next)">+</button>
    </div>
    <small v-if="error" :id="id + '-error'" class="local-quantity-error">{{ error }}</small>
  </div>
</template>
