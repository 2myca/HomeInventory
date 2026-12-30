<script setup lang="ts">
import { computed } from 'vue'
import { enabledModules, useModuleStates } from '../workspaces'
import type { SettingsTab } from '../localRoutes'
import type { InventoryClient } from '../packingQuantity'
const props = defineProps<{ tab: SettingsTab; inventory: InventoryClient; groupId: string }>()
const modules = useModuleStates()
const groups = computed(() => enabledModules(modules.value).flatMap(module =>
  (module.settingsGroups ?? []).filter(group => group.tab === props.tab)
    .map(group => ({ ...group, key: module.id + ':' + group.id }))))
</script>
<template>
  <component v-for="group in groups" :key="group.key" :is="group.component" :inventory="inventory" :group-id="groupId" />
</template>
