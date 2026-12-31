<script setup lang="ts">
import { computed } from 'vue'
const props = withDefaults(defineProps<{ id: string; label: string; modelValue: string | number; min?: number; max: number; digits?: number; optional?: boolean; disabled?: boolean; invalid?: boolean; describedBy?: string }>(), { min: 1, digits: 3 })
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const current = computed(() => /^\d+$/.test(String(props.modelValue)) ? Number(props.modelValue) : null)
function step(delta: number) {
  if (props.disabled || props.max < props.min) return
  const value = current.value
  emit('update:modelValue', String(Math.max(props.min, Math.min(props.max, value === null ? props.min : value + delta))))
}
</script>
<template>
  <div class="local-number-stepper" :style="{ '--stepper-digits': Math.max(digits, String(modelValue).length) }">
    <button type="button" :aria-label="'Decrease ' + label" :disabled="disabled || max < min || (current !== null && current <= min)" @click="step(-1)">−</button>
    <input :id="id" :value="modelValue" :disabled="disabled" inputmode="numeric" pattern="[0-9]+" :maxlength="String(max).length" :required="!optional"
      :aria-invalid="invalid || undefined" :aria-describedby="describedBy"
      @input="emit('update:modelValue', ($event.target as HTMLInputElement).value)" />
    <button type="button" :aria-label="'Increase ' + label" :disabled="disabled || max < min || (current !== null && current >= max)" @click="step(1)">+</button>
  </div>
</template>
