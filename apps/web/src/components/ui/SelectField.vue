<script setup lang="ts">
import { ref } from 'vue'

// Keep a native select (including its label, options, value, validation,
// keyboard controls and mobile picker). Attributes and events fall through.
const select = ref<HTMLSelectElement | null>(null)
defineExpose({ focus: () => select.value?.focus() })
</script>

<template>
  <select ref="select" class="select-field"><slot /></select>
</template>

<style scoped>
.select-field {
  appearance: none;
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  height: 44px;
  padding: 8px 32px 8px 12px;
  font: inherit;
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 8px;
  background-color: var(--surface);
  background-image: linear-gradient(45deg, transparent 50%, var(--muted) 50%),
    linear-gradient(135deg, var(--muted) 50%, transparent 50%);
  background-position: right 17px center, right 11px center;
  background-size: 6px 6px;
  background-repeat: no-repeat;
}
.select-field:focus-visible { outline: 3px solid var(--forest); outline-offset: 3px; }
.select-field:disabled { opacity: .65; cursor: default; }
.select-field[aria-invalid="true"] { border-color: var(--danger); }
@media (forced-colors: active) {
  .select-field { appearance: auto; background-image: none; padding-right: 12px; }
}
</style>
