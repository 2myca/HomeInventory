<script setup lang="ts">
import { stockQuantityText } from '../packingQuantity'
import { computed } from 'vue'
import type { CatalogueItem, Container, Location, Placement } from '../api'

const props = defineProps<{
  container: Container
  placements: Placement[]
  catalogue: CatalogueItem[]
  locations: Location[]
  loading: boolean
}>()

const emit = defineEmits<{ close: [] }>()
const locationName = computed(() =>
  props.locations.find((location) => location.id === props.container.locationId)?.name ??
  'Location not assigned',
)
const quantity = computed(() => props.placements.reduce((total, item) => total + item.quantity, 0))
function itemName(id: string): string {
  return props.catalogue.find((item) => item.id === id)?.name ?? 'Uncatalogued item'
}
</script>

<template>
  <section class="detail" aria-label="Selected box details">
    <button type="button" class="text-button back" @click="emit('close')">← Back to boxes</button>
    <div class="detail-heading">
      <div class="box-number-large" aria-label="Box number">{{ container.number }}</div>
      <div>
        <div class="eyebrow">BOX {{ String(container.number).padStart(3, '0') }}</div>
        <h2>{{ container.label || 'Untitled box' }}</h2>
        <p>{{ container.description || 'No description added yet.' }}</p>
      </div>
    </div>
    <div class="detail-meta">
      <div><span class="meta-label">Stored in</span><strong>{{ locationName }}</strong></div>
      <div><span class="meta-label">Contents</span><strong>{{ quantity }} item{{ quantity === 1 ? '' : 's' }}</strong></div>
      <div><span class="meta-label">Status</span><strong>{{ container.moveStatus || 'Stored' }}</strong></div>
    </div>

    <div class="section-heading">
      <h3>What’s inside</h3>
      <span class="subtle">{{ placements.length }} item type{{ placements.length === 1 ? '' : 's' }}</span>
    </div>
    <p v-if="loading" role="status">Loading contents…</p>
    <p v-else-if="placements.length === 0" class="empty-note">This box has no recorded contents.</p>
    <ul v-else class="content-list">
      <li v-for="placement in placements" :key="placement.id">
        <span class="item-mark" aria-hidden="true">◈</span>
        <div class="item-info">
          <strong>{{ itemName(placement.itemId) }}</strong>
          <span v-if="placement.notes">{{ placement.notes }}</span>
        </div>
        <span class="quantity">{{ stockQuantityText(placement.quantity) }}</span>
      </li>
    </ul>
    <div class="future-flow">
      <span class="future-dot" aria-hidden="true"></span>
      <span>Quick Pack, QR scanning and printing will be added once write operations are available.</span>
    </div>
  </section>
</template>
