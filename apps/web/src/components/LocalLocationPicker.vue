<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { LocalApiError, type createLocalApi, type LocalInventory } from '../localApi'
import { locationPath } from '../locationPath'
import LocalRecordPicker from './LocalRecordPicker.vue'
import LocalPageNav from './LocalPageNav.vue'

type Location = LocalInventory['Location']
const props = defineProps<{
  id: string; label: string; modelValue: string
  inventory: Pick<ReturnType<ReturnType<typeof createLocalApi>['forSession']>, 'groupId' | 'locations'>
  locations: Location[]; lookupWarning?: boolean; excludeId?: string | null
  disabled?: boolean; optional?: boolean; allowCreate?: boolean
}>()
const emit = defineEmits<{ 'update:modelValue': [string]; scan: []; expired: []; create: [string]; selected: [Location] }>()
const picker = ref<InstanceType<typeof LocalRecordPicker> | null>(null)
const page = shallowRef<LocalInventory['LocationPage'] | null>(null)
const learned = shallowRef<Location[]>([])
const known = computed(() => {
  const rows = new Map(props.locations.filter(row => row.groupId === props.inventory.groupId).map(row => [row.id, row]))
  for (const row of learned.value) rows.set(row.id, row)
  return [...rows.values()]
})
const eligible = (row: Location) => row.groupId === props.inventory.groupId && row.id !== props.excludeId
function title(row: Location) { return locationPath(row.id, known.value) }
function selectedTitle() {
  const row = known.value.find(row => row.id === props.modelValue)
  return row ? title(row) : props.modelValue ? 'Selected location (details unavailable)' : ''
}
const query = ref(selectedTitle())
const loading = ref(false)
const error = ref('')
const submitted = ref('')
let generation = 0
let active = true
let timer: ReturnType<typeof setTimeout> | undefined
function clearTimer() {
  if (timer !== undefined) clearTimeout(timer)
  timer = undefined
}
function remember(rows: Location[]) {
  const all = new Map(learned.value.map(row => [row.id, row]))
  for (const row of rows) all.set(row.id, row)
  learned.value = [...all.values()]
}
const choices = computed(() => (page.value?.data ?? (submitted.value || loading.value || error.value ? [] : known.value))
  .filter(eligible).map(row => ({ id: row.id, label: title(row) })))
async function load(number = 1, term = query.value.trim()) {
  if (props.disabled) return
  clearTimer()
  const request = ++generation
  submitted.value = term
  loading.value = true
  error.value = ''
  page.value = null
  try {
    const result = await props.inventory.locations({ page: number, pageSize: 24, ...(term ? { q: term } : {}) })
    if (active && request === generation) {
      if (result.data.some(row => row.groupId !== props.inventory.groupId)) throw new Error('Unexpected household')
      remember(result.data)
      page.value = result
    }
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else if (request === generation) error.value = 'Unable to load locations. Try again.'
  } finally { if (active && request === generation) loading.value = false }
}
function changed(value: string) {
  if (props.disabled) return
  query.value = value
  emit('update:modelValue', '')
  ++generation
  clearTimer()
  page.value = null
  error.value = ''
  submitted.value = value.trim()
  loading.value = true
  timer = setTimeout(() => { void load() }, 250)
}
function select(row: Location) {
  if (!eligible(row)) return false
  clearTimer()
  ++generation
  loading.value = false
  error.value = ''
  remember([row])
  query.value = title(row)
  emit('update:modelValue', row.id)
  picker.value?.close()
  emit('selected', row)
  return true
}
function choose(id: string) {
  if (props.disabled || loading.value) return
  const row = known.value.find(row => row.id === id)
  if (row) select(row)
}
function clear() {
  clearTimer()
  ++generation
  loading.value = false
  page.value = null
  error.value = ''
  submitted.value = ''
  query.value = ''
  emit('update:modelValue', '')
  picker.value?.close()
}
function startScan() {
  clearTimer()
  ++generation
  loading.value = false
  emit('scan')
}
function openCreation() {
  if (!props.allowCreate || props.disabled || loading.value || error.value) return
  clearTimer()
  ++generation
  picker.value?.close()
  emit('create', props.modelValue ? '' : query.value.trim())
}
async function reviewCreation(name: string) {
  // The parent closes its child dialog first; wait for the enabled prop.
  await nextTick()
  if (!active || props.disabled) return
  changed(name)
  picker.value?.focus()
  await load(1, name)
}
function validSelection() {
  return props.modelValue
    ? props.modelValue !== props.excludeId && known.value.some(row => row.id === props.modelValue && eligible(row))
    : !!props.optional && !query.value.trim()
}
watch(() => props.modelValue, (value) => { if (value) query.value = selectedTitle() })
onBeforeUnmount(() => { active = false; ++generation; clearTimer() })
defineExpose({ select, validSelection, reviewCreation })
</script>
<template>
  <LocalRecordPicker :id="id" ref="picker" :label="label" :query="query" :selected-id="modelValue" :options="choices"
    :loading="loading" :disabled="disabled" scannable placeholder="Search or select a location"
    @query="changed" @choose="choose" @search="load()" @scan="startScan">
    <template #results>
      <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load(1, submitted)">Retry</button></p>
      <template v-if="!loading && !error">
        <p v-if="!choices.length" class="subtle">No eligible locations{{ page ? ' on this page' : ' in the available list' }}.</p>
        <LocalPageNav v-if="page" :meta="page.meta" label="Location matches" @page="load($event, submitted)" />
        <button v-if="!page || submitted" type="button" class="small-action" @click="load(1, '')">Browse all locations</button>
        <p v-if="lookupWarning && !page" class="subtle">Cached choices may be incomplete. Search or browse all locations.</p>
        <button v-if="allowCreate" type="button" class="small-action" @click="openCreation">+ New location{{ !modelValue && query.trim() ? ': ' + query.trim() : '' }}</button>
        <button v-if="optional" type="button" class="small-action" @click="clear">Not assigned</button>
      </template>
    </template>
  </LocalRecordPicker>
</template>
