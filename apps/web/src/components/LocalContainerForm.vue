<script setup lang="ts">
import LocalModal from './LocalModal.vue'
import LocalLocationPicker from './LocalLocationPicker.vue'
import LocalLocationCreate from './LocalLocationCreate.vue'
import LocalCodePicker from './LocalCodePicker.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import { labelCode } from '../labelCode'
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type createLocalApi, type LocalInventory } from '../localApi'


type Container = LocalInventory['Container']
type Details = LocalInventory['UpdateContainerDetails']
type Create = LocalInventory['CreateContainer']
type InventoryClient = Pick<ReturnType<ReturnType<typeof createLocalApi>['forSession']>, 'groupId' | 'resolveLabel' | 'locations' | 'createLocation' | 'createContainer' | 'updateContainer'>

const props = defineProps<{
  inventory: InventoryClient
  container: Container | null
  locations: LocalInventory['Location'][]
  locationWarning: boolean
  initialLabel?: string
}>()
const emit = defineEmits<{ saved: [Container]; cancel: []; review: [string | null]; expired: [] }>()
const initial = props.container
const label = ref(initial?.label ?? props.initialLabel ?? '')
const description = ref(initial?.description ?? '')
const locationId = ref('')
const locationPicker = ref<InstanceType<typeof LocalLocationPicker> | null>(null)
const creationName = ref<string | null>(null)
const scanning = ref(false)
const childOpen = computed(() => scanning.value || creationName.value !== null)
const scanBusy = ref(false)
const scanError = ref('')
const containerType = ref(initial?.containerType ?? '')
const size = ref<NonNullable<Details['size']> | ''>(initial?.size ?? '')
const bodyColor = ref(initial?.bodyColor ?? '')
const lidColor = ref(initial?.lidColor ?? '')
const storedFor = ref(initial?.storedFor ?? '')
const contentsStatus = ref<NonNullable<Details['contentsStatus']> | ''>(initial?.contentsStatus ?? '')
const expanded = ref(!!initial)
const busy = ref(false)
const error = ref('')
const blocked = ref(false)
const pending = shallowRef<{ body: Create; key: string; started: number } | null>(null)
let active = true
// A receipt lasts 24h on the server. Keep an intentionally shorter client
// retry window; never mint a new key for an unresolved create.
const retryWindow = 23 * 60 * 60 * 1000
const locked = computed(() => busy.value || !!pending.value || blocked.value)
const clean = (value: string) => value.trim() || null

function details(): Details {
  return {
    label: clean(label.value), description: clean(description.value),
    containerType: clean(containerType.value), size: size.value || null,
    bodyColor: clean(bodyColor.value), lidColor: clean(lidColor.value),
    storedFor: clean(storedFor.value),
    contentsStatus: contentsStatus.value || null,
  }
}

function changes(): Details {
  const values = details()
  if (!initial) return values
  // Do not send fields that the user did not change. In particular, preserve
  // legacy nulls, and never send a location or number in a metadata PATCH.
  const result: Details = {}
  for (const key of Object.keys(values) as (keyof Details)[]) {
    const original = initial[key]
    if (values[key] !== (typeof original === 'string' ? clean(original) : original ?? null)) {
      Object.assign(result, { [key]: values[key] })
    }
  }
  return result
}

function openScanner() {
  if (locked.value || childOpen.value) return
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
        !locationPicker.value?.select(result.data.location)) {
      scanError.value = 'Choose a location in this inventory.'
      return
    }
    scanning.value = false
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else scanError.value = 'Unable to resolve this location label. Try again.'
  } finally { if (active) scanBusy.value = false }
}
function openLocationCreation(name: string) {
  if (!locked.value && !childOpen.value) creationName.value = name
}
function createdLocation(row: LocalInventory['Location']) {
  if (!active || creationName.value === null) return
  creationName.value = null
  if (!locationPicker.value?.select(row)) {
    void locationPicker.value?.reviewCreation(row.name)
    error.value = 'Creation response did not match this inventory. Review existing locations.'
  }
}
function reviewLocations(name: string) {
  creationName.value = null
  void locationPicker.value?.reviewCreation(name)
}
async function save() {
  if (busy.value || blocked.value || childOpen.value) return
  error.value = ''
  if (!initial && !pending.value && !locationPicker.value?.validSelection()) {
    error.value = 'Choose a location or clear the search to leave it unassigned.'
    return
  }
  if (pending.value) {
    const elapsed = Date.now() - pending.value.started
    if (elapsed < 0 || elapsed >= retryWindow) {
      blocked.value = true
      error.value = 'The safe retry window has ended. Review existing boxes before creating another.'
      return
    }
  }
  const priorUncertain = !!pending.value
  busy.value = true
  try {
    if (initial) {
      const body = changes()
      if (!Object.keys(body).length) {
        error.value = 'No metadata changes to save.'
        return
      }
      const result = await props.inventory.updateContainer(initial.id, body, initial.version)
      if (active) emit('saved', result.data)
    } else {
      const action = pending.value ?? {
        body: { ...details(), locationId: locationId.value || null },
        key: newActionKey(), started: Date.now(),
      }
      pending.value = action
      const result = await props.inventory.createContainer(action.body, action.key)
      if (active) emit('saved', result.data)
    }
  } catch (cause) {
    if (!active) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === 401) {
      emit('expired')
      return
    }
    // A transport error or server failure can occur after commit. Do not
    // regenerate a key or silently patch a newer version on retry.
    const uncertain = status === undefined || status >= 500
    if (initial && (uncertain || status === 412 || status === 428)) {
      blocked.value = true
      error.value = status === 412
        ? 'This box changed since you opened it. Review the current box before editing again.'
        : 'Save could not be confirmed. Review the current box before editing again.'
    } else if (!initial && pending.value && (uncertain || priorUncertain || status === 409)) {
      error.value = 'Creation could not be confirmed. Retry the same request or review existing boxes before starting another.'
      if (status === 409) blocked.value = true
    } else {
      pending.value = null
      error.value = cause instanceof LocalApiError ? cause.message : 'Unable to save. Try again.'
    }
  } finally {
    if (active) busy.value = false
  }
}
onBeforeUnmount(() => { active = false })
</script>

<template>
  <LocalModal :title="initial ? 'Edit box details' : 'Add a box'" :close-blocked="locked || childOpen" @close="emit('cancel')">
  <section class="detail local-container-form" :aria-label="initial ? 'Edit box' : 'Create box'">
    <div class="eyebrow">{{ initial ? 'BOX ' + initial.number : 'QUICK ADD' }}</div>
    <h2>{{ initial ? 'Edit box details' : 'Add a box' }}</h2>
    <p class="subtle">A title or short summary is enough to get started. Label setup is a separate step; no QR label or item list required.</p>
    <form @submit.prevent="save">
      <fieldset :disabled="locked || childOpen">
        <label for="box-label">Title (optional)</label>
        <input id="box-label" v-model="label" maxlength="200" placeholder="Camping gear" />
        <label for="box-summary">Contents summary (optional)</label>
        <textarea id="box-summary" v-model="description" maxlength="2000" rows="3" placeholder="Unsorted equipment, inherited kitchen items…" />
        <template v-if="!initial">
          <LocalLocationPicker id="box-location" ref="locationPicker" v-model="locationId" label="Expected location" optional allow-create
            :inventory="inventory" :locations="locations" :lookup-warning="locationWarning" :disabled="locked || childOpen"
            @scan="openScanner" @create="openLocationCreation" @expired="emit('expired')" />
        </template>
        <p v-else class="subtle">Location and contents movement are separate actions. Box number stays unchanged.</p>
        <button type="button" class="text-button" :aria-expanded="expanded" @click="expanded = !expanded">
          {{ expanded ? 'Hide optional details' : 'Add physical and contents details' }}
        </button>
        <div v-if="expanded" class="local-form-grid">
          <div><label for="box-type">Physical type</label><input id="box-type" v-model="containerType" maxlength="200" placeholder="Plastic tote, cardboard…" /></div>
          <div class="local-form-wide"><label>Relative size</label>
            <LocalChoiceButtons v-model="size" label="Relative size" :options="[
              { value: '', label: 'Not recorded' }, { value: 'extra-small', label: 'Extra small' },
              { value: 'small', label: 'Small' }, { value: 'medium', label: 'Medium' },
              { value: 'large', label: 'Large' }, { value: 'extra-large', label: 'Extra large' }]" />
          </div>
          <div><label for="box-body-color">Body colour</label><input id="box-body-color" v-model="bodyColor" maxlength="100" /></div>
          <div><label for="box-lid-color">Lid colour</label><input id="box-lid-color" v-model="lidColor" maxlength="100" /></div>
          <div><label for="box-stored-for">Stored for</label><input id="box-stored-for" v-model="storedFor" maxlength="200" />
            <span class="subtle">A descriptive note, not an access permission.</span></div>
          <div class="local-form-wide"><label>Contents knowledge</label>
            <LocalChoiceButtons v-model="contentsStatus" label="Contents knowledge" :options="[
              { value: '', label: 'Not assessed' }, { value: 'unknown', label: 'Unknown' },
              { value: 'summary', label: 'Summary only' }, { value: 'partial', label: 'Partially itemized' },
              { value: 'itemized', label: 'Itemized' }]" />
            <span class="subtle">Your assessment, not a count or automatic completeness check.</span>
          </div>
        </div>
      </fieldset>
      <p v-if="error" class="alert" role="alert">{{ error }}</p>
      <div class="local-form-actions">
        <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy || childOpen">{{ busy ? 'Saving…' : pending ? 'Retry same request' : initial ? 'Save changes' : 'Create box' }}</button>
        <button v-if="!pending && !blocked" type="button" class="small-action" :disabled="busy || childOpen" @click="emit('cancel')">Cancel</button>
        <button v-else type="button" class="small-action" :disabled="busy || childOpen" @click="emit('review', initial?.id ?? null)">{{ initial ? 'Review current box' : 'Review existing boxes' }}</button>
      </div>
      <p v-if="pending || blocked" class="subtle">Review before repeating an uncertain action. Leaving this form discards the in-memory draft and retry key.</p>
    </form>
    <LocalCodePicker v-if="scanning" location-only :busy="scanBusy" :error="scanError" @code="scanned" @close="scanning = false" />
    <LocalLocationCreate v-if="creationName !== null" :inventory="inventory" :locations="locations" :lookup-warning="locationWarning"
      :initial-name="creationName" @created="createdLocation" @cancel="creationName = null" @review="reviewLocations" @expired="emit('expired')" />
  </section>
  </LocalModal>
</template>
