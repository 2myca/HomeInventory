<script setup lang="ts">
import DateText from './ui/DateText.vue'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, catalogueBasis, positivePackingAmount, quantityText, stockQuantitySuffix, sameQuantity, type InventoryClient, type PackingItem, type PackingAmount } from '../packingQuantity'
import { parseQuantityEntry, subtractQuantities, type QuantityBasis, type EntryUnit } from '../quantity'
import LocalProductionQuantity from './LocalProductionQuantity.vue'
import type { ProductionRoute } from '../localRoutes'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import LocalPageNav from './LocalPageNav.vue'
import LocalProductionItemPicker from './LocalProductionItemPicker.vue'
import LocalProductionCompletion from './LocalProductionCompletion.vue'

type Recipe = LocalInventory['ProductionRecipe'] | V2['ProductionRecipe']
type Body = LocalInventory['SetProductionRecipe']
type CandidateBody = V2['SetProductionRecipe']
type Event = LocalInventory['ProductionEvent'] | V2['ProductionEvent']
type DraftLine = { key: number; itemId: string; label: string; quantity: string; basis?: QuantityBasis; unit: EntryUnit }
type Pending = { key: string; started: number } & ({ candidate: false; body: Body } | { candidate: true; body: CandidateBody })
const props = defineProps<{ route: ProductionRoute; locations?: LocalInventory['Location'][]; inventory: InventoryClient }>()
const emit = defineEmits<{ navigate: [ProductionRoute]; back: []; editing: [boolean]; expired: [] }>()
const recipes = shallowRef<LocalInventory['ProductionRecipeSummaryPage'] | null>(null)
const events = shallowRef<LocalInventory['ProductionEventSummaryPage'] | null>(null)
const history = shallowRef<LocalInventory['ProductionRecipeSummaryPage'] | null>(null)
const recipe = shallowRef<Recipe | null>(null)
const event = shallowRef<Event | null>(null)
const names = ref<Record<string, string>>({})
const query = ref('')
const name = ref('')
const inputs = ref<DraftLine[]>([])
const outputs = ref<DraftLine[]>([])
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const blocked = ref(false)
const pending = shallowRef<Pending | null>(null)
const candidate = computed(() => isCandidate(props.inventory))
const editor = computed(() => props.route.view === 'recipes' && !!props.route.operation)
const locked = computed(() => busy.value || blocked.value || !!pending.value)
let active = true
let generation = 0
let serial = 0
let listPage = 1
function buildRoute(value: Omit<Extract<ProductionRoute, { view: 'recipes' }>, 'kind' | 'groupId'> | Omit<Extract<ProductionRoute, { view: 'events' }>, 'kind' | 'groupId'>) {
  return { kind: 'production' as const, groupId: props.route.groupId, ...value } as ProductionRoute
}
function go(value: Parameters<typeof buildRoute>[0]) {
  if (busy.value) return
  emit('editing', false)
  emit('navigate', buildRoute(value))
}
function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false; emit('expired'); return true
  }
  return false
}
function displayName(id: string) { return names.value[id] ?? 'Item ' + id.slice(-8) }
async function resolveNames(ids: string[]) {
  // Bounded by the contract, six parallel reads at most; never load the
  // entire catalogue or guess an item from its name.
  const unique = [...new Set(ids)]
  for (let offset = 0; offset < unique.length && active; offset += 6) {
    await Promise.all(unique.slice(offset, offset + 6).map(async id => {
      try {
        const { data } = await props.inventory.itemInformation(id)
        if (!active) return
        if (data.item.id === id && data.item.groupId === props.inventory.groupId) names.value[id] = data.item.name
      } catch (cause) { if (active) expired(cause) }
    }))
  }
}
function addLine(direction: 'inputs' | 'outputs') {
  const rows = direction === 'inputs' ? inputs.value : outputs.value
  if (rows.length < 50) rows.push({ key: ++serial, itemId: '', label: '', quantity: '1', unit: 'count' })
}
function seed(value: Recipe) {
  name.value = value.name
  const lines = (rows: Recipe['inputs']): DraftLine[] => rows.map(row => ({
    key: ++serial, itemId: row.itemId, label: displayName(row.itemId),
    quantity: typeof row.quantity === 'number' ? String(row.quantity) : row.quantity.amount,
    basis: typeof row.quantity === 'number' ? undefined : row.quantity.unit,
    unit: typeof row.quantity === 'number' ? 'count' : row.quantity.unit,
  }))
  inputs.value = lines(value.inputs)
  outputs.value = lines(value.outputs)
}
function selectLine(line: DraftLine, row: PackingItem) {
  if (!candidate.value) return
  const basis = catalogueBasis(row)
  if (line.basis !== basis) { line.quantity = '1'; line.unit = basis }
  line.basis = basis
}
function validateAmounts(rows: { quantity: PackingAmount }[]) {
  for (const { quantity } of rows) {
    if ((typeof quantity !== 'number') !== candidate.value || !positivePackingAmount(quantity))
      throw new Error('Unexpected recipe quantity')
    quantityText(quantity)
  }
}
async function load(number = 1) {
  const request = ++generation
  listPage = number
  loading.value = true
  error.value = ''
  try {
    const current = props.route
    if (current.view === 'recipes') {
      if (current.operation === 'new') {
        if (!inputs.value.length) addLine('inputs')
        if (!outputs.value.length) addLine('outputs')
      } else if (current.recipeId) {
        const result = current.revision === undefined
          ? await props.inventory.productionRecipe(current.recipeId)
          : await props.inventory.productionRecipeRevision(current.recipeId, current.revision)
        if (!active || request !== generation) return
        if (result.data.id !== current.recipeId || (current.revision !== undefined && result.data.version !== current.revision)) throw new Error('Unexpected recipe')
        validateAmounts([...result.data.inputs, ...result.data.outputs])
        recipe.value = result.data
        await resolveNames([...result.data.inputs, ...result.data.outputs].map(row => row.itemId))
        if (!active || request !== generation) return
        if (editor.value) seed(result.data)
        else await loadHistory()
      } else {
        const result = await props.inventory.productionRecipes({ page: number, pageSize: 24, ...(query.value.trim() ? { q: query.value.trim() } : {}) })
        if (active && request === generation) recipes.value = result
      }
    } else if (current.eventId || current.lotId) {
      const result = current.eventId ? await props.inventory.productionEvent(current.eventId) : await props.inventory.productionProducer(current.lotId!)
      if (!active || request !== generation) return
      if ((current.eventId && result.data?.id !== current.eventId) ||
          (current.lotId && result.data && !result.data.outputs.some(row => row.lotId === current.lotId))) throw new Error('Unexpected production event')
      if (result.data) {
        validateAmounts([...result.data.inputs, ...result.data.outputs])
        for (const row of result.data.inputs) {
          if (typeof row.quantity !== 'number' && typeof row.beforeQuantity !== 'number' &&
              !sameQuantity(subtractQuantities(row.beforeQuantity, row.quantity), row.remainingQuantity))
            throw new Error('Unexpected historical balance')
        }
      }
      event.value = result.data
      if (result.data) await resolveNames([...result.data.inputs, ...result.data.outputs].map(row => row.itemId))
    } else {
      const result = await props.inventory.productionEvents({ page: number, pageSize: 24 })
      if (active && request === generation) events.value = result
    }
  } catch (cause) {
    if (active && request === generation && !expired(cause)) error.value = 'Production records could not be loaded. Retry or return to the list.'
  } finally { if (active && request === generation) loading.value = false }
}
async function loadHistory(number = 1) {
  const current = props.route
  if (current.view !== 'recipes' || !current.recipeId) return
  try {
    const result = await props.inventory.productionRecipeRevisions(current.recipeId, { page: number, pageSize: 12 })
    if (!active) return
    if (result.data.some(row => row.id !== current.recipeId)) throw new Error('Unexpected recipe history')
    history.value = result
  } catch (cause) { if (active && !expired(cause)) error.value = 'Recipe history unavailable. Retry.' }
}
function validLines(rows: DraftLine[]) {
  return rows.length > 0 && rows.length <= 50 && new Set(rows.map(row => row.itemId)).size === rows.length &&
    rows.every(row => {
      if (!row.itemId) return false
      if (!candidate.value) return /^\d+$/.test(row.quantity) && Number(row.quantity) >= 1 && Number(row.quantity) <= 2147483647
      try { if (!row.basis) return false; parseQuantityEntry(row.quantity, row.basis, row.unit); return true }
      catch { return false }
    })
}
async function save() {
  if (busy.value || blocked.value || props.route.view !== 'recipes' || !editor.value || (props.route.operation === 'edit' && !recipe.value)) return
  error.value = ''
  const retry = !!pending.value
  if (!pending.value) {
    if (!name.value.trim() || !validLines(inputs.value) || !validLines(outputs.value)) {
      error.value = candidate.value ? 'Enter a name, distinct items per direction, and positive exact quantities.' : 'Enter a name, distinct items per direction, and positive whole quantities.'
      return
    }
    const receipt = { key: newActionKey(), started: Date.now() }
    if (candidate.value) {
      const terms = (rows: DraftLine[]) => rows.map(row => ({ itemId: row.itemId, quantity: parseQuantityEntry(row.quantity, row.basis!, row.unit) }))
      pending.value = { ...receipt, candidate: true, body: { name: name.value.trim(), inputs: terms(inputs.value), outputs: terms(outputs.value) } }
    } else {
      const terms = (rows: DraftLine[]) => rows.map(row => ({ itemId: row.itemId, quantity: Number(row.quantity) }))
      pending.value = { ...receipt, candidate: false, body: { name: name.value.trim(), inputs: terms(inputs.value), outputs: terms(outputs.value) } }
    }
  }
  const elapsed = Date.now() - pending.value.started
  if (elapsed < 0 || elapsed >= 23 * 60 * 60 * 1000) { blocked.value = true; error.value = 'Safe retry window ended. Review saved recipes.'; return }
  const action = pending.value
  busy.value = true
  try {
    const inventory = props.inventory
    const original = props.route.operation === 'edit' ? recipe.value : null
    const result = isCandidate(inventory)
      ? action.candidate ? (original
        ? await inventory.reviseProductionRecipe(original.id, action.body, original.version, action.key)
        : await inventory.createProductionRecipe(action.body, action.key)) : null
      : !action.candidate ? (original
        ? await inventory.reviseProductionRecipe(original.id, action.body, original.version, action.key)
        : await inventory.createProductionRecipe(action.body, action.key)) : null
    if (!result) throw new Error('Quantity contract changed')
    if (!active) return
    if (result.data.version !== (recipe.value ? recipe.value.version + 1 : 1) || (recipe.value && result.data.id !== recipe.value.id)) throw new Error('Unexpected saved revision')
    if (action.candidate) {
      validateAmounts([...result.data.inputs, ...result.data.outputs])
      if (result.data.name !== action.body.name || (['inputs', 'outputs'] as const).some(direction =>
        result.data[direction].length !== action.body[direction].length ||
        action.body[direction].some(term => !result.data[direction].some(row => row.itemId === term.itemId && sameQuantity(row.quantity, term.quantity)))))
        throw new Error('Unexpected recipe terms')
    }
    pending.value = null
    busy.value = false
    go({ view: 'recipes', recipeId: result.data.id })
  } catch (cause) {
    if (!active || expired(cause)) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === undefined || status >= 500) error.value = 'Save could not be confirmed. Retry the same request or review recipes.'
    else if ([404, 409, 412, 428].includes(status) || retry) {
      blocked.value = true
      error.value = 'Review existing recipes before editing again. No new request will be sent.'
    } else { pending.value = null; error.value = 'Unable to save recipe.' }
  } finally { if (active) busy.value = false }
}
function openEventRecipe() {
  const reference = event.value?.recipe
  if (reference) go({ view: 'recipes', recipeId: reference.id, revision: reference.version })
}
function traceLot(id: string | null) { if (id) go({ view: 'events', lotId: id }) }
function review() {
  pending.value = null
  go({ view: 'recipes', ...(recipe.value ? { recipeId: recipe.value.id } : {}) })
}
onMounted(() => { if (props.route.view === 'events' && props.route.operation === 'new') return; if (editor.value) emit('editing', true); void load() })
onBeforeUnmount(() => { active = false; ++generation; if (editor.value) emit('editing', false) })
</script>
<template>
  <LocalProductionCompletion v-if="route.view === 'events' && route.operation === 'new'" :route="route" :inventory="inventory" :locations="locations || []"
    @navigate="emit('navigate', $event)" @editing="emit('editing', $event)" @expired="emit('expired')" />
  <section v-else class="local-production" aria-label="Production">
    <button type="button" class="text-button" :disabled="editor" @click="emit('back')">← Recorded stock</button>
    <h1>{{ route.view === 'recipes' ? 'Recipes' : 'Production history' }}</h1>
    <LocalChoiceButtons label="Production views" :disabled="editor" :model-value="route.view"
      :options="[{ value: 'recipes', label: 'Recipes' }, { value: 'events', label: 'Production history' }]"
      @update:model-value="value => go({ view: value })" />
    <p class="subtle">Shared household inventory. Recipe plans never change stock. History shows actual completed production.</p>
    <p v-if="loading" role="status">Loading production records…</p>
    <p v-if="error" role="alert">{{ error }} <button v-if="!editor" type="button" class="small-action" @click="load(listPage)">Retry</button></p>
    <template v-if="route.view === 'recipes'">
      <form v-if="editor && !loading && (route.operation === 'new' || recipe)" class="detail local-container-form" aria-label="Recipe editor" @submit.prevent="save">
        <h2>{{ route.operation === 'new' ? 'New recipe' : 'Edit recipe' }}</h2>
        <p>{{ candidate ? 'Use exact quantities in each catalogue item’s measurement basis.' : 'Whole counted units only.' }} Saving creates a recipe revision, not stock.</p>
        <fieldset :disabled="locked">
          <label for="recipe-name">Recipe name</label>
          <input id="recipe-name" v-model="name" maxlength="200" required />
          <section v-for="direction in (['inputs', 'outputs'] as const)" :key="direction" class="production-direction">
            <h3>{{ direction === 'inputs' ? 'Planned ingredients or materials' : 'Planned outputs' }}</h3>
            <div v-for="(line, index) in (direction === 'inputs' ? inputs : outputs)" :key="line.key" class="production-line">
              <LocalProductionItemPicker :id="'recipe-item-' + line.key" :label="(direction === 'inputs' ? 'Ingredient ' : 'Output ') + (index + 1)"
                :inventory="inventory" v-model="line.itemId" :initial-label="line.label" :disabled="locked" @selected="selectLine(line, $event)" @expired="emit('expired')" />
              <LocalProductionQuantity v-if="candidate && line.itemId && line.basis" :id="'recipe-count-' + line.key" label="Quantity" :basis="line.basis" v-model="line.quantity" v-model:unit="line.unit" :disabled="locked" />
              <template v-else-if="!candidate">
                <label :for="'recipe-count-' + line.key">Quantity</label>
                <LocalNumberStepper :id="'recipe-count-' + line.key" v-model="line.quantity" label="quantity" :max="2147483647" :disabled="locked" />
              </template>
              <button type="button" class="small-action" @click="(direction === 'inputs' ? inputs : outputs).splice(index, 1)">Remove line</button>
            </div>
            <button type="button" class="small-action" :disabled="(direction === 'inputs' ? inputs : outputs).length >= 50" @click="addLine(direction)">+ Add {{ direction === 'inputs' ? 'ingredient' : 'output' }}</button>
          </section>
        </fieldset>
        <div class="local-form-actions">
          <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy">{{ busy ? 'Saving…' : pending ? 'Retry same save' : 'Save recipe' }}</button>
          <button type="button" class="small-action" :disabled="busy" @click="review">{{ pending || blocked ? 'Review saved recipes' : 'Cancel' }}</button>
        </div>
        <p v-if="pending || blocked" class="subtle">Review discards the in-memory retry key. Check the current recipe before creating another revision.</p>
      </form>
      <button v-else-if="editor && !loading" type="button" class="small-action" @click="review">Return to recipes</button>
      <template v-else-if="!editor && recipe && !loading">
        <button type="button" class="text-button" @click="go({ view: 'recipes' })">← All recipes</button>
        <div class="detail">
          <h2>{{ recipe.name }}</h2><p class="subtle">Revision {{ recipe.version }}{{ route.revision ? ' · Historical snapshot' : ' · Current' }}</p>
          <section v-for="direction in (['inputs', 'outputs'] as const)" :key="direction">
            <h3>{{ direction === 'inputs' ? 'Planned ingredients or materials' : 'Planned outputs' }}</h3>
            <ul class="results-list"><li v-for="row in recipe[direction]" :key="row.itemId"><span>{{ displayName(row.itemId) }}</span><strong>{{ stockQuantitySuffix(row.quantity) }}</strong></li></ul>
          </section>
          <button type="button" class="local-primary" @click="go({ view: 'events', operation: 'new', recipeId: recipe.id, revision: recipe.version })">Record production using revision {{ recipe.version }}</button>
          <button v-if="!route.revision" type="button" class="small-action" @click="go({ view: 'recipes', recipeId: recipe.id, operation: 'edit' })">Edit recipe</button>
          <button v-else type="button" class="small-action" @click="go({ view: 'recipes', recipeId: recipe.id })">Open current recipe</button>
        </div>
        <div v-if="history" class="detail">
          <h3>Revision history</h3>
          <ul class="results-list"><li v-for="row in history.data" :key="row.version">
            <button type="button" class="text-button" @click="go({ view: 'recipes', recipeId: row.id, revision: row.version })">Revision {{ row.version }} · {{ row.name }}</button>
          </li></ul>
          <LocalPageNav :meta="history.meta" label="Recipe revisions" @page="loadHistory" />
        </div>
      </template>
      <template v-else-if="!editor && !route.recipeId">
        <form class="local-form-actions production-search" aria-label="Search recipes" @submit.prevent="load(1)">
          <label for="recipe-query">Search recipes</label><input id="recipe-query" v-model="query" maxlength="200" />
          <button type="submit" class="small-action">Search</button>
          <button type="button" class="local-primary" @click="go({ view: 'recipes', operation: 'new' })">+ New recipe</button>
        </form>
        <template v-if="recipes && !loading">
          <p v-if="!recipes.data.length">No matching recipes.</p>
          <ul v-else class="results-list"><li v-for="row in recipes.data" :key="row.id">
            <button type="button" class="text-button" @click="go({ view: 'recipes', recipeId: row.id })">{{ row.name }}</button><span>Revision {{ row.version }}</span>
          </li></ul>
          <LocalPageNav :meta="recipes.meta" label="Recipes" @page="load" />
        </template>
      </template>
    </template>
    <template v-else>
      <template v-if="event && !loading">
        <button type="button" class="text-button" @click="go({ view: 'events' })">← All production</button>
        <div class="detail">
          <h2>Completed production</h2><p><DateText :value="event.occurredAt" /></p>
          <button v-if="event.recipe" type="button" class="small-action" @click="openEventRecipe">Open recipe revision {{ event.recipe.version }}</button>
          <p v-else>Ad hoc production</p>
          <h3>Actual inputs</h3>
          <div v-for="row in event.inputs" :key="row.placementId" class="production-line">
            <strong>{{ displayName(row.itemId) }}</strong><p>{{ quantityText(row.beforeQuantity) }} before · {{ quantityText(row.quantity) }} used · {{ quantityText(row.remainingQuantity) }} remaining at completion</p>
            <button v-if="row.lotId" type="button" class="small-action" @click="traceLot(row.lotId)">Trace ingredient batch</button>
          </div>
          <h3>Actual outputs</h3>
          <div v-for="row in event.outputs" :key="row.lotId" class="production-line">
            <strong>{{ displayName(row.itemId) }} {{ stockQuantitySuffix(row.quantity) }}</strong>
            <p>Batch {{ row.batchCode || 'No code' }} · Produced <DateText :value="row.producedOn" absolute /> · Expiry <DateText :value="row.expiresOn" absolute /></p>
            <p>Initial intended use: {{ row.purpose || 'Unassigned' }}</p>
          </div>
          <p class="subtle">These are historical quantities and batch facts, not current stock balances.</p>
        </div>
      </template>
      <template v-else-if="route.lotId && !loading && !error"><p>No recorded production event for this batch.</p><button type="button" class="small-action" @click="go({ view: 'events' })">Production history</button></template>
      <template v-else-if="events && !loading">
        <button type="button" class="local-primary" @click="go({ view: 'events', operation: 'new' })">+ Record production</button>
        <p v-if="!events.data.length">No completed production recorded.</p>
        <ul v-else class="results-list"><li v-for="row in events.data" :key="row.id">
          <button type="button" class="text-button" @click="go({ view: 'events', eventId: row.id })"><DateText :value="row.occurredAt" absolute /></button>
          <span>{{ row.recipe ? 'Recipe revision ' + row.recipe.version : 'Ad hoc production' }}</span>
        </li></ul>
        <LocalPageNav :meta="events.meta" label="Production history" @page="load" />
      </template>
    </template>
  </section>
</template>
