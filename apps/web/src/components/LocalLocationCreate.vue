<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type createLocalApi, type LocalInventory } from '../localApi'
import { labelCode } from '../labelCode'
import LocalModal from './LocalModal.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalLocationPicker from './LocalLocationPicker.vue'
import LocalCodePicker from './LocalCodePicker.vue'

type Location = LocalInventory['Location']
type Create = LocalInventory['CreateLocation']
const props = defineProps<{
  inventory: Pick<ReturnType<ReturnType<typeof createLocalApi>['forSession']>, 'groupId' | 'resolveLabel' | 'createLocation' | 'locations'>
  locations: Location[]
  lookupWarning: boolean
  initialName: string
}>()
const emit = defineEmits<{ created: [Location]; cancel: []; review: [string]; expired: [] }>()
const name = ref(props.initialName)
const hierarchy = ref<'' | 'root' | 'parent'>('')
const parentId = ref('')
const parentPicker = ref<InstanceType<typeof LocalLocationPicker> | null>(null)
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const pending = shallowRef<{ body: Create; key: string; started: number } | null>(null)
const locked = computed(() => busy.value || !!pending.value || blocked.value)
const scanning = ref(false)
const scanBusy = ref(false)
const scanError = ref('')
let active = true

function hierarchyChanged(value: '' | 'root' | 'parent') {
  if (locked.value || scanning.value || value === hierarchy.value) return
  hierarchy.value = value
  parentId.value = ''
}
function cancel() {
  if (!locked.value && !scanning.value) emit('cancel')
}
function openScanner() {
  if (locked.value || scanning.value) return
  scanError.value = ''
  scanning.value = true
}
async function scanned(code: string) {
  if (!scanning.value || scanBusy.value) return
  scanBusy.value = true
  scanError.value = ''
  try {
    const result = await props.inventory.resolveLabel(code)
    if (!active) return
    if (result.data.kind !== 'location' || labelCode('location', result.data.location) !== code ||
        !parentPicker.value?.select(result.data.location)) {
      scanError.value = 'Choose a parent location in this inventory.'
      return
    }
    scanning.value = false
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else scanError.value = 'Unable to resolve this location label. Try again.'
  } finally { if (active) scanBusy.value = false }
}
async function save() {
  if (busy.value || blocked.value || scanning.value) return
  error.value = ''
  const priorUncertain = !!pending.value
  if (pending.value) {
    const elapsed = Date.now() - pending.value.started
    if (elapsed < 0 || elapsed >= 23 * 60 * 60 * 1000) {
      blocked.value = true
      error.value = 'The safe retry window ended. Review existing locations before creating another.'
      return
    }
  } else {
    const trimmed = name.value.trim()
    if (!trimmed) { error.value = 'Enter a name.'; return }
    if (!hierarchy.value || (hierarchy.value === 'parent' && !parentPicker.value?.validSelection())) {
      error.value = 'Choose a top-level location or select its parent.'
      return
    }
    pending.value = {
      body: { name: trimmed, parentId: hierarchy.value === 'parent' ? parentId.value : null },
      key: newActionKey(), started: Date.now(),
    }
  }
  busy.value = true
  try {
    const operation = pending.value
    if (!operation) throw new Error('Missing create request')
    const result = await props.inventory.createLocation(operation.body, operation.key)
    if (!active) return
    if (result.data.groupId !== props.inventory.groupId || result.data.name !== operation.body.name ||
        result.data.parentId !== operation.body.parentId) {
      blocked.value = true
      error.value = 'Creation response did not match this inventory. Review existing locations.'
      return
    }
    emit('created', result.data)
  } catch (cause) {
    if (!active) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === 401) { active = false; emit('expired'); return }
    if (priorUncertain || status === undefined || status >= 500 || status === 409) {
      blocked.value = status === 409
      error.value = 'Creation could not be confirmed. Retry the same request or review existing locations.'
    } else {
      pending.value = null
      error.value = cause instanceof LocalApiError ? cause.message : 'Unable to create location.'
    }
  } finally { if (active) busy.value = false }
}
onBeforeUnmount(() => { active = false })
</script>
<template>
  <LocalModal title="Add location" :close-blocked="locked || scanning" @close="cancel">
    <section class="detail local-container-form" aria-label="Create location">
      <p class="subtle">Create a room, shelf or other physical location. Creating a location does not move or add inventory.</p>
      <form class="local-location-create-form" @submit.prevent="save">
        <fieldset :disabled="locked || scanning">
          <label for="reference-name">Name</label>
          <input id="reference-name" v-model="name" maxlength="200" required />
          <LocalChoiceButtons label="Location hierarchy" :model-value="hierarchy"
            :options="[{ value: 'root', label: 'Top-level location' }, { value: 'parent', label: 'Within another location' }]"
            :disabled="locked || scanning" @update:model-value="hierarchyChanged" />
          <LocalLocationPicker v-if="hierarchy === 'parent'" id="reference-parent" ref="parentPicker" v-model="parentId" label="Parent location"
            :inventory="inventory" :locations="locations" :lookup-warning="lookupWarning" :disabled="locked || scanning"
            @scan="openScanner" @expired="emit('expired')" />
        </fieldset>
        <p v-if="error" role="alert" class="alert">{{ error }}</p>
        <div class="local-form-actions">
          <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy || scanning">{{ busy ? 'Saving…' : pending ? 'Retry same request' : 'Save' }}</button>
          <button v-if="!pending && !blocked" type="button" class="small-action" :disabled="busy || scanning" @click="cancel">Cancel</button>
          <button v-else type="button" class="small-action" :disabled="busy || scanning" @click="emit('review', name.trim())">Review existing locations</button>
        </div>
        <p v-if="pending || blocked" class="subtle">Review discards the in-memory retry key. Search for the location before creating another.</p>
      </form>
      <LocalCodePicker v-if="scanning" location-only :busy="scanBusy" :error="scanError" @code="scanned" @close="scanning = false" />
    </section>
  </LocalModal>
</template>
