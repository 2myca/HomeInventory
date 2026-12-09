<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory, type createLocalApi } from '../localApi'
import type { ProductionRoute } from '../localRoutes'
import LocalProductionRecordPicker from './LocalProductionRecordPicker.vue'
import LocalProductionItemPicker from './LocalProductionItemPicker.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'

type Body = LocalInventory['CompleteProduction']
type Selection = { id: string; label: string; detail?: string; stock?: LocalInventory['StockViewRow'] }
type Input = { key: number; source: Selection | null; quantity: string }
type Output = { key: number; itemId: string; itemName: string; quantity: string; destinationKind: 'location' | 'container'; destination: Selection | null; purpose: '' | 'household' | 'sale' | 'unassigned'; producedOn: string; expiresOn: string; batchCode: string }
const props = defineProps<{ route: Extract<ProductionRoute, { view: 'events' }>; inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']>; locations: LocalInventory['Location'][] }>()
const emit = defineEmits<{ navigate: [ProductionRoute]; editing: [boolean]; expired: [] }>()
let serial = 0
let active = true
const inputs = ref<Input[]>([])
const outputs = ref<Output[]>([])
const recipe = shallowRef<LocalInventory['ProductionRecipe'] | null>(null)
const loading = ref(false)
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const reviewed = shallowRef<Body | null>(null)
const pending = shallowRef<{ body: Body; key: string; started: number } | null>(null)
const locked = computed(() => !!reviewed.value || busy.value || blocked.value || !!pending.value)
const recipeReady = computed(() => !props.route.recipeId || !!recipe.value)
function addInput() { if (!locked.value && inputs.value.length < 50) inputs.value.push({ key: ++serial, source: null, quantity: '1' }) }
function addOutput() { if (!locked.value && outputs.value.length < 50) outputs.value.push({ key: ++serial, itemId: '', itemName: '', quantity: '1', destinationKind: 'location', destination: null, purpose: '', producedOn: '', expiresOn: '', batchCode: '' }) }
function expire(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) { active = false; emit('expired'); return true }
  return false
}
async function loadRecipe() {
  const { recipeId, revision } = props.route
  if (!recipeId || revision === undefined) return
  loading.value = true; error.value = ''
  try {
    const { data } = await props.inventory.productionRecipeRevision(recipeId, revision)
    if (!active) return
    if (data.id !== recipeId || data.version !== revision) throw new Error('Unexpected revision')
    recipe.value = data
  } catch (cause) { if (active && !expire(cause)) error.value = 'Exact recipe revision could not be loaded. Retry or return to history.' }
  finally { if (active) loading.value = false }
}
function otherSources(key: number) { return inputs.value.filter(row => row.key !== key && row.source).map(row => row.source!.id) }
function count(value: string, max = 2147483647) { return /^\d+$/.test(value) && Number(value) >= 1 && Number(value) <= max }
function date(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value < '1000-01-01') return false
  const parsed = new Date(value + 'T00:00:00Z')
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value
}
function review() {
  if (locked.value || loading.value || !recipeReady.value) return
  error.value = ''
  const sources = inputs.value
  if (!sources.length || sources.length > 50 || new Set(sources.map(row => row.source?.id)).size !== sources.length ||
    sources.some(row => !row.source?.stock || row.source.stock.details.assetId !== null ||
      !count(row.quantity, row.source.stock.details.quantity))) {
    error.value = 'Choose distinct counted source placements and enter quantities within the available stock.'; return
  }
  if (!outputs.value.length || outputs.value.length > 50 || outputs.value.some(row => !row.itemId || !row.destination ||
    !row.purpose || !count(row.quantity) || !date(row.producedOn) ||
    (row.expiresOn && (!date(row.expiresOn) || row.expiresOn < row.producedOn)) || row.batchCode.trim().length > 200)) {
    error.value = 'Complete each output with an item, positive whole quantity, destination, intended use and valid batch dates.'; return
  }
  reviewed.value = {
    recipe: recipe.value ? { id: recipe.value.id, version: recipe.value.version } : null,
    inputs: sources.map(row => ({ placementId: row.source!.id, version: row.source!.stock!.details.version, quantity: Number(row.quantity) })),
    outputs: outputs.value.map(row => ({ itemId: row.itemId, quantity: Number(row.quantity),
      containerId: row.destinationKind === 'container' ? row.destination!.id : null,
      locationId: row.destinationKind === 'location' ? row.destination!.id : null,
      purpose: row.purpose === 'household' || row.purpose === 'sale' ? row.purpose : null,
      producedOn: row.producedOn, expiresOn: row.expiresOn || null, batchCode: row.batchCode.trim() || null })),
  }
}
function leave(eventId?: string) {
  if (busy.value) return
  emit('editing', false)
  emit('navigate', { kind: 'production', groupId: props.route.groupId, view: 'events', ...(eventId ? { eventId } : {}) })
}
async function complete() {
  if (busy.value || blocked.value || !reviewed.value) return
  const retry = !!pending.value
  if (!pending.value) pending.value = { body: reviewed.value, key: newActionKey(), started: Date.now() }
  const action = pending.value
  const elapsed = Date.now() - action.started
  if (elapsed < 0 || elapsed >= 23 * 60 * 60 * 1000) {
    blocked.value = true; error.value = 'Safe retry window ended. Review production history and current stock.'; return
  }
  busy.value = true; error.value = ''
  try {
    const { data } = await props.inventory.completeProduction(action.body, action.key)
    if (!active) return
    // History orders outputs by lot identity, not the submitted line index.
    // Compare the complete multiset, allowing repeated identical output facts.
    const unmatched = [...data.outputs]
    const outputsMatch = action.body.outputs.every(output => {
      const index = unmatched.findIndex(row => !!row.lotId && !!row.placementId &&
        row.itemId === output.itemId && row.quantity === output.quantity &&
        row.containerId === output.containerId && row.locationId === output.locationId && row.purpose === output.purpose &&
        row.producedOn === output.producedOn && row.expiresOn === output.expiresOn && row.batchCode === output.batchCode)
      if (index < 0) return false
      unmatched.splice(index, 1)
      return true
    })
    // A malformed success is uncertain, not permission to submit a new key.
    if (!data.id || data.recipe?.id !== action.body.recipe?.id || data.recipe?.version !== action.body.recipe?.version ||
      data.inputs.length !== action.body.inputs.length || data.outputs.length !== action.body.outputs.length ||
      action.body.inputs.some(input => !data.inputs.some(row => row.placementId === input.placementId && row.version === input.version && row.quantity === input.quantity)) ||
      !outputsMatch || new Set(data.outputs.map(row => row.lotId)).size !== data.outputs.length ||
      new Set(data.outputs.map(row => row.placementId)).size !== data.outputs.length) throw new Error('Unexpected completion')
    pending.value = null; busy.value = false; leave(data.id)
  } catch (cause) {
    if (!active || expire(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === undefined || status >= 500) error.value = 'Completion could not be confirmed. Retry the same request or review history.'
    else {
      blocked.value = true
      error.value = retry ? 'Retry was not confirmed. Review history and current stock before starting again.' : 'Completion was rejected. Review history and current stock before starting again.'
    }
  } finally { if (active) busy.value = false }
}
onMounted(() => { emit('editing', true); addInput(); addOutput(); void loadRecipe() })
onBeforeUnmount(() => { active = false; emit('editing', false) })
</script>
<template>
  <section class="local-production" aria-label="Record production">
    <h1>Record production</h1>
    <p class="subtle">Record actual whole-count inputs and outputs. Plans never consume stock. Each output creates a new batch.</p>
    <p v-if="recipe">Recipe: <strong>{{ recipe.name }}</strong> · exact revision {{ recipe.version }}. Actual quantities may differ from the plan.</p>
    <p v-else-if="!route.recipeId">Ad hoc production · no recipe selected. To use a saved recipe, open its exact revision from Recipes.</p>
    <p v-if="loading" role="status">Loading recipe revision…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="!recipeReady && !loading" type="button" class="small-action" @click="loadRecipe">Retry recipe</button>
    <form v-if="recipeReady" class="detail local-container-form" aria-label="Production completion" @submit.prevent="review">
      <fieldset :disabled="locked">
        <h2>Actual inputs</h2>
        <div v-for="(row, index) in inputs" :key="row.key" class="production-line">
          <LocalProductionRecordPicker :id="'source-' + row.key" :label="'Source stock ' + (index + 1)" kind="stock" :inventory="inventory" :locations="locations" v-model="row.source" :exclude="otherSources(row.key)" :disabled="locked" @expired="emit('expired')" />
          <p v-if="row.source" class="subtle">{{ row.source.detail }}</p>
          <label :for="'input-count-' + row.key">Quantity used</label>
          <LocalNumberStepper :id="'input-count-' + row.key" label="quantity used" v-model="row.quantity" :max="row.source?.stock?.details.quantity || 2147483647" :disabled="locked" />
          <p v-if="row.source?.stock && count(row.quantity, row.source.stock.details.quantity)">{{ row.source.stock.details.quantity }} before · {{ row.quantity }} used · {{ row.source.stock.details.quantity - Number(row.quantity) }} remaining</p>
          <button type="button" class="small-action" @click="inputs.splice(index, 1)">Remove input</button>
        </div>
        <button type="button" class="small-action" :disabled="inputs.length >= 50" @click="addInput">+ Add input</button>
        <h2>Actual outputs</h2>
        <div v-for="(row, index) in outputs" :key="row.key" class="production-line">
          <LocalProductionItemPicker :id="'output-item-' + row.key" :label="'Output item ' + (index + 1)" :inventory="inventory" v-model="row.itemId" :disabled="locked" @selected="row.itemName = $event.name" @expired="emit('expired')" />
          <label :for="'output-count-' + row.key">Quantity produced</label>
          <LocalNumberStepper :id="'output-count-' + row.key" label="quantity produced" v-model="row.quantity" :max="2147483647" :disabled="locked" />
          <LocalChoiceButtons label="Destination type" :model-value="row.destinationKind" :options="[{ value: 'location', label: 'Room or location' }, { value: 'container', label: 'Box' }]" :disabled="locked"
            @update:model-value="value => { row.destinationKind = value; row.destination = null }" />
          <LocalProductionRecordPicker :key="row.destinationKind" :id="'destination-' + row.key" label="Destination" :kind="row.destinationKind" :inventory="inventory" :locations="locations" v-model="row.destination" :disabled="locked" @expired="emit('expired')" />
          <LocalChoiceButtons label="Intended use" v-model="row.purpose" :options="[{ value: 'household', label: 'Household' }, { value: 'sale', label: 'For sale' }, { value: 'unassigned', label: 'Unassigned' }]" :disabled="locked" />
          <label :for="'produced-' + row.key">Production date</label><input :id="'produced-' + row.key" v-model="row.producedOn" type="date" min="1000-01-01" max="9999-12-31" required />
          <label :for="'expiry-' + row.key">Expiry date (optional)</label><input :id="'expiry-' + row.key" v-model="row.expiresOn" type="date" :min="row.producedOn || '1000-01-01'" max="9999-12-31" />
          <label :for="'batch-' + row.key">Batch code (optional)</label><input :id="'batch-' + row.key" v-model="row.batchCode" maxlength="200" />
          <button type="button" class="small-action" @click="outputs.splice(index, 1)">Remove output</button>
        </div>
        <button type="button" class="small-action" :disabled="outputs.length >= 50" @click="addOutput">+ Add output</button>
      </fieldset>
      <button v-if="!reviewed" type="submit" class="local-primary">Review production</button>
    </form>
    <div v-if="reviewed" class="detail" aria-label="Review actual production">
      <h2>Confirm stock changes</h2>
      <p>All inputs and outputs are recorded together, or none are. A recipe does not determine these quantities.</p>
      <ul class="results-list"><li v-for="row in inputs" :key="row.key"><span>{{ row.source?.label }} · {{ row.source?.detail }}</span><strong>{{ row.source!.stock!.details.quantity }} → {{ row.source!.stock!.details.quantity - Number(row.quantity) }} (−{{ row.quantity }})</strong></li></ul>
      <ul class="results-list"><li v-for="row in outputs" :key="row.key"><span>{{ row.itemName }} · {{ row.destination?.label }} · {{ row.purpose }} · {{ row.producedOn }} · {{ row.batchCode || 'No batch code' }} · {{ row.expiresOn || 'No expiry' }}</span><strong>+{{ row.quantity }}</strong></li></ul>
      <div class="local-form-actions">
        <button v-if="!blocked" type="button" class="local-primary" :disabled="busy" @click="complete">{{ busy ? 'Recording…' : pending ? 'Retry same completion' : 'Complete production' }}</button>
        <button v-if="!pending && !blocked" type="button" class="small-action" @click="reviewed = null">Edit quantities and details</button>
      </div>
    </div>
    <p v-if="pending || blocked" class="subtle">Leaving discards the in-memory retry key. Check history and stock before making another completion.</p>
    <button type="button" class="small-action" :disabled="busy" @click="leave()">{{ pending || blocked ? 'Review production history' : 'Cancel' }}</button>
  </section>
</template>
