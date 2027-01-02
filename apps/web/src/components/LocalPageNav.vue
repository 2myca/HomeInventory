<script setup lang="ts">
import type { LocalInventory } from '../localApi'
defineProps<{ meta: LocalInventory['PageMeta']; busy?: boolean; label: string; showTotal?: boolean }>()
const emit = defineEmits<{ page: [number] }>()
</script>

<template>
  <nav v-if="meta.totalCount > meta.pageSize || meta.page > 1" class="local-pages" :aria-label="label + ' pages'">
    <button type="button" class="small-action" :disabled="busy || meta.page <= 1" @click="emit('page', meta.page - 1)">Previous</button>
    <span class="subtle">Page {{ meta.page }} of {{ Math.max(1, Math.ceil(meta.totalCount / meta.pageSize)) }}<template v-if="showTotal !== false"> · {{ meta.totalCount }} records</template></span>
    <button type="button" class="small-action" :disabled="busy || meta.page * meta.pageSize >= meta.totalCount" @click="emit('page', meta.page + 1)">Next</button>
  </nav>
</template>
