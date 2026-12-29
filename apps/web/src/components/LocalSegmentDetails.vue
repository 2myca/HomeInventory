<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory as V1 } from '../localApi'
import { isCandidate, isCounted, countedOne, quantityText, sameQuantity, type InventoryClient, type PackingMatch } from '../packingQuantity'
import { GroupChanged, countAmount, exactAnchor, initialMembers, moreMembers, checkCompleteMembers, validateExact,
  detailPatch, nonemptyChange, equalValue, valueOf, type Member, type Exact, type Change, type Value } from '../stockDetailGroups'
import BottomSheet from './ui/BottomSheet.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'

type Definition = V1['TypeDetailRecord']
type Field = { id: string; label: string; kind: V1['DetailKind']; unit?: string | null; options?: Definition['options']; archived?: boolean }
const props = defineProps<{ row: PackingMatch; inventory: InventoryClient; member?: Member; unit?: number; filtered?: boolean; segmentOnly?: boolean }>()
const emit = defineEmits<{ close: []; expired: []; completed: [changeIds: string[], message: string]; review: [] }>()
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const records = shallowRef<Exact[]>([])
const fields = shallowRef<Field[]>([])
const initial = shallowRef<Record<string, Value>>({})
const mixed = shallowRef<Set<string>>(new Set())
const draft = ref<Record<string, Value>>({})
const touched = ref<Set<string>>(new Set())
const count = ref('1')
const maximum = ref(1)
const measured = computed(() => !isCounted(props.row.placement.quantity))
const perUnit = computed(() => props.unit !== undefined)
const readonlyRows = shallowRef<{ label: string; value: string }[]>([])
let active = true
onBeforeUnmount(() => { active = false })
const changedElsewhere = (cause: unknown) => cause instanceof GroupChanged ||
  cause instanceof LocalApiError && [404, 409, 412].includes(cause.status)
function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) { emit('expired'); return true }
  return false
}
const builtins: Field[] = [{ id: 'purchasedOn', label: 'Purchased', kind: 'date' },
  { id: 'purchaseStore', label: 'Store', kind: 'short_text' }]
function readValue(row: Exact, id: string): Value {
  return id === 'purchasedOn' ? row.purchasedOn ?? null : id === 'purchaseStore' ? row.purchaseStore ?? null : valueOf(row, id)
}
const textValue = (id: string) => typeof draft.value[id] === 'string' ? String(draft.value[id]) : ''
function setValue(id: string, value: Value) {
  draft.value[id] = value
  touched.value.add(id)
}
function normalize(field: Field, value: Value): Value {
  if (typeof value !== 'string' || field.kind === 'choice_single') return value
  const text = value.trim()
  if (!text) return null
  if (field.kind === 'number' && /^-?(?:0|[1-9]\d{0,11})(?:\.\d{1,6})?$/.test(text)) {
    const result = text.includes('.') ? text.replace(/0+$/, '').replace(/\.$/, '') : text
    return result === '-0' ? '0' : result
  }
  return text
}
function validate(field: Field, value: Value) {
  if (value === null) return true
  if (field.kind === 'number') return typeof value === 'string' && /^-?(?:0|[1-9]\d{0,11})(?:\.\d{1,6})?$/.test(value)
  if (field.kind === 'date') return typeof value === 'string' && /^[1-9]\d{3}-\d{2}-\d{2}$/.test(value) &&
    !Number.isNaN(Date.parse(value)) && new Date(value).toISOString().slice(0, 10) === value
  if (field.kind === 'short_text') return typeof value === 'string' && !/[\r\n\x00]/.test(value) && value.length <= 200
  if (field.kind === 'long_text') return typeof value === 'string' && !value.includes('\x00') && value.length <= 2000
  if (field.kind === 'yes_no') return typeof value === 'boolean'
  const values = Array.isArray(value) ? value : [value]
  return values.length > 0 && values.every(key => field.options?.some(option => option.key === key))
}
const quantityValid = computed(() => measured.value || /^\d+$/.test(count.value) &&
  Number.isSafeInteger(Number(count.value)) && Number(count.value) >= 1 && Number(count.value) <= maximum.value)
const requested = computed<Change>(() => {
  const result: Change = {}
  const details: V1['SegmentDetailInput'][] = []
  for (const field of fields.value) {
    if (!touched.value.has(field.id)) continue
    const value = normalize(field, draft.value[field.id] ?? null)
    if (field.id === 'purchasedOn') result.purchasedOn = typeof value === 'string' ? value : null
    else if (field.id === 'purchaseStore') result.purchaseStore = typeof value === 'string' ? value : null
    else details.push({ definitionId: field.id, value })
  }
  if (details.length) result.details = details
  return result
})
const valid = computed(() => fields.value.every(field => !touched.value.has(field.id) ||
  validate(field, normalize(field, draft.value[field.id] ?? null))))
// Select the first N units in the same stable member order as the disclosure.
// Skip already-equal values per segment (but count its selected units).
const plan = computed(() => {
  if (!quantityValid.value) return []
  let left = Number(count.value)
  const result: { row: Exact; changes: Change; units?: number }[] = []
  for (const row of records.value) {
    const units = measured.value ? undefined : Math.min(left, countAmount(row.placement.quantity))
    if (units === 0) break
    if (units !== undefined) left -= units
    const changes = detailPatch(row, requested.value)
    if (Object.keys(changes).length) result.push({ row, changes, units })
  }
  return result
})
const canSave = computed(() => !loading.value && !saving.value && !error.value && valid.value && plan.value.length > 0)
const archivedValues = (id: string) => {
  const displays = [...new Set(records.value.map(row => row.details?.find(d => d.definitionId === id)?.display ?? 'Not recorded'))]
  return displays.length === 1 ? displays[0] : 'Mixed: ' + displays.join(' · ')
}
function choiceValue(id: string) {
  const v = draft.value[id]
  return v === true ? 'yes' : v === false ? 'no' : mixed.value.has(id) && !touched.value.has(id) ? 'mixed' : 'unset'
}
function singleChoiceOptions(field: Field) {
  return [{ value: '', label: 'Not recorded' }, ...(field.options ?? []).map(option => ({ value: option.key, label: option.label }))]
}
function toggleOption(id: string, key: string, checked: boolean) {
  const value = draft.value[id]
  const selected = new Set(Array.isArray(value) ? value : [])
  if (checked) selected.add(key)
  else selected.delete(key)
  setValue(id, selected.size ? [...selected].sort() : null)
}
function chosen(id: string, key: string) {
  const value = draft.value[id]
  return Array.isArray(value) && value.includes(key)
}
async function definitions() {
  const records: Definition[] = []
  for (let page = 1; ; page++) {
    const response = await props.inventory.typeDetails(props.row.item.id, { page, pageSize: 200 })
    if (!active) return []
    if (response.meta.page !== page || response.data.some(row => records.some(existing => existing.id === row.id)))
      throw new GroupChanged()
    records.push(...response.data)
    if (records.length === response.meta.totalCount) break
    if (!response.data.length || records.length > response.meta.totalCount) throw new GroupChanged()
  }
  return records.sort((a, b) => a.position - b.position || a.key.localeCompare(b.key))
}
async function readonlyValues(row: Exact) {
  const id = row.placement.id
  const { data: details } = await props.inventory.stockDetails(id)
  if (details.placementId !== id || details.itemId !== row.item.id || details.version !== row.placement.version ||
      !sameQuantity(details.quantity, row.placement.quantity) || details.purpose !== row.purpose) throw new GroupChanged()
  const values = { 'Serial number': '', 'Model number': '', 'Batch': details.lot?.batchCode ?? '',
    'Expiry': details.lot?.expiresOn ?? '', 'Purchase price': '', 'Warranty': '' }
  if (countedOne(row.placement.quantity) && !details.lot) {
    const [{ data: asset }, { data: purchase }] = await Promise.all([
      props.inventory.placementAsset(id), props.inventory.purchaseWarranty(id),
    ])
    if (asset.placementId !== id || purchase.placementId !== id || asset.version !== row.placement.version ||
        purchase.version !== row.placement.version || !sameQuantity(asset.quantity, row.placement.quantity) ||
        (asset.asset?.id ?? null) !== purchase.assetId || purchase.assetId !== details.assetId) throw new GroupChanged()
    values['Serial number'] = asset.asset?.serialNumber ?? ''
    values['Model number'] = asset.asset?.modelNumber ?? ''
    if (purchase.purchase?.amount != null) values['Purchase price'] = purchase.purchase.currency + ' ' + purchase.purchase.amount
    values.Warranty = [purchase.purchase?.warrantyDuration != null ? purchase.purchase.warrantyDuration + ' ' + purchase.purchase.warrantyUnit : '',
      purchase.purchase?.estimatedManufacturerExpiry ? 'Est. ' + purchase.purchase.estimatedManufacturerExpiry : '',
      purchase.policy?.name, purchase.estimatedExtendedExpiry ? 'Est. ' + purchase.estimatedExtendedExpiry : ''].filter(Boolean).join(' · ')
  }
  return values
}
async function load() {
  loading.value = true
  error.value = ''
  try {
    const exact = await exactAnchor(props.row, props.inventory)
    if (!active) return
    let members: Member[]
    if (props.member) members = [props.member]
    else if (props.segmentOnly) members = [{ placementId: exact.placement.id, quantity: exact.placement.quantity, purpose: exact.purpose ?? null, version: exact.placement.version }]
    else {
      members = initialMembers(exact)
      const total = exact.displayGroup!.memberCount
      while (members.length < total) {
        members = await moreMembers(props.row, props.inventory, members, total)
        if (!active) return
      }
      checkCompleteMembers(props.row, members)
    }
    const rows: Exact[] = []
    const allReadonly: Awaited<ReturnType<typeof readonlyValues>>[] = []
    for (const member of members) {
      const row = member.placementId === exact.placement.id ? exact : (await props.inventory.placementInformation(member.placementId)).data
      if (!active) return
      validateExact(row, props.row, member, props.inventory)
      rows.push(row)
      allReadonly.push(await readonlyValues(row))
      if (!active) return
    }
    const defs = await definitions()
    if (!active) return
    // A concurrent archive/restore or different definition set must be reviewed.
    for (const row of rows) for (const value of row.details ?? []) {
      const def = defs.find(d => d.id === value.definitionId)
      if (!def || def.kind !== value.kind || def.archived !== value.archived) throw new GroupChanged()
    }
    fields.value = [...defs.filter(def => !def.archived || rows.some(row => valueOf(row, def.id) !== null)), ...builtins]
    if (!rows.length) throw new GroupChanged()
    const first = rows[0]!
    const values: Record<string, Value> = {}
    const different = new Set<string>()
    for (const field of fields.value) {
      const value = readValue(first, field.id)
      if (rows.every(row => equalValue(readValue(row, field.id), value))) values[field.id] = value
      else { values[field.id] = null; different.add(field.id) }
    }
    initial.value = values
    draft.value = { ...values }
    mixed.value = different
    touched.value = new Set()
    readonlyRows.value = Object.entries(allReadonly[0]!).map(([label, value]) => ({
      label, value: allReadonly.every(row => Object.entries(row).find(([key]) => key === label)?.[1] === value)
        ? value || 'Not recorded' : 'Mixed',
    }))
    maximum.value = measured.value || perUnit.value ? 1 : rows.reduce((sum, row) => sum + countAmount(row.placement.quantity), 0)
    if (!Number.isSafeInteger(maximum.value)) throw new Error('Count outside range')
    count.value = String(maximum.value)
    records.value = rows
  } catch (cause) {
    if (active && !expired(cause)) {
      if (changedElsewhere(cause)) emit('review')
      else error.value = 'Details unavailable.'
    }
  } finally { if (active) loading.value = false }
}
async function save() {
  if (!canSave.value) return
  saving.value = true
  const ids: string[] = []
  try {
    // Each segment is independently versioned. No client-side rollback or
    // blind retry on a partial/uncertain result; reload and offer receipt Undo.
    for (const { row, changes, units } of plan.value) {
      if (!active) return
      const key = newActionKey()
      const partial = units !== undefined && units < countAmount(row.placement.quantity)
      const result = isCandidate(props.inventory)
        ? await props.inventory.setSegmentDetails(row.placement.id, { ...nonemptyChange(changes),
          ...(partial ? { quantity: { unit: 'count', amount: String(units) } } : {}) }, row.placement.version, key)
        : await props.inventory.setSegmentDetails(row.placement.id, { ...nonemptyChange(changes),
          ...(partial ? { quantity: units } : {}) }, row.placement.version, key)
      if (!active) return
      const receipt = result.data
      const source = receipt.source
      const created = receipt.created
      const quantity = row.placement.quantity
      if (source.placementId !== row.placement.id || source.version <= row.placement.version ||
          !receipt.changeId || ids.includes(receipt.changeId) ||
          (partial ? !created || created.placementId === source.placementId || created.version < 1 ||
            !isCounted(source.quantity) || !isCounted(created.quantity) ||
            countAmount(created.quantity) !== units ||
            countAmount(source.quantity) !== countAmount(quantity) - (units ?? 0)
            : created !== null || !sameQuantity(source.quantity, quantity)))
        throw new Error('Unexpected receipt')
      ids.push(result.data.changeId)
    }
    emit('completed', ids, 'Details saved')
  } catch (cause) {
    if (!active || expired(cause)) return
    const message = changedElsewhere(cause) ? 'Changed elsewhere. Reloaded.' : 'Save not confirmed. Reloaded.'
    emit('completed', ids, ids.length ? 'Some details saved. ' + message : message)
  } finally { if (active) saving.value = false }
}
onMounted(load)
</script>
<template>
  <BottomSheet open title="Edit details" :close-blocked="saving" @close="emit('close')">
    <p class="segment-title"><strong>{{ row.displayGroup?.label || row.item.name }}</strong><span v-if="unit"> · Unit {{ unit }}</span></p>
    <p v-if="loading" role="status">Loading details…</p>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load">Retry</button></p>
    <form v-if="records.length && !loading && !error" class="local-container-form segment-detail-form" @submit.prevent="save">
      <p v-if="filtered && !member && !segmentOnly" class="subtle">Whole group, not just filter matches.</p>
      <template v-if="!measured && !perUnit && maximum > 1">
        <label for="apply-detail-count">Apply to how many?</label>
        <LocalNumberStepper id="apply-detail-count" v-model="count" label="quantity" :max="maximum" :disabled="saving" />
        <p class="subtle">{{ count === String(maximum) ? 'All ' + maximum + ' units' : 'First ' + count + ' of ' + maximum + ' units in group order' }}</p>
      </template>
      <p v-else-if="measured" class="subtle">Whole row · {{ quantityText(member?.quantity ?? (segmentOnly ? row.placement.quantity : row.displayGroup?.quantity ?? row.placement.quantity), true) }}</p>
      <div v-for="field in fields" :key="field.id" class="segment-field">
        <component :is="field.archived || field.kind === 'yes_no' || field.kind === 'choice_multi' || (field.kind === 'choice_single' && (field.options?.length ?? 0) <= 5) ? 'span' : 'label'" :for="field.archived || field.kind === 'yes_no' || field.kind === 'choice_multi' || (field.kind === 'choice_single' && (field.options?.length ?? 0) <= 5) ? undefined : 'segment-' + field.id" class="segment-field-label">{{ field.label }}<span v-if="field.unit"> ({{ field.unit }})</span><span v-if="field.archived"> · Archived</span></component>
        <p v-if="field.archived" :id="'segment-' + field.id" class="segment-recorded">{{ touched.has(field.id) ? 'Not recorded' : archivedValues(field.id) }}</p>
        <template v-else>
          <p v-if="mixed.has(field.id) && !touched.has(field.id)" class="subtle">Mixed values · unchanged until edited</p>
          <textarea v-if="field.kind === 'long_text'" :id="'segment-' + field.id" :value="textValue(field.id)" maxlength="2000" rows="3" :disabled="saving"
            @input="setValue(field.id, ($event.target as HTMLTextAreaElement).value || null)" />
          <LocalChoiceButtons v-else-if="field.kind === 'yes_no'" :id="'segment-' + field.id" :label="field.label" :model-value="choiceValue(field.id)"
            :options="[{ value: 'yes', label: 'Yes' }, { value: 'no', label: 'No' }, { value: 'unset', label: 'Not recorded' }]" :disabled="saving"
            @update:model-value="setValue(field.id, $event === 'unset' ? null : $event === 'yes')" />
          <div v-else-if="field.kind === 'choice_multi'" :id="'segment-' + field.id" class="segment-options" role="group" :aria-label="field.label">
            <label v-for="option in field.options" :key="option.key"><input type="checkbox" :checked="chosen(field.id, option.key)" :disabled="saving"
              @change="toggleOption(field.id, option.key, ($event.target as HTMLInputElement).checked)" /> {{ option.label }}</label>
          </div>
          <LocalChoiceButtons v-else-if="field.kind === 'choice_single' && (field.options?.length ?? 0) <= 5" :id="'segment-' + field.id"
            :label="field.label" :model-value="textValue(field.id) || (mixed.has(field.id) && !touched.has(field.id) ? '!mixed' : '')"
            :options="singleChoiceOptions(field)" :disabled="saving" @update:model-value="setValue(field.id, $event || null)" />
          <select v-else-if="field.kind === 'choice_single'" :id="'segment-' + field.id" :value="textValue(field.id)" :disabled="saving"
            @change="setValue(field.id, ($event.target as HTMLSelectElement).value || null)">
            <option value="">Not recorded</option><option v-for="option in field.options" :key="option.key" :value="option.key">{{ option.label }}</option>
          </select>
          <input v-else :id="'segment-' + field.id" :value="textValue(field.id)" :type="field.kind === 'date' ? 'date' : 'text'"
            :inputmode="field.kind === 'number' ? 'decimal' : undefined" :maxlength="field.kind === 'short_text' ? 200 : undefined"
            :min="field.kind === 'date' ? '1000-01-01' : undefined" :max="field.kind === 'date' ? '9999-12-31' : undefined"
            :disabled="saving" @input="setValue(field.id, ($event.target as HTMLInputElement).value || null)" />
        </template>
        <div class="segment-field-actions">
          <button v-if="(initial[field.id] !== null || mixed.has(field.id) || draft[field.id] != null) && !(touched.has(field.id) && draft[field.id] === null)"
            type="button" class="small-action" :aria-label="'Clear, ' + field.label" :disabled="saving" @click="setValue(field.id, null)">Clear</button>
          <button v-if="touched.has(field.id)" type="button" class="small-action" :aria-label="'Reset, ' + field.label" :disabled="saving"
            @click="draft[field.id] = initial[field.id] ?? null; touched.delete(field.id)">Reset</button>
        </div>
      </div>
      <h3>Record-only details</h3>
      <dl class="segment-readonly"><template v-for="entry in readonlyRows" :key="entry.label"><dt>{{ entry.label }}</dt><dd>{{ entry.value }}</dd></template></dl>
      <p v-if="!valid || !quantityValid" role="status">Check the entered values.</p>
      <div class="local-form-actions">
        <button type="button" class="small-action" :disabled="saving" @click="emit('close')">Cancel</button>
        <button type="submit" class="local-primary" :disabled="!canSave">Save</button>
      </div>
    </form>
  </BottomSheet>
</template>
<style scoped>
.segment-title { overflow-wrap: anywhere; margin: 0 0 12px; }
.segment-field { display: grid; gap: 6px; min-width: 0; }
.segment-field-label { font-weight: 600; }
.segment-field p { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.segment-field-actions { display: flex; gap: 6px; }
.segment-field-actions:empty { display: none; }
.segment-field-actions button { min-height: 44px; }
.segment-options { display: flex; flex-wrap: wrap; gap: 8px; }
.segment-options label { display: flex; align-items: center; gap: 8px; min-height: 44px; padding: 4px 8px; border: 1px solid var(--color-border); border-radius: var(--radius-sm); }
.segment-options input { width: auto; min-width: 20px; }
.segment-readonly { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 8px; margin: 0; }
.segment-readonly dd { margin: 0; overflow-wrap: anywhere; }
.segment-detail-form h3 { margin-bottom: 0; }
</style>
