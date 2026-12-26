<script setup lang="ts">
import type { PackingState, SessionBox } from '../packingSession'
defineProps<{ state?: PackingState | SessionBox | null }>()
const labels = { empty: 'Empty', packing: 'Packing', open: 'Open', closed: 'Closed' }
</script>

<template>
  <span v-if="state" class="comb-box-badges">
    <span class="comb-box-state" :data-state="state.state">{{ labels[state.state] }}</span>
    <span v-for="person in state.packingBy" :key="person.accountId" class="comb-box-person">{{ person.displayName || 'Packing member' }}</span>
  </span>
</template>
