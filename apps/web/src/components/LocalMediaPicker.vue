<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import LocalPageNav from './LocalPageNav.vue'
import { mediaPreview } from '../mediaPreview'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

const props = defineProps<{ inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']>; disabled?: boolean; contextName?: string; selectedId?: string; sharedOnly?: boolean }>()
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
    const result = await props.inventory.mediaLibrary({ page: number, pageSize: 24, q: props.contextName?.trim().slice(0, 200) || undefined })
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
  <section class="shared-media-picker" aria-label="Photo library">
    <p class="subtle">System, household and your private photographs appear together. Origin category does not restrict reuse.</p>
    <p v-if="loading" role="status">Loading photo library…</p>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load()">Retry</button></p>
    <p v-if="page && !page.data.length" class="subtle">No available photographs in the library.</p>
    <div v-if="page" class="shared-media-grid">
      <button v-for="entry in page.data" :key="entry.id" type="button" :aria-pressed="selectedId === entry.id" :disabled="disabled || loading || !mediaPreview(entry) || (sharedOnly && entry.visibility === 'private')" @click="emit('selected', entry)">
        <img v-if="mediaPreview(entry)" :src="mediaPreview(entry)" alt="" loading="lazy" /><span v-else>Artwork unavailable</span>
        <strong>{{ entry.title }}</strong>
        <small>{{ categoryName(entry.category) }} · {{ entry.visibility === 'system' ? 'System' : entry.visibility === 'private' ? 'Private — only you' : 'Household' }}</small>
        <small v-if="sharedOnly && entry.visibility === 'private'">Not available as a shared image</small>
      </button>
    </div>
    <LocalPageNav v-if="page" :meta="page.meta" label="Library photographs" :busy="disabled || loading" @page="load" />
  </section>
</template>
