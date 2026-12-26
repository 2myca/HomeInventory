<script setup lang="ts">
import type { LocalInventory } from '../../localApi'
import type { InventoryClient } from '../../packingQuantity'
import type { ReferenceAction } from '../../localRoutes'
import LocalReferenceManager from '../LocalReferenceManager.vue'
import LocalScanPlacement from '../LocalScanPlacement.vue'

type Location = LocalInventory['Location']
type PlacementOrder = 'box' | 'location'
defineProps<{
  inventory: InventoryClient
  groupId: string
  locations: Location[]
  locationWarning: boolean
  managerInstance: number
  scanPlacement: PlacementOrder | null
  initialLocation: Location | null
  initialBox?: LocalInventory['Container'] | null
  initialAction?: ReferenceAction
  initialCreate: boolean
}>()
const emit = defineEmits<{
  startPlacement: [PlacementOrder]
  done: []
  routeCreate: ['locations' | 'catalogue']
  routeAction: ['locations' | 'catalogue', string, ReferenceAction]
  actionClosed: []
  routeSelection: [string]
  locationViewed: [Location]
  box: [string]
  editing: [boolean]
  close: []
  changed: []
  expired: []
}>()
</script>

<template>
  <h1 v-if="scanPlacement" class="comb-visually-hidden">Locations</h1>
  <LocalScanPlacement v-if="scanPlacement" :order="scanPlacement" :initial-box="initialBox" :inventory="inventory" :locations="locations"
    :lookup-warning="locationWarning" @done="emit('done')" @expired="emit('expired')" />
  <LocalReferenceManager v-else :key="managerInstance" kind="locations" :inventory="inventory"
    :locations="locations" :location-warning="locationWarning" :initial-location="initialLocation" :initial-action="initialAction"
    :initial-create="initialCreate" :group-id="groupId" @route-create="emit('routeCreate', $event)"
    @route-action="(kind, id, operation) => emit('routeAction', kind, id, operation)" @action-closed="emit('actionClosed')"
    @route-selection="emit('routeSelection', $event)" @location-viewed="emit('locationViewed', $event)"
    @box="emit('box', $event)" @editing="emit('editing', $event)" @close="emit('close')" @changed="emit('changed')" @expired="emit('expired')">
    <template #location-actions>
      <div class="local-form-actions">
        <button type="button" class="local-scan-action" @click="emit('startPlacement', 'box')">Place box — box first</button>
        <button type="button" class="local-scan-action" @click="emit('startPlacement', 'location')">Place boxes — location first</button>
      </div>
    </template>
  </LocalReferenceManager>
</template>
