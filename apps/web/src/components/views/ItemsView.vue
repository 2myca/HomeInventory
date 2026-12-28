<script setup lang="ts">
import type { LocalInventory } from '../../localApi'
import type { InventoryClient, PackingItem } from '../../packingQuantity'
import type { ItemSection, ItemStockFilters, ReferenceAction, StockAction, StockViewRoute } from '../../localRoutes'
import LocalReferenceManager from '../LocalReferenceManager.vue'
import LocalStockView from '../LocalStockView.vue'

defineProps<{
  inventory: InventoryClient
  groupId: string
  locations: LocalInventory['Location'][]
  locationWarning?: boolean
  managerInstance?: number
  initialItem?: PackingItem | null
  initialItemDetails?: boolean
  initialItemId?: string
  initialStockId?: string
  returnLabel?: string
  initialStockAction?: StockAction
  initialItemSection?: ItemSection
  stockFilters?: ItemStockFilters
  initialAction?: ReferenceAction
  initialCreate?: boolean
  stockViewRoute?: StockViewRoute | null
}>()
const emit = defineEmits<{
  itemSection: [string, ItemSection]
  stockFilters: [string, ItemStockFilters]
  stockSelection: [string, string]
  stockAction: [string, string, StockAction]
  routeCreate: ['locations' | 'catalogue']
  routeAction: ['locations' | 'catalogue', string, ReferenceAction]
  actionClosed: []
  routeSelection: [string]
  itemViewed: [PackingItem]
  box: [string]
  editing: [boolean]
  stockList: [string?]
  close: []
  changed: []
  expired: []
  stockChange: [StockViewRoute]
  stockOpen: [string, string]
  production: ['recipes' | 'events']
  producer: [string]
  back: []
}>()
</script>

<template>
  <LocalStockView v-if="stockViewRoute" :route="stockViewRoute" :inventory="inventory" :locations="locations"
    @change="emit('stockChange', $event)" @open="(itemId, placementId) => emit('stockOpen', itemId, placementId)"
    @production="emit('production', $event)" @producer="emit('producer', $event)" @back="emit('back')" @expired="emit('expired')" />
  <LocalReferenceManager v-else :key="managerInstance" kind="catalogue" :inventory="inventory"
    :locations="locations" :location-warning="locationWarning ?? false"
    :initial-item="initialItem" :initial-item-details="initialItemDetails" :initial-item-id="initialItemId" :initial-stock-id="initialStockId"
    :return-label="returnLabel" :initial-stock-action="initialStockAction" :initial-item-section="initialItemSection" :stock-filters="stockFilters"
    @stock-filters="(itemId, filters) => emit('stockFilters', itemId, filters)"
    @item-section="(itemId, section) => emit('itemSection', itemId, section)"
    @stock-selection="(itemId, placementId) => emit('stockSelection', itemId, placementId)"
    @stock-action="(itemId, placementId, operation) => emit('stockAction', itemId, placementId, operation)"
    :initial-action="initialAction" :initial-create="initialCreate" :group-id="groupId" @route-create="emit('routeCreate', $event)"
    @route-action="(kind, id, operation) => emit('routeAction', kind, id, operation)" @action-closed="emit('actionClosed')"
    @route-selection="emit('routeSelection', $event)" @item-viewed="emit('itemViewed', $event)" @box="emit('box', $event)"
    @editing="emit('editing', $event)" @stock-list="emit('stockList', $event)" @close="emit('close')" @changed="emit('changed')" @expired="emit('expired')" />
</template>
