<script setup lang="ts">
import type { ModuleRole, ModuleState } from '../workspaces'
import LocalModal from './LocalModal.vue'

defineProps<{ state: ModuleState; role: ModuleRole }>()
const emit = defineEmits<{ close: [] }>()
</script>

<template>
  <LocalModal :title="'Enable ' + state.module.name" @close="emit('close')">
    <p>{{ state.available ? state.module.name + ' is off for this household.' : state.module.name + ' is not available on this installation.' }}</p>
    <p v-if="state.module.homeCard">{{ state.module.homeCard.description }}</p>
    <slot v-if="!state.available" name="offer" />
    <template v-else-if="role === 'owner'">
      <button type="button" class="local-primary" disabled>Enable</button>
      <p class="subtle">Coming soon</p>
    </template>
    <p v-else>Ask the household owner</p>
  </LocalModal>
</template>
