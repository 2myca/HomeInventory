<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { LocalApiError } from '../localApi'
import type { InventoryClient } from '../packingQuantity'
import SearchField from './ui/SearchField.vue'
const props = defineProps<{ id: string; modelValue: string; inventory: Pick<InventoryClient, 'catalogue' | 'groupId'>; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string]; expired: [] }>()
const categories = ref<string[]>([])
const loading = ref(false)
const error = ref(false)
let active = true
const options = computed(() => {
  const query = props.modelValue.trim()
  const matches = categories.value.filter(category => category.toLowerCase().includes(query.toLowerCase()))
    .map(category => ({ id: 'category:' + category, label: category }))
  if (query && !categories.value.includes(query)) matches.push({ id: 'create', label: "Create '" + query + "'" })
  return matches
})
async function load() {
  if (loading.value) return
  loading.value = true
  error.value = false
  try {
    const found = new Set<string>()
    for (let page = 1; ; ++page) {
      const response = await props.inventory.catalogue({ page, pageSize: 200 })
      if (!active) return
      for (const row of response.data) {
        if (row.groupId !== props.inventory.groupId) throw new Error('Unexpected category scope')
        if (row.category) found.add(row.category)
      }
      if (page * response.meta.pageSize >= response.meta.totalCount) break
      if (!response.data.length || response.meta.page !== page) throw new Error('Incomplete category list')
    }
    categories.value = [...found].sort((a, b) => a.localeCompare(b))
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) { active = false; emit('expired') }
    else error.value = true
  } finally { if (active) loading.value = false }
}
function choose(id: string) {
  if (id === 'create') emit('update:modelValue', props.modelValue.trim())
  else {
    const category = categories.value.find(value => 'category:' + value === id)
    if (category !== undefined) emit('update:modelValue', category)
  }
}
onMounted(load)
onBeforeUnmount(() => { active = false })
</script>
<template>
  <SearchField :id="id" label="Category (optional)" :query="modelValue" :options="options" :loading="loading"
    :disabled="disabled" :selected-id="'category:' + modelValue" placeholder="Search or create"
    @query="emit('update:modelValue', $event)" @choose="choose" @search="error && load()">
    <template #results>
      <p v-if="error" role="alert">Categories could not be loaded. <button type="button" class="small-action" :disabled="disabled" @click="load">Retry</button></p>
    </template>
  </SearchField>
</template>
