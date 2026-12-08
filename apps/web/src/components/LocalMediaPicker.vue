<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import LocalPageNav from './LocalPageNav.vue'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

const props = defineProps<{ inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']>; disabled?: boolean }>()
const emit = defineEmits<{ selected: [LocalInventory['MediaEntry']]; expired: [] }>()
const page = shallowRef<LocalInventory['MediaPage'] | null>(null)
const loading = ref(false)
const error = ref('')
let active = true
let generation = 0
async function load(number = 1) {
  const request = ++generation
  loading.value = true
  error.value = ''
  try {
    const result = await props.inventory.mediaLibrary({ page: number, pageSize: 12 })
    if (active && request === generation) page.value = result
  } catch (cause) {
    if (!active || request !== generation) return
    page.value = null
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = 'Photo library could not be loaded.'
  } finally { if (active && request === generation) loading.value = false }
}
const categoryName = (category: LocalInventory['MediaEntry']['category']) =>
  category === 'location' ? 'Location' : category === 'box' ? 'Box' : 'Item'
onMounted(() => void load())
onBeforeUnmount(() => { active = false; ++generation })
</script>
<template>
  <section class="shared-media-picker" aria-label="Household photo library">
    <p class="subtle">Choose any household photograph, regardless of where it was originally uploaded.</p>
    <p v-if="loading" role="status">Loading photo library…</p>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load()">Retry</button></p>
    <p v-if="page && !page.data.length" class="subtle">No photographs in the library.</p>
    <div v-if="page" class="shared-media-grid">
      <button v-for="entry in page.data" :key="entry.id" type="button" :disabled="disabled || loading" @click="emit('selected', entry)">
        <img :src="'data:image/jpeg;base64,' + entry.thumbnail" alt="" loading="lazy" />
        <strong>{{ entry.title }}</strong>
        <small>{{ categoryName(entry.category) }}</small>
      </button>
    </div>
    <LocalPageNav v-if="page" :meta="page.meta" label="Library photographs" :busy="disabled || loading" @page="load" />
  </section>
</template>
