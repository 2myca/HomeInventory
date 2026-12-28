<script setup lang="ts">
import { computed } from 'vue'
import findBee from '../../assets/brand/characters/comb-bee-find.webp'
import type { LocalInventory } from '../../localApi'
import type { InventoryClient, PackingItem } from '../../packingQuantity'
import RecentRecords from '../RecentRecords.vue'
import HomePlaces from './HomePlaces.vue'

type Location = LocalInventory['Location']
const props = defineProps<{
  boxes: LocalInventory['Container'][]; locations: Location[]; items: PackingItem[]; allLocations: Location[]
  observedOrder?: readonly string[]; inventory?: InventoryClient; disabled?: boolean
  loading: boolean; unavailable: boolean; packingBusy?: boolean; packingError?: string
}>()
const emit = defineEmits<{ box: [string]; location: [Location]; item: [PackingItem]; locations: []; scan: []; retry: []; expired: [] }>()
function scan(event: MouseEvent) {
  if (event.currentTarget instanceof HTMLElement) event.currentTarget.focus()
  emit('scan')
}
const places = computed(() => props.allLocations.filter(location => location.parentId === null))
</script>

<template>
  <section class="comb-find-landing" aria-label="Find landing">
    <div class="comb-find-intro">
      <img :src="findBee" alt="" width="96" height="96" />
      <div class="comb-find-copy">
        <h2>Find anything</h2>
        <p>Type a name, scan a label, or paste a barcode.</p>
        <button type="button" class="local-scan-action" :disabled="disabled" @click="scan">Scan a code</button>
      </div>
    </div>
    <RecentRecords v-bind="props" heading="Recently viewed" :limit="5"
      @box="emit('box', $event)" @location="emit('location', $event)" @item="emit('item', $event)" @retry="emit('retry')" @expired="emit('expired')">
      <template #after="{ imageFor }">
        <HomePlaces v-if="places.length" heading="Browse by place" :places="places" :all-locations="allLocations" :image-for="imageFor" :disabled="disabled"
          @location="emit('location', $event)" @locations="emit('locations')" />
      </template>
    </RecentRecords>
  </section>
</template>

<style scoped>
.comb-find-landing { display: grid; gap: 18px; margin-top: 16px; min-width: 0; }
.comb-find-intro { display: flex; align-items: center; gap: 20px; padding: 24px; border: 1px solid var(--color-border); border-radius: 24px; background: var(--color-surface); color: var(--color-ink); box-shadow: var(--shadow-card); }
.comb-find-intro img { flex: none; width: 96px; height: 96px; object-fit: contain; }
.comb-find-copy { min-width: 0; }
.comb-find-copy h2 { margin: 0; font: 600 clamp(1.5rem, 3vw, 2rem)/1.2 var(--font-display); color: var(--color-ink); }
.comb-find-copy p { margin: 6px 0 12px; overflow-wrap: anywhere; }
.comb-find-copy button { min-width: 44px; min-height: 44px; }
.comb-find-copy button:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 3px; }
@media (max-width: 700px) {
  .comb-find-landing { margin-top: 6px; gap: 14px; }
  .comb-find-intro { padding: 16px; gap: 12px; }
  .comb-find-intro img { width: 84px; height: 84px; }
}
</style>
