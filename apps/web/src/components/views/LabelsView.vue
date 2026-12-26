<script setup lang="ts">
import type { LocalInventory } from '../../localApi'
import type { InventoryClient } from '../../packingQuantity'
import LocalLabelLookup from '../LocalLabelLookup.vue'

defineProps<{ inventory: InventoryClient; locations: LocalInventory['Location'][] }>()
const emit = defineEmits<{ box: [string]; location: [LocalInventory['Location']]; expired: [] }>()
</script>

<template>
  <section aria-label="Labels">
    <h1 class="comb-visually-hidden">Labels</h1>
    <h2>Labels</h2>
    <p>Find an existing QR label to open its box or location. Preview and print labels from the corresponding record.</p>
    <LocalLabelLookup :inventory="inventory" :locations="locations" open-locations @box="emit('box', $event)"
      @location="emit('location', $event)" @expired="emit('expired')" />
  </section>
</template>
