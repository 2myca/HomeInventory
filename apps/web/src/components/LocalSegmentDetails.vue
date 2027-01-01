<script setup lang="ts">
import SelectField from './ui/SelectField.vue'
import SuggestField from './ui/SuggestField.vue'
import { useStoreSuggestions } from '../stores/storeSuggestions'
import { durationText, detailUnitText } from '../unitText'
import DateText from './ui/DateText.vue'
import { computed, nextTick, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory as V1 } from '../localApi'
import type { LocalInventory as V2 } from '../generated/candidate-local-api'
import { isCandidate, isCounted, countedOne, quantityText, sameQuantity, type InventoryClient, type PackingMatch } from '../packingQuantity'
import { displayGroupLabel, GroupChanged, countAmount, exactAnchor, validateExact,
  detailPatch, nonemptyChange, equalValue, valueOf, type Member, type Exact, type Change, type Value } from '../stockDetailGroups'
import BottomSheet from './ui/BottomSheet.vue'
import LocalNumberStepper from './LocalNumberStepper.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'

type GroupRead = V1['GroupDetails'] | V2['GroupDetails']
type Definition = V1['TypeDetailRecord']
type Field = { id: string; label: string; kind: V1['DetailKind']; unit?: string | null; options?: Definition['options']; archived?: boolean }
const props = defineProps<{ row: PackingMatch; inventory: InventoryClient; member?: Member; unit?: number; filtered?: boolean; segmentOnly?: boolean }>()
const emit = defineEmits<{ close: []; expired: []; completed: [changeId: string | null, message: string]; review: []; reloaded: [] }>()
const storeSuggestions = useStoreSuggestions()
const suggestStores = computed(() => {
  const inventory = props.inventory
  return (query: string, signal: AbortSignal) => storeSuggestions.suggest(inventory, query, signal)
})
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const record = shallowRef<Exact | null>(null)
const groupRead = shallowRef<GroupRead | null>(null)
const groupMode = computed(() => !props.member && !props.segmentOnly)
const loaded = computed(() => record.value !== null || groupRead.value !== null)
const notice = ref('')
const noticeElement = ref<HTMLElement | null>(null)
const limit = ref(false)
const groupLimitMessage = 'Too many rows to edit together. Expand the group to edit units.'
const archivedDisplays = shallowRef<Record<string, string>>({})
const fields = shallowRef<Field[]>([])
const initial = shallowRef<Record<string, Value>>({})
const mixed = shallowRef<Set<string>>(new Set())
const draft = ref<Record<string, Value>>({})
const touched = ref<Set<string>>(new Set())
const count = ref('1')
const maximum = ref(1)
const measured = computed(() => !isCounted(props.row.placement.quantity))
const perUnit = computed(() => props.unit !== undefined)
const mixedPlaceholder = (id: string) => mixed.value.has(id) && !touched.value.has(id) ? 'Mixed' : undefined
type ReadonlyPart = string | { date: string; prefix?: string }
const readonlyRows = shallowRef<{ label: string; parts: ReadonlyPart[] }[]>([])
function datePart(value?: string | null, prefix?: string): ReadonlyPart | null {
  return value ? { date: value, prefix } : null
}
function parts(...values: (ReadonlyPart | null | undefined)[]): ReadonlyPart[] {
  return values.filter((value): value is ReadonlyPart => !!value)
}
function recorded(value: ReadonlyPart[] | null | undefined): ReadonlyPart[] {
  return value?.length ? value : ['Not recorded']
}
let active = true
onBeforeUnmount(() => { active = false })
const changedElsewhere = (cause: unknown) => cause instanceof GroupChanged ||
  cause instanceof LocalApiError && [404, 409, 412].includes(cause.status)
function conflictReason(cause: unknown) {
  return cause instanceof LocalApiError && cause.status === 409 && cause.problem && 'reason' in cause.problem
    ? cause.problem.reason : undefined
}
async function announce(message: string) {
  notice.value = message
  await nextTick()
  if (active) noticeElement.value?.focus()
}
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
  Number.isSafeInteger(Number(count.value)) && Number(count.value) >= 1 && Number(count.value) <= maximum.value &&
  (Number(count.value) === maximum.value || Number(count.value) <= 2147483647))
const requested = computed<Change>(() => {
  const result: Change = {}
  const details: V1['SegmentDetailInput'][] = []
  for (const field of fields.value) {
    if (!touched.value.has(field.id)) continue
    const value = normalize(field, draft.value[field.id] ?? null)
    if (!mixed.value.has(field.id) && equalValue(value, initial.value[field.id] ?? null)) continue
    if (field.id === 'purchasedOn') result.purchasedOn = typeof value === 'string' ? value : null
    else if (field.id === 'purchaseStore') result.purchaseStore = typeof value === 'string' ? value : null
    else details.push({ definitionId: field.id, value })
  }
  if (details.length) result.details = details
  return result
})
const valid = computed(() => fields.value.every(field => !touched.value.has(field.id) ||
  validate(field, normalize(field, draft.value[field.id] ?? null))))
const canSave = computed(() => loaded.value && !loading.value && !saving.value && !error.value &&
  valid.value && quantityValid.value && Object.keys(requested.value).length > 0)
const archivedValues = (id: string) => archivedDisplays.value[id] ?? 'Not recorded'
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
  const values: Record<string, ReadonlyPart[]> = { 'Serial number': [], 'Model number': [], 'Batch': parts(details.lot?.batchCode),
    'Expiry': parts(datePart(details.lot?.expiresOn)), 'Purchase price': [], 'Warranty': [] }
  if (countedOne(row.placement.quantity) && !details.lot) {
    const [{ data: asset }, { data: purchase }] = await Promise.all([
      props.inventory.placementAsset(id), props.inventory.purchaseWarranty(id),
    ])
    if (asset.placementId !== id || purchase.placementId !== id || asset.version !== row.placement.version ||
        purchase.version !== row.placement.version || !sameQuantity(asset.quantity, row.placement.quantity) ||
        (asset.asset?.id ?? null) !== purchase.assetId || purchase.assetId !== details.assetId) throw new GroupChanged()
    values['Serial number'] = parts(asset.asset?.serialNumber)
    values['Model number'] = parts(asset.asset?.modelNumber)
    if (purchase.purchase?.amount != null) values['Purchase price'] = [purchase.purchase.currency + ' ' + purchase.purchase.amount]
    values.Warranty = parts(purchase.purchase?.warrantyDuration != null ? durationText(purchase.purchase.warrantyDuration, purchase.purchase.warrantyUnit) : '',
      datePart(purchase.purchase?.estimatedManufacturerExpiry, 'Est. '),
      purchase.policy?.name, datePart(purchase.estimatedExtendedExpiry, 'Est. '))
  }
  return values
}
function setGroupRead(data: GroupRead) {
  if (data.placementId !== props.row.placement.id || data.itemId !== props.row.item.id ||
      props.row.placement.groupId !== props.inventory.groupId || props.row.item.groupId !== props.inventory.groupId ||
      !/^[0-9a-f]{64}$/.test(data.token) || data.memberCount < 1 || data.memberCount > 200 ||
      !Number.isInteger(data.memberCount) ||
      (typeof data.quantity === 'number' ? isCandidate(props.inventory)
        : !isCandidate(props.inventory) || typeof props.row.placement.quantity === 'number' ||
          data.quantity.unit !== props.row.placement.quantity.unit || !/[1-9]/.test(data.quantity.amount))) throw new GroupChanged()
  quantityText(data.quantity, true)
  maximum.value = measured.value ? 1 : countAmount(data.quantity)
  if (maximum.value < 1) throw new GroupChanged()
  fields.value = [...data.details.map(detail => detail.definition), ...builtins]
  const values: Record<string, Value> = {}
  const different = new Set<string>()
  const archived: Record<string, string> = {}
  for (const detail of data.details) {
    const id = detail.definition.id
    values[id] = detail.mixed ? null : detail.value
    if (detail.mixed) different.add(id)
    if (detail.definition.archived) archived[id] = detail.mixed ? 'Mixed' : detailUnitText({ ...detail.definition, value: detail.value, display: detail.display ?? 'Not recorded' })
  }
  for (const field of builtins) {
    const value = field.id === 'purchasedOn' ? data.purchasedOn : data.purchaseStore
    values[field.id] = value.mixed ? null : value.value
    if (value.mixed) different.add(field.id)
  }
  initial.value = values
  mixed.value = different
  archivedDisplays.value = archived
  const records = data.records
  const readOnlyFields = [
    ['Serial number', 'serialNumber', parts(records?.asset?.serialNumber)],
    ['Model number', 'modelNumber', parts(records?.asset?.modelNumber)],
    ['Batch', 'batchCode', parts(records?.lot?.batchCode)],
    ['Expiry', 'expiresOn', parts(datePart(records?.lot?.expiresOn))],
    ['Purchase price', 'purchase', parts(records?.purchase?.amount != null ? records.purchase.currency + ' ' + records.purchase.amount : null)],
    ['Warranty', 'warranty', records ? parts(records.purchase?.warrantyDuration != null ? durationText(records.purchase.warrantyDuration, records.purchase.warrantyUnit) : '',
      datePart(records.purchase?.estimatedManufacturerExpiry, 'Est. '),
      records.policy?.name, datePart(records.estimatedExtendedExpiry, 'Est. ')) : null],
  ] as const
  readonlyRows.value = readOnlyFields.map(([label, key, value]) => ({
    label, parts: records ? recorded(value) : ['On ' + data.recordCounts[key] + ' of ' + data.memberCount],
  }))
  groupRead.value = data
}
async function load(preserve = false) {
  const previousFields = fields.value
  const previousDraft = { ...draft.value }
  const previousTouched = new Set(touched.value)
  const previousCount = count.value
  const wasAll = previousCount === String(maximum.value)
  loading.value = true
  error.value = ''
  limit.value = false
  notice.value = ''
  try {
    if (groupMode.value) {
      const { data } = await props.inventory.groupDetails(props.row.placement.id)
      if (!active) return
      setGroupRead(data)
    } else {
      await loadSegment()
      if (!active) return
    }
    draft.value = { ...initial.value }
    touched.value = new Set()
    count.value = String(maximum.value)
    if (preserve) {
      for (const field of fields.value) {
        if (!previousTouched.has(field.id) || !previousFields.some(old => old.id === field.id && old.kind === field.kind)) continue
        const value = previousDraft[field.id] ?? null
        // A newly archived field is clear-only. Do not resubmit its old non-null edit.
        if (field.archived && value !== null) continue
        draft.value[field.id] = value
        touched.value.add(field.id)
      }
      if (!wasAll && maximum.value > 1) count.value = previousCount
    }
  } catch (cause) {
    if (active && !expired(cause)) {
      if (groupMode.value && conflictReason(cause) === 'group_limit') {
        limit.value = true
        error.value = groupLimitMessage
      } else if (changedElsewhere(cause)) emit('review')
      else error.value = 'Details unavailable.'
    }
  } finally { if (active) loading.value = false }
}
async function loadSegment() {
  const exact = await exactAnchor(props.row, props.inventory)
  if (!active) return
  const member = props.member ?? { placementId: exact.placement.id, quantity: exact.placement.quantity,
    purpose: exact.purpose ?? null, version: exact.placement.version }
  const row = member.placementId === exact.placement.id ? exact : (await props.inventory.placementInformation(member.placementId)).data
  if (!active) return
  validateExact(row, props.row, member, props.inventory)
  const readOnly = await readonlyValues(row)
  if (!active) return
  const defs = await definitions()
  if (!active) return
  for (const value of row.details ?? []) {
    const def = defs.find(d => d.id === value.definitionId)
    if (!def || def.kind !== value.kind || def.archived !== value.archived) throw new GroupChanged()
  }
  fields.value = [...defs.filter(def => !def.archived || valueOf(row, def.id) !== null), ...builtins]
  initial.value = Object.fromEntries(fields.value.map(field => [field.id, readValue(row, field.id)]))
  mixed.value = new Set()
  archivedDisplays.value = Object.fromEntries((row.details ?? []).map(detail => [detail.definitionId, detailUnitText(detail)]))
  readonlyRows.value = Object.entries(readOnly).map(([label, value]) => ({ label, parts: recorded(value) }))
  maximum.value = measured.value || perUnit.value ? 1 : countAmount(row.placement.quantity)
  record.value = row
}
async function saveSegment(row: Exact, key: string) {
  const changes = nonemptyChange(detailPatch(row, requested.value))
  const units = measured.value ? undefined : Number(count.value)
  const partial = units !== undefined && units < countAmount(row.placement.quantity)
  const result = isCandidate(props.inventory)
    ? await props.inventory.setSegmentDetails(row.placement.id, { ...changes,
      ...(partial ? { quantity: { unit: 'count', amount: String(units) } } : {}) }, row.placement.version, key)
    : await props.inventory.setSegmentDetails(row.placement.id, { ...changes,
      ...(partial ? { quantity: units } : {}) }, row.placement.version, key)
  const receipt = result.data
  const source = receipt.source
  const created = receipt.created
  const quantity = row.placement.quantity
  if (source.placementId !== row.placement.id || source.version <= row.placement.version || !receipt.changeId ||
      (partial ? !created || created.placementId === source.placementId || created.version < 1 ||
        !isCounted(source.quantity) || !isCounted(created.quantity) ||
        countAmount(created.quantity) !== units ||
        countAmount(source.quantity) !== countAmount(quantity) - (units ?? 0)
        : created !== null || !sameQuantity(source.quantity, quantity))) throw new Error('Unexpected receipt')
  return receipt.changeId
}
async function saveGroup(data: GroupRead, key: string) {
  const changes = nonemptyChange(requested.value)
  const partial = !measured.value && Number(count.value) < maximum.value
  const result = isCandidate(props.inventory)
    ? await props.inventory.setGroupDetails(data.placementId, { ...changes,
      ...(partial ? { quantity: { unit: 'count', amount: String(Number(count.value)) } } : {}) }, data.token, key)
    : await props.inventory.setGroupDetails(data.placementId, { ...changes,
      ...(partial ? { quantity: Number(count.value) } : {}) }, data.token, key)
  const receipt = result.data
  if (!receipt.changeId || !receipt.changes.length || receipt.changes.length > data.memberCount ||
      new Set(receipt.changes.map(change => change.source.placementId)).size !== receipt.changes.length ||
      receipt.changes.filter(change => change.created !== null).length > (partial ? 1 : 0))
    throw new Error('Unexpected receipt')
  return receipt.changeId
}
async function save() {
  if (!canSave.value) return
  saving.value = true
  notice.value = ''
  try {
    const key = newActionKey()
    const changeId = groupRead.value ? await saveGroup(groupRead.value, key) : await saveSegment(record.value!, key)
    if (active) emit('completed', changeId, 'Details saved')
  } catch (cause) {
    if (!active || expired(cause)) return
    if (groupMode.value) {
      if (cause instanceof LocalApiError && cause.status === 412) {
        emit('reloaded')
        await load(true)
        if (active && !error.value && loaded.value) await announce('Changed elsewhere. Reloaded.')
        return
      }
      const reason = conflictReason(cause)
      if (reason === 'no_change') { await announce('Nothing to change.'); return }
      if (reason === 'measured_whole_only') { await announce('Measured stock can only be changed as a whole.'); return }
      if (reason === 'detail_archived') {
        emit('reloaded')
        await load(true)
        if (active && !error.value && loaded.value) await announce('An archived detail takes no new values.')
        return
      }
      if (reason === 'group_limit') {
        emit('reloaded')
        limit.value = true
        error.value = groupLimitMessage
        return
      }
    }
    // An uncertain result is never retried; the parent reloads stock before
    // another edit and offers Undo only for a confirmed receipt.
    emit('completed', null, changedElsewhere(cause) ? 'Changed elsewhere. Reloaded.' : 'Save not confirmed. Reloaded.')
  } finally { if (active) saving.value = false }
}
onMounted(() => load())
</script>
<template>
  <BottomSheet open title="Edit details" :close-blocked="saving" @close="emit('close')">
    <p class="segment-title"><strong>{{ groupMode ? row.item.name : displayGroupLabel(row) }}</strong><span v-if="unit"> · Unit {{ unit }}</span></p>
    <p v-if="loading" role="status">Loading details…</p>
    <p v-if="error" role="alert">{{ error }} <button v-if="!limit" type="button" class="small-action" @click="load(true)">Retry</button></p>
    <p v-if="notice" ref="noticeElement" tabindex="-1" role="status">{{ notice }}</p>
    <form v-if="loaded && !loading && !error" class="local-container-form segment-detail-form" @submit.prevent="save">
      <p v-if="filtered && !member && !segmentOnly" class="subtle">Whole group, not just filter matches.</p>
      <template v-if="!measured && !perUnit && maximum > 1">
        <label for="apply-detail-count">Apply to how many?</label>
        <LocalNumberStepper id="apply-detail-count" v-model="count" label="quantity" :max="maximum" :disabled="saving" />
        <p class="subtle">{{ Number(count) === maximum ? 'All ' + maximum + ' units' : 'First ' + count + ' of ' + maximum + ' units in group order' }}</p>
      </template>
      <p v-else-if="measured" class="subtle">Whole row · {{ quantityText(groupRead?.quantity ?? member?.quantity ?? row.placement.quantity, true) }}</p>
      <div v-for="field in fields" :key="field.id" class="segment-field">
        <component :is="field.archived || field.kind === 'yes_no' || field.kind === 'choice_multi' || (field.kind === 'choice_single' && (field.options?.length ?? 0) <= 5) ? 'span' : 'label'" :for="field.archived || field.kind === 'yes_no' || field.kind === 'choice_multi' || (field.kind === 'choice_single' && (field.options?.length ?? 0) <= 5) ? undefined : 'segment-' + field.id" class="segment-field-label">{{ field.label }}<span v-if="field.unit"> ({{ field.unit }})</span><span v-if="field.archived"> · Archived</span></component>
        <p v-if="field.archived" :id="'segment-' + field.id" class="segment-recorded">{{ touched.has(field.id) ? 'Not recorded' : archivedValues(field.id) }}</p>
        <template v-else>
          <p v-if="field.kind === 'date' && mixed.has(field.id)" :id="'segment-format-' + field.id" class="subtle">YYYY-MM-DD</p>
          <p v-if="mixedPlaceholder(field.id) && ['yes_no', 'choice_multi', 'choice_single'].includes(field.kind)" class="subtle">Mixed</p>
          <textarea v-if="field.kind === 'long_text'" :id="'segment-' + field.id" :value="textValue(field.id)" :placeholder="mixedPlaceholder(field.id)" maxlength="2000" rows="3" :disabled="saving"
            @input="setValue(field.id, ($event.target as HTMLTextAreaElement).value || null)" />
          <LocalChoiceButtons v-else-if="field.kind === 'yes_no'" :id="'segment-' + field.id" :label="field.label + (mixedPlaceholder(field.id) ? ' — Mixed' : '')" :model-value="choiceValue(field.id)"
            :options="[{ value: 'yes', label: 'Yes' }, { value: 'no', label: 'No' }, { value: 'unset', label: 'Not recorded' }]" :disabled="saving"
            @update:model-value="setValue(field.id, $event === 'unset' ? null : $event === 'yes')" />
          <div v-else-if="field.kind === 'choice_multi'" :id="'segment-' + field.id" class="segment-options" role="group" :aria-label="field.label + (mixedPlaceholder(field.id) ? ' — Mixed' : '')">
            <label v-for="option in field.options" :key="option.key"><input type="checkbox" :checked="chosen(field.id, option.key)" :disabled="saving"
              @change="toggleOption(field.id, option.key, ($event.target as HTMLInputElement).checked)" /> {{ option.label }}</label>
          </div>
          <LocalChoiceButtons v-else-if="field.kind === 'choice_single' && (field.options?.length ?? 0) <= 5" :id="'segment-' + field.id"
            :label="field.label + (mixedPlaceholder(field.id) ? ' — Mixed' : '')" :model-value="textValue(field.id) || (mixed.has(field.id) && !touched.has(field.id) ? '!mixed' : '')"
            :options="singleChoiceOptions(field)" :disabled="saving" @update:model-value="setValue(field.id, $event || null)" />
          <SelectField v-else-if="field.kind === 'choice_single'" :id="'segment-' + field.id" :value="mixedPlaceholder(field.id) ? '!mixed' : textValue(field.id)" :disabled="saving"
            @change="setValue(field.id, ($event.target as HTMLSelectElement).value || null)">
            <option v-if="mixedPlaceholder(field.id)" value="!mixed" disabled>Mixed</option><option value="">Not recorded</option><option v-for="option in field.options" :key="option.key" :value="option.key">{{ option.label }}</option>
          </SelectField>
          <SuggestField v-else-if="field.id === 'purchaseStore'" :id="'segment-' + field.id" :model-value="textValue(field.id)"
            :suggest="suggestStores" :placeholder="mixedPlaceholder(field.id)" maxlength="200" :disabled="saving"
            @update:model-value="setValue(field.id, $event || null)" />
          <input v-else :id="'segment-' + field.id" :value="textValue(field.id)" :type="field.kind === 'date' && !mixed.has(field.id) ? 'date' : 'text'" :placeholder="mixedPlaceholder(field.id)"
            :aria-describedby="field.kind === 'date' && mixed.has(field.id) ? 'segment-format-' + field.id : undefined"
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
      <dl class="segment-readonly"><template v-for="entry in readonlyRows" :key="entry.label"><dt>{{ entry.label }}</dt><dd><template v-for="(part, index) in entry.parts" :key="index"><template v-if="index"> · </template><template v-if="typeof part === 'string'">{{ part }}</template><template v-else>{{ part.prefix }}<DateText :value="part.date" absolute /></template></template></dd></template></dl>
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
