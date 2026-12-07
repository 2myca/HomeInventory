<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type createLocalApi, type LocalInventory } from '../localApi'

import { locationPath } from '../locationPath'

type Container = LocalInventory['Container']
type Details = LocalInventory['UpdateContainerDetails']
type Create = LocalInventory['CreateContainer']
type InventoryClient = ReturnType<ReturnType<typeof createLocalApi>['forSession']>

const props = defineProps<{
  inventory: InventoryClient
  container: Container | null
  locations: LocalInventory['Location'][]
  locationWarning: boolean
}>()
const emit = defineEmits<{ saved: [Container]; cancel: []; review: [string | null]; expired: [] }>()
const initial = props.container
const label = ref(initial?.label ?? '')
const description = ref(initial?.description ?? '')
const locationId = ref('')
const containerType = ref(initial?.containerType ?? '')
const size = ref<NonNullable<Details['size']> | ''>(initial?.size ?? '')
const bodyColor = ref(initial?.bodyColor ?? '')
const lidColor = ref(initial?.lidColor ?? '')
const storedFor = ref(initial?.storedFor ?? '')
const qrStatus = ref<NonNullable<Details['qrStatus']> | ''>(initial?.qrStatus ?? '')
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
    storedFor: clean(storedFor.value), qrStatus: qrStatus.value || null,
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

async function save() {
  if (busy.value || blocked.value) return
  error.value = ''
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
  <section class="detail local-container-form" :aria-label="initial ? 'Edit box' : 'Create box'">
    <div class="eyebrow">{{ initial ? 'BOX ' + initial.number : 'QUICK ADD' }}</div>
    <h2>{{ initial ? 'Edit box details' : 'Add a box' }}</h2>
    <p class="subtle">A title or short summary is enough to get started. No QR label or item list required.</p>
    <form @submit.prevent="save">
      <fieldset :disabled="locked">
        <label for="box-label">Title (optional)</label>
        <input id="box-label" v-model="label" maxlength="200" placeholder="Camping gear" />
        <label for="box-summary">Contents summary (optional)</label>
        <textarea id="box-summary" v-model="description" maxlength="2000" rows="3" placeholder="Unsorted equipment, inherited kitchen items…" />
        <template v-if="!initial">
          <label for="box-location">Expected location</label>
          <select id="box-location" v-model="locationId">
            <option value="">Not assigned</option>
            <option v-for="room in locations" :key="room.id" :value="room.id">{{ locationPath(room.id, locations) }}</option>
          </select>
          <p v-if="locationWarning" class="subtle">Location list may be incomplete. You can leave this unassigned.</p>
        </template>
        <p v-else class="subtle">Location and contents movement are separate actions. Box number stays unchanged.</p>
        <button type="button" class="text-button" :aria-expanded="expanded" @click="expanded = !expanded">
          {{ expanded ? 'Hide optional details' : 'Add physical and contents details' }}
        </button>
        <div v-if="expanded" class="local-form-grid">
          <div><label for="box-type">Physical type</label><input id="box-type" v-model="containerType" maxlength="200" placeholder="Plastic tote, cardboard…" /></div>
          <div><label for="box-size">Relative size</label><select id="box-size" v-model="size">
            <option value="">Not recorded</option><option value="extra-small">Extra small</option><option value="small">Small</option>
            <option value="medium">Medium</option><option value="large">Large</option><option value="extra-large">Extra large</option>
          </select></div>
          <div><label for="box-body-color">Body colour</label><input id="box-body-color" v-model="bodyColor" maxlength="100" /></div>
          <div><label for="box-lid-color">Lid colour</label><input id="box-lid-color" v-model="lidColor" maxlength="100" /></div>
          <div><label for="box-stored-for">Stored for</label><input id="box-stored-for" v-model="storedFor" maxlength="200" />
            <span class="subtle">A descriptive note, not an access permission.</span></div>
          <div><label for="box-qr-status">Physical QR label</label><select id="box-qr-status" v-model="qrStatus">
            <option value="">Not recorded</option><option value="unlabelled">Unlabelled</option><option value="labelled">Labelled</option>
          </select></div>
          <div><label for="box-contents-status">Contents knowledge</label><select id="box-contents-status" v-model="contentsStatus">
            <option value="">Not assessed</option><option value="unknown">Unknown</option><option value="summary">Summary only</option>
            <option value="partial">Partially itemized</option><option value="itemized">Itemized</option>
          </select><span class="subtle">Your assessment, not a count or automatic completeness check.</span></div>
        </div>
      </fieldset>
      <p v-if="error" class="alert" role="alert">{{ error }}</p>
      <div class="local-form-actions">
        <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy">{{ busy ? 'Saving…' : pending ? 'Retry same request' : initial ? 'Save changes' : 'Create box' }}</button>
        <button v-if="!pending && !blocked" type="button" class="small-action" :disabled="busy" @click="emit('cancel')">Cancel</button>
        <button v-else type="button" class="small-action" :disabled="busy" @click="emit('review', initial?.id ?? null)">{{ initial ? 'Review current box' : 'Review existing boxes' }}</button>
      </div>
      <p v-if="pending || blocked" class="subtle">Review before repeating an uncertain action. Leaving this form discards the in-memory draft and retry key.</p>
    </form>
  </section>
</template>
