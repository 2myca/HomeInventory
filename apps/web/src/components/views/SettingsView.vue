<script setup lang="ts">
import type { LocalInventory } from '../../localApi'
import type { InventoryClient } from '../../packingQuantity'
import { localRouteHash, type WarrantyPolicyRoute } from '../../localRoutes'
import { useRouteStore } from '../../stores/route'
import LocalWorkspaceSettings from '../LocalWorkspaceSettings.vue'
import LocalWarrantyPolicies from '../LocalWarrantyPolicies.vue'

const props = defineProps<{
  inventory: InventoryClient
  groupId: string
  warrantyRoute: WarrantyPolicyRoute | null
  preferences: LocalInventory['WorkspacePreferences'] | null
  loading: boolean
  saving: boolean
  error: string
}>()
const emit = defineEmits<{
  save: [LocalInventory['WorkspacePreferences']]
  retry: []
  back: []
  editing: [boolean]
  expired: []
}>()
const routeStore = useRouteStore()

function openWarrantyPolicies(policyId?: string, operation?: 'new' | 'edit') {
  const route: WarrantyPolicyRoute = { kind: 'warranty-policy', groupId: props.groupId, ...(policyId ? { policyId } : {}), ...(operation ? { operation } : {}) }
  routeStore.setRoute(route)
}
</script>

<template>
  <LocalWarrantyPolicies v-if="warrantyRoute" :key="localRouteHash(warrantyRoute)" :route="warrantyRoute" :inventory="inventory" @navigate="openWarrantyPolicies" @back="emit('back')" @editing="emit('editing', $event)" @expired="emit('expired')" />
  <LocalWorkspaceSettings v-else :preferences="preferences" :loading="loading" :saving="saving" :error="error" @save="emit('save', $event)" @retry="emit('retry')" @warranty="openWarrantyPolicies()" />
</template>
