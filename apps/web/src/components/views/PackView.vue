<script setup lang="ts">
import type { LocalInventory } from '../../localApi'
import type { InventoryClient } from '../../packingQuantity'
import LocalIcon from '../LocalIcon.vue'
import LocalPageNav from '../LocalPageNav.vue'
import LocalQuickPack from '../LocalQuickPack.vue'
import BoxPackingBadges from '../BoxPackingBadges.vue'
import { useBoxPackingStates } from '../../composables/useBoxPackingStates'

type Container = LocalInventory['Container']
const props = defineProps<{
  mode: 'toolbar' | 'list' | 'packing'
  inventory: InventoryClient
  locations: LocalInventory['Location'][]
  boxes?: LocalInventory['ContainerPage'] | null
  boxFilter?: string
  excludeBoxId?: string | null
  box?: Container
  sessionId?: string | null
  packingBusy?: boolean
  packingError?: string
  accountId?: string
  locationName: (id: string | null | undefined) => string
  physicalDescription: (box: Container) => string
  qrDescription: (box: Container) => string
  contentsDescription: (box: Container) => string
}>()
const emit = defineEmits<{
  startForm: [Container | null]
  openBox: [string]
  page: [number]
  catalogueChanged: []
  cancel: []
  review: []
  summaryAction: [action: 'print' | 'place' | 'another' | 'done' | 'home', box: Container]
  details: [itemId: string, placementId?: string]
  expired: []
}>()
const states = useBoxPackingStates(() => props.inventory, () => props.mode === 'list' ? (props.boxes?.data ?? []).filter(row => row.id !== props.excludeBoxId).map(row => row.id) : [], () => emit('expired'))
</script>

<template>
  <div v-if="mode === 'toolbar'" class="local-workspace-bar">
    <span class="local-workspace"><LocalIcon name="box" /> Storage</span>
    <button class="local-primary" type="button" @click="emit('startForm', null)">+ Add a box</button>
  </div>
  <section v-else-if="mode === 'list' && boxes" aria-label="Inventory boxes">
    <div class="section-heading"><h2>{{ excludeBoxId ? 'Choose another box' : boxFilter ? 'Matching boxes' : 'All boxes' }}</h2><span class="subtle">{{ boxes.meta.totalCount }} boxes</span></div>
    <p v-if="!boxes.data.some(box => box.id !== excludeBoxId)" class="empty-note">{{ excludeBoxId ? 'No other boxes on this page. Add a box or search.' : 'No boxes on this page.' }}</p>
    <div v-else class="box-grid">
      <button v-for="box in boxes.data.filter(row => row.id !== excludeBoxId)" :key="box.id" class="box-card" type="button" @click="emit('openBox', box.id)">
        <span class="box-card-icon"><LocalIcon name="box" /></span><span class="box-card-num">BOX {{ box.number }}</span>
        <strong>{{ box.label || 'Untitled box' }}</strong>
        <BoxPackingBadges :state="states[box.id]" />
        <span class="box-location">{{ locationName(box.locationId) }}</span>
        <span class="box-location">{{ physicalDescription(box) }}</span>
        <span class="box-card-open">{{ qrDescription(box) }} · {{ contentsDescription(box) }}</span>
      </button>
    </div>
    <LocalPageNav :meta="boxes.meta" label="All boxes" @page="emit('page', $event)" />
  </section>
  <LocalQuickPack v-else-if="mode === 'packing' && box" :box="box" :session-id="sessionId ?? null" :inventory="inventory" :locations="locations"
    :finishing="!!packingBusy" :packing-error="packingError ?? ''" :account-id="accountId" @catalogue-changed="emit('catalogueChanged')" @cancel="emit('cancel')" @review="emit('review')" @summary-action="(action, target) => emit('summaryAction', action, target)" @details="(itemId, stockId) => emit('details', itemId, stockId)"
    @expired="emit('expired')" />
</template>
