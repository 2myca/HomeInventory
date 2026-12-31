<script setup lang="ts">
import { durationText } from '../unitText'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import type { InventoryClient } from '../packingQuantity'
import type { WarrantyPolicyRoute } from '../localRoutes'
import LocalPageNav from './LocalPageNav.vue'
import LocalModal from './LocalModal.vue'
import LocalIcon from './LocalIcon.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'

type Policy = LocalInventory['WarrantyPolicy']
type Body = LocalInventory['SetWarrantyPolicy']
type Unit = 'days' | 'months' | 'years'
const props = defineProps<{ route: WarrantyPolicyRoute; inventory: InventoryClient; contextual?: boolean; initialName?: string }>()
const emit = defineEmits<{ navigate: [policyId?: string, operation?: 'new' | 'edit']; back: []; editing: [boolean]; expired: []; created: [Policy] }>()
const page = shallowRef<LocalInventory['WarrantyPolicyPage'] | null>(null)
const original = shallowRef<Policy | null>(null)
const name = ref(props.initialName?.slice(0, 200) ?? '')
const mode = ref<'fixed' | 'double'>('double')
const fixedDuration = ref<number | string>(1)
const fixedUnit = ref<Unit>('years')
const capBasis = ref<'none' | 'total' | 'additional'>('none')
const capDuration = ref<number | string>(1)
const capUnit = ref<Unit>('years')
const loading = ref(false)
const busy = ref(false)
const blocked = ref(false)
const pending = shallowRef<{ body: Body; key: string; started: number } | null>(null)
const error = ref('')
const editor = computed(() => props.route.operation === 'new' || props.route.operation === 'edit')
const closeBlocked = computed(() => busy.value || blocked.value || !!pending.value)
let active = true
let generation = 0
let lastPage = 1

function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    emit('expired')
    return true
  }
  return false
}
function accept(row: Policy) {
  if (row.groupId !== props.route.groupId || row.id !== props.route.policyId) throw new Error('Unexpected policy')
  original.value = row
  name.value = row.name
  mode.value = row.mode
  fixedDuration.value = row.fixedDuration ?? 1
  fixedUnit.value = row.fixedUnit ?? 'years'
  capBasis.value = row.capBasis ?? 'none'
  capDuration.value = row.capDuration ?? 1
  capUnit.value = row.capUnit ?? 'years'
}
async function load(number = lastPage) {
  const request = ++generation
  lastPage = number
  if (props.route.operation === 'new') return
  loading.value = true
  error.value = ''
  page.value = null
  original.value = null
  try {
    if (props.route.policyId) {
      const result = await props.inventory.warrantyPolicy(props.route.policyId)
      if (active && request === generation) accept(result.data)
    } else {
      const result = await props.inventory.warrantyPolicies({ page: number, pageSize: 24 })
      if (active && request === generation) {
        if (result.data.some(row => row.groupId !== props.route.groupId)) throw new Error('Unexpected household')
        page.value = result
      }
    }
  } catch (cause) {
    if (active && !expired(cause) && request === generation) error.value = 'Warranty policies could not be loaded. They may be unavailable or inaccessible.'
  } finally {
    if (active && request === generation) loading.value = false
  }
}
function duration(value: number | string) {
  const result = Number(value)
  if (!Number.isInteger(result) || result < 1 || result > 10000) throw new Error('Enter a whole number from 1 to 10000.')
  return result
}
function body(): Body {
  if (!name.value.trim() || name.value.length > 200) throw new Error('Enter a policy name of at most 200 characters.')
  return { name: name.value.trim(), mode: mode.value,
    fixedDuration: mode.value === 'fixed' ? duration(fixedDuration.value) : null,
    fixedUnit: mode.value === 'fixed' ? fixedUnit.value : null,
    capDuration: capBasis.value === 'none' ? null : duration(capDuration.value),
    capUnit: capBasis.value === 'none' ? null : capUnit.value,
    capBasis: capBasis.value === 'none' ? null : capBasis.value }
}
function finish(id?: string) {
  emit('editing', false)
  emit('navigate', id)
}
function cancel() {
  if (!closeBlocked.value) finish(props.route.policyId)
}
function review() {
  if (!busy.value) finish(props.route.policyId)
}
async function create(payload: Body) {
  if (!pending.value) pending.value = { body: payload, key: newActionKey(), started: Date.now() }
  return props.inventory.createWarrantyPolicy(pending.value.body, pending.value.key)
}
async function save() {
  if (busy.value || blocked.value || (!original.value && props.route.operation !== 'new')) return
  const priorUncertain = !!pending.value
  if (pending.value && (Date.now() - pending.value.started < 0 || Date.now() - pending.value.started >= 23 * 60 * 60 * 1000)) {
    blocked.value = true
    error.value = 'Safe retry window ended. Review existing policies before creating another.'
    return
  }
  let payload: Body
  try { payload = pending.value?.body ?? body() }
  catch (cause) { error.value = cause instanceof Error ? cause.message : 'Check the fields.'; return }
  busy.value = true
  error.value = ''
  try {
    const result = original.value
      ? await props.inventory.updateWarrantyPolicy(original.value.id, payload, original.value.version)
      : await create(payload)
    if (!active) return
    if (result.data.groupId !== props.route.groupId || (original.value && result.data.id !== original.value.id)) throw new Error('Unexpected saved policy')
    if (props.contextual && !original.value) {
      // A creation receipt must describe the original confirmed definition,
      // not another record or a newer mutable version.
      if (result.data.version !== 1 || Object.entries(payload).some(([key, value]) =>
          result.data[key as keyof Body] !== value)) throw new Error('Unexpected created policy')
      pending.value = null
      emit('created', result.data)
    } else {
      pending.value = null
      finish(result.data.id)
    }
  } catch (cause) {
    if (!active || expired(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    const uncertain = status === undefined || status >= 500
    if (original.value && (uncertain || [404, 409, 412, 428].includes(status ?? 0))) {
      blocked.value = true
      error.value = 'Save could not be confirmed or the policy changed. Review the current policy before editing again.'
    } else if (!original.value && pending.value && (uncertain || priorUncertain || status === 409)) {
      if (status === 409) blocked.value = true
      error.value = 'Creation could not be confirmed. Retry the same request or review existing policies.'
    } else {
      pending.value = null
      error.value = 'Unable to save the policy. Check the terms and your permission.'
    }
  } finally {
    if (active) busy.value = false
  }
}
function description(row: Policy) {
  return row.mode === 'double' ? 'Double manufacturer warranty' : 'Add ' + durationText(row.fixedDuration, row.fixedUnit)
}
function capDescription(row: Policy) {
  return row.capBasis ? 'Maximum ' + durationText(row.capDuration, row.capUnit) + (row.capBasis === 'total' ? ' total' : ' additional') : 'No cap recorded'
}
onMounted(() => { if (editor.value) emit('editing', true); void load() })
onBeforeUnmount(() => { active = false; ++generation; if (editor.value) emit('editing', false) })
</script>

<template>
  <section class="local-settings" aria-label="Warranty policies">
    <template v-if="!contextual">
      <button type="button" class="text-button" :disabled="editor" @click="emit('back')">← Workspaces</button>
      <h1>Warranty policies</h1>
      <p class="subtle">This household</p>
      <p class="subtle">Reusable household extension rules. A policy does not prove that a purchase qualifies. Use a descriptive name, never a card number.</p>
    </template>
    <template v-if="!editor">
      <p v-if="loading" role="status">Loading warranty policies…</p>
      <p v-else-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load()">Retry</button></p>
      <template v-else-if="original">
        <button type="button" class="text-button" @click="emit('navigate')">← All warranty policies</button>
        <div class="detail">
          <h2>{{ original.name }}</h2>
          <p>{{ description(original) }}</p><p>{{ capDescription(original) }}</p>
          <button type="button" class="small-action" @click="emit('navigate', original.id, 'edit')"><LocalIcon name="edit" /> Edit policy</button>
        </div>
      </template>
      <template v-else-if="page">
        <p v-if="!page.data.length" class="empty-note">No warranty policies on this page.</p>
        <ul v-else class="results-list">
          <li v-for="row in page.data" :key="row.id">
            <div class="result-info"><button type="button" class="text-button" @click="emit('navigate', row.id)">{{ row.name }}</button><span>{{ description(row) }} · {{ capDescription(row) }}</span></div>
            <button type="button" class="small-action" :aria-label="'Edit ' + row.name" @click="emit('navigate', row.id, 'edit')"><LocalIcon name="edit" /></button>
          </li>
        </ul>
        <LocalPageNav :meta="page.meta" label="Warranty policies" @page="load" />
        <button type="button" class="local-primary" @click="emit('navigate', undefined, 'new')">+ Add warranty policy</button>
      </template>
    </template>
    <LocalModal v-else :title="route.operation === 'new' ? 'Add warranty policy' : 'Edit warranty policy'" :close-blocked="closeBlocked" @close="cancel">
      <section class="local-container-form">
        <p v-if="contextual" class="subtle">Create a reusable policy with the terms that apply to this purchase. Use a descriptive name, never a card number.</p>
        <p v-if="loading" role="status">Loading policy…</p>
        <p v-if="error" role="alert">{{ error }}</p>
        <button v-if="!loading && !original && route.operation === 'edit'" type="button" class="small-action" @click="load()">Retry</button>
        <form v-if="route.operation === 'new' || original" aria-label="Warranty policy details" @submit.prevent="save">
          <fieldset :disabled="busy || blocked || !!pending">
            <label for="policy-name">Policy name</label>
            <input id="policy-name" v-model="name" maxlength="200" required />
            <label>Extension</label>
            <LocalChoiceButtons v-model="mode" label="Extension" :options="[{ value: 'double', label: 'Double warranty' }, { value: 'fixed', label: 'Fixed duration' }]" />
            <template v-if="mode === 'fixed'">
              <label for="policy-fixed-duration">Additional duration</label>
              <LocalNumberStepper id="policy-fixed-duration" v-model="fixedDuration" label="additional duration" :max="10000" :digits="2" />
              <label>Duration unit</label>
              <LocalChoiceButtons v-model="fixedUnit" label="Duration unit" :options="[{ value: 'days', label: 'Days' }, { value: 'months', label: 'Months' }, { value: 'years', label: 'Years' }]" />
            </template>
            <label>Maximum warranty duration</label>
            <LocalChoiceButtons v-model="capBasis" label="Maximum warranty duration" :options="[{ value: 'none', label: 'No cap' }, { value: 'additional', label: 'Additional duration' }, { value: 'total', label: 'Total duration' }]" />
            <template v-if="capBasis !== 'none'">
              <label for="policy-cap-duration">Maximum duration</label>
              <LocalNumberStepper id="policy-cap-duration" v-model="capDuration" label="maximum duration" :max="10000" :digits="2" />
              <label>Maximum duration unit</label>
              <LocalChoiceButtons v-model="capUnit" label="Maximum duration unit" :options="[{ value: 'days', label: 'Days' }, { value: 'months', label: 'Months' }, { value: 'years', label: 'Years' }]" />
            </template>
          </fieldset>
          <p class="subtle">Saving changes the reusable definition only. Existing purchase information is unchanged.</p>
          <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy">{{ busy ? 'Saving…' : pending ? 'Retry same creation' : 'Save policy' }}</button>
        </form>
        <button v-if="blocked || pending" type="button" class="small-action" :disabled="busy" @click="review">Review current policies</button>
        <button v-else type="button" class="small-action" :disabled="busy" @click="cancel">Cancel</button>
      </section>
    </LocalModal>
  </section>
</template>
