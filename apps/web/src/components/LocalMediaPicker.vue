<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, shallowRef, useId } from 'vue'
import LocalPageNav from './LocalPageNav.vue'
import { mediaPreview } from '../mediaPreview'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

type Entry = LocalInventory['MediaEntry']
const props = defineProps<{ inventory: Pick<ReturnType<ReturnType<typeof createLocalApi>['forSession']>, 'mediaLibrary'>; disabled?: boolean; contextName?: string; selectedId?: string; sharedOnly?: boolean }>()
const emit = defineEmits<{ selected: [Entry]; clear: []; expired: [] }>()
const inputId = useId()
const query = ref('')
const submitted = ref('')
const page = shallowRef<LocalInventory['MediaPage'] | null>(null)
const loading = ref(false)
const error = ref('')
let active = true
let generation = 0
let timer: ReturnType<typeof setTimeout> | undefined
let lastPage = 1

function cancelTimer() {
  if (timer !== undefined) clearTimeout(timer)
  timer = undefined
}
function changed(value: string) {
  if (props.disabled || !active) return
  query.value = value
  ++generation
  cancelTimer()
  page.value = null
  loading.value = true
  error.value = ''
  emit('clear')
  timer = setTimeout(() => { void load(1) }, 250)
}
async function load(number = 1) {
  if (!active || props.disabled) return
  cancelTimer()
  const request = ++generation
  lastPage = number
  submitted.value = query.value.trim()
  // The existing API ranks rather than filters. Keep the default room/
  // product-name ranking when the search is cleared and keep paging honest.
  const context = submitted.value || props.contextName?.trim().slice(0, 200) || undefined
  page.value = null
  loading.value = true
  error.value = ''
  try {
    const result = await props.inventory.mediaLibrary({ page: number, pageSize: 24, q: context })
    if (active && request === generation) page.value = result
  } catch (cause) {
    if (!active || request !== generation) return
    if (cause instanceof LocalApiError && cause.status === 401) { active = false; emit('clear'); emit('expired') }
    else error.value = 'Photo library could not be loaded.'
  } finally { if (active && request === generation) loading.value = false }
}
function reset() {
  if (props.disabled || !active) return
  changed('')
  void load(1)
}
const categoryName = (category: Entry['category']) =>
  category === 'location' ? 'Location' : category === 'box' ? 'Box' : 'Item'
function choose(entry: Entry) {
  if (!active || props.disabled || loading.value || !page.value?.data.some(row => row.id === entry.id) ||
      !mediaPreview(entry) || (props.sharedOnly && entry.visibility === 'private')) return
  emit('selected', entry)
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false; ++generation; cancelTimer() })
</script>
<template>
  <section class="shared-media-picker" aria-label="Photo library">
    <p class="subtle">System, household and your private photographs appear together. Origin category does not restrict reuse.</p>
    <form class="shared-media-search" @submit.prevent="load(1)">
      <label :for="inputId">Search photo library</label>
      <div class="local-record-input">
        <input :id="inputId" type="search" :value="query" maxlength="200" autocomplete="off" placeholder="Search photo titles" :disabled="disabled"
          @input="changed(($event.target as HTMLInputElement).value)" />
        <button type="submit" class="small-action" :disabled="disabled">Search</button>
        <button v-if="query" type="button" class="small-action" :disabled="disabled" @click="reset">Clear</button>
      </div>
    </form>
    <p v-if="submitted" class="subtle">Best title matches for “{{ submitted }}” first. Other available photos remain in the library.</p>
    <p v-else-if="contextName" class="subtle">Matching names for {{ contextName }} first.</p>
    <p v-if="loading" role="status">Loading photo library…</p>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" :disabled="disabled" @click="load(lastPage)">Retry</button></p>
    <p v-if="page && !page.data.length" class="subtle">{{ page.meta.totalCount ? 'No photographs on this page.' : 'No available photographs in the library.' }}</p>
    <div v-if="page" class="shared-media-grid">
      <button v-for="entry in page.data" :key="entry.id" type="button" :aria-pressed="selectedId === entry.id" :disabled="disabled || loading || !mediaPreview(entry) || (sharedOnly && entry.visibility === 'private')" @click="choose(entry)">
        <img v-if="mediaPreview(entry)" :src="mediaPreview(entry)" alt="" loading="lazy" /><span v-else>Artwork unavailable</span>
        <strong>{{ entry.title }}</strong>
        <small>{{ categoryName(entry.category) }} · {{ entry.visibility === 'system' ? 'System' : entry.visibility === 'private' ? 'Private — only you' : 'Household' }}</small>
        <small v-if="sharedOnly && entry.visibility === 'private'">Not available as a shared image</small>
      </button>
    </div>
    <LocalPageNav v-if="page" :meta="page.meta" label="Library photographs" :busy="disabled || loading" @page="load" />
  </section>
</template>
