<script setup lang="ts">
defineProps<{ name: 'box' | 'search' | 'location' | 'items' | 'qr' | 'settings' | 'move' | 'tag' | 'receipt' | 'edit' | 'chevron-left' | 'chevron-right' }>()
</script>
<template>
  <svg class="local-icon" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <template v-if="name === 'box'"><path d="M12 2.8 21 8v8l-9 5.2L3 16V8l9-5.2Z"/><path d="m3 8 9 5.2L21 8M12 13.2v8M7.5 5.4l9 5.2"/></template>
    <template v-else-if="name === 'search'"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.4 15.4 5 5"/></template>
    <template v-else-if="name === 'location'"><path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2.5"/></template>
    <template v-else-if="name === 'qr'"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h4v4h-7v-4m7-3v1"/></template>
    <template v-else-if="name === 'settings'"><circle cx="12" cy="12" r="3"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2"/><circle cx="12" cy="12" r="8"/></template>
    <template v-else-if="name === 'move'"><path d="M3 8h17m-4-4 4 4-4 4M21 16H4m4-4-4 4 4 4"/></template>
    <template v-else-if="name === 'tag'"><path d="M3 3h8l10 10-8 8L3 11Z"/><circle cx="7.5" cy="7.5" r="1"/></template>
    <template v-else-if="name === 'receipt'"><path d="M5 3l3 2 4-2 4 2 3-2v18l-3-2-4 2-4-2-3 2Z M9 9h6m-6 4h6m-6 4h3"/></template>
    <template v-else-if="name === 'edit'"><path d="M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7M15 5l4 4M10 14l1-5 7-7 4 4-7 7-5 1Z"/></template>
    <template v-else-if="name === 'chevron-left'"><path d="m15 5-7 7 7 7"/></template>
    <template v-else-if="name === 'chevron-right'"><path d="m9 5 7 7-7 7"/></template>
    <template v-else><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 7h8M8 11h8M8 15h5"/></template>
  </svg>
</template>
