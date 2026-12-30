<script setup lang="ts">
import { computed } from 'vue'
import { enabledModules, useModuleStates } from '../workspaces'
import type { LocalInventory } from '../localApi'
const props = defineProps<{ resolution: LocalInventory['LabelResolution']; disabled?: boolean }>()
const modules = useModuleStates()
const actions = computed(() => enabledModules(modules.value).flatMap(module =>
  (module.scanActions?.(props.resolution) ?? []).map(action => ({ ...action, key: module.id + ':' + action.id }))))
</script>
<template>
  <button v-for="action in actions" :key="action.key" type="button" class="small-action"
    :disabled="disabled || action.disabled" @click="action.run()">{{ action.label }}</button>
</template>
