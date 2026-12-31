<script setup lang="ts">
import type { Suggestion } from '../barcodeSuggestions'
defineProps<{ suggestion: Suggestion; disabled?: boolean }>()
const emit = defineEmits<{ create: [] }>()
</script>
<template>
  <div class="barcode-suggestion">
    <span class="subtle">Suggested item type</span>
    <strong>{{ [suggestion.name, suggestion.brand, suggestion.quantity].filter(Boolean).join(' · ') }}</strong>
    <p v-if="suggestion.attribution" class="subtle">
      <a v-if="suggestion.attribution.url" :href="suggestion.attribution.url" target="_blank" rel="noopener noreferrer">{{ suggestion.attribution.text }}</a>
      <span v-else>{{ suggestion.attribution.text }}</span>
    </p>
    <button type="button" class="local-primary" :disabled="disabled" @click="emit('create')" :aria-label="'Create item type: ' + suggestion.name">Create</button>
  </div>
</template>
<style scoped>
.barcode-suggestion { display: grid; gap: 8px; padding: 12px; border: 1px solid var(--color-border, #b5c1b6); border-radius: 12px; overflow-wrap: anywhere; }
.barcode-suggestion p { margin: 0; }
.barcode-suggestion a { display: inline-flex; align-items: center; min-height: 44px; }
.barcode-suggestion button { justify-self: start; min-height: 44px; }
</style>
