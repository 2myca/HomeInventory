<script setup lang="ts">
import { computed } from 'vue'
import { enabledModules, useModuleStates, type ItemModuleContext } from '../workspaces'
import type { PackingItem } from '../packingQuantity'
const props = defineProps<{ place: 'actions' | 'sections'; item: PackingItem; context: ItemModuleContext }>()
const modules = useModuleStates()
const actions = computed(() => enabledModules(modules.value).flatMap(module =>
  (module.itemActions?.(props.item, props.context) ?? []).map(action => ({ ...action, key: module.id + ':' + action.id }))))
const sections = computed(() => enabledModules(modules.value).flatMap(module =>
  (module.itemSections ?? []).map(section => ({ ...section, key: module.id + ':' + section.id }))))
</script>
<template>
  <template v-if="place === 'actions'">
    <button v-for="action in actions" :key="action.key" type="button" class="small-action"
      :disabled="context.disabled || action.disabled" @click="action.run()">{{ action.label }}</button>
  </template>
  <template v-else>
    <component v-for="section in sections" :key="section.key" :is="section.component" :item="item" :context="context" />
  </template>
</template>
