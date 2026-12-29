<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import type { InventoryClient } from '../packingQuantity'
import BottomSheet from './ui/BottomSheet.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'

type Detail = LocalInventory['TypeDetailRecord']
type Kind = LocalInventory['DetailKind']
type Option = LocalInventory['TypeDetailOption']
type Update = LocalInventory['UpdateTypeDetail']
const props = defineProps<{
  itemId: string
  inventory: Pick<InventoryClient, 'typeDetails' | 'createTypeDetail' | 'updateTypeDetail'>
  disabled?: boolean
}>()
const emit = defineEmits<{ changed: []; expired: []; working: [boolean] }>()
const kinds: readonly { value: Kind; label: string }[] = [
  { value: 'short_text', label: 'Short text' }, { value: 'long_text', label: 'Long text' },
  { value: 'number', label: 'Number' }, { value: 'choice_single', label: 'Choice (one)' },
  { value: 'choice_multi', label: 'Choice (several)' }, { value: 'date', label: 'Date' },
  { value: 'yes_no', label: 'Yes/No' },
]
const kindLabel = (kind: Kind) => kinds.find(entry => entry.value === kind)?.label ?? kind
const records = shallowRef<Detail[] | null>(null)
const activeDetails = computed(() => (records.value ?? []).filter(row => !row.archived))
const archivedDetails = computed(() => (records.value ?? []).filter(row => row.archived))
const maximum = computed(() => activeDetails.value.length >= 20)
const busy = ref(false)
const section = ref<HTMLElement | null>(null)
let opener: HTMLElement | null = null
function rememberFocus() {
  opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
}
async function restoreFocus() {
  const label = opener?.getAttribute('aria-label')
  const row = opener?.closest('[data-type-row]')?.getAttribute('data-type-row')
  await nextTick()
  if (!active || !section.value) return
  const buttons = [...section.value.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')]
  const matching = buttons.find(button => label && button.getAttribute('aria-label') === label &&
    button.closest('[data-type-row]')?.getAttribute('data-type-row') === row)
  const sameRow = row && buttons.find(button => button.closest('[data-type-row]')?.getAttribute('data-type-row') === row)
  const add = buttons.find(button => button.textContent?.trim() === 'Add')
  if (opener?.isConnected && !opener.matches(':disabled')) opener.focus()
  else (matching || sameRow || add || section.value).focus()
  opener = null
}
const status = ref('')
const error = ref('')
const sheetError = ref('')
const open = ref(false)
const original = shallowRef<Detail | null>(null)
const name = ref('')
const kind = ref<Kind>('short_text')
const unit = ref('')
const splits = ref(false)
const options = ref<Option[]>([])
const choice = computed(() => kind.value === 'choice_single' || kind.value === 'choice_multi')
const removedOption = computed(() => original.value?.options?.some(option => !options.value.some(row => row.key === option.key)))
let active = true
onBeforeUnmount(() => { active = false })

const reason = (cause: unknown) => cause instanceof LocalApiError && cause.status === 409 &&
  cause.problem && 'reason' in cause.problem ? cause.problem.reason : undefined

async function read() {
  const rows: Detail[] = []
  const ids = new Set<string>()
  for (let page = 1; ; ++page) {
    const response = await props.inventory.typeDetails(props.itemId, { page, pageSize: 200 })
    if (!active) return
    for (const row of response.data) {
      if (ids.has(row.id)) throw new Error('Detail list changed')
      ids.add(row.id)
      rows.push(row)
    }
    if (page * response.meta.pageSize >= response.meta.totalCount) break
    if (!response.data.length || response.meta.page !== page) throw new Error('Incomplete detail list')
  }
  records.value = rows.sort((a, b) => a.position - b.position || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0))
}
function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    emit('expired')
    return true
  }
  return false
}
async function reload(message = '') {
  records.value = null
  error.value = ''
  try {
    await read()
    if (active) status.value = message
  } catch (cause) {
    if (active && !expired(cause)) { status.value = ''; error.value = message ? 'Save not confirmed. Details could not be reloaded.' : 'Details could not be loaded.' }
  }
}
async function load() {
  if (busy.value) return
  busy.value = true
  try { await reload() } finally { if (active) busy.value = false }
}
onMounted(load)

function begin(row: Detail | null) {
  if (busy.value || props.disabled || !records.value || (!row && maximum.value)) return
  rememberFocus()
  original.value = row
  name.value = row?.label ?? ''
  kind.value = row?.kind ?? 'short_text'
  unit.value = row?.unit ?? ''
  splits.value = row?.splitsDisplay ?? false
  options.value = row?.options?.map(option => ({ ...option })) ?? []
  sheetError.value = ''
  open.value = true
}
function changeKind(value: Kind) {
  kind.value = value
  if (value === 'long_text') splits.value = false
}
function addOption() {
  if (options.value.length >= 50) return
  // Never recycle even a removed option's identity, including across edit sessions.
  options.value.push({ key: newActionKey().replaceAll('-', ''), label: '' })
}
function swap<T>(rows: T[], index: number, direction: number) {
  const next = index + direction
  if (index < 0 || next < 0 || next >= rows.length) return
  ;[rows[index], rows[next]] = [rows[next]!, rows[index]!]
}
function detailKey(label: string) {
  return label.normalize('NFKD').toLowerCase().replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 64) || 'detail'
}
function numberedKey(base: string) {
  const keys = new Set(records.value?.map(row => row.key))
  for (let n = 2; ; ++n) {
    const suffix = '_' + n
    const key = base.slice(0, 64 - suffix.length) + suffix
    if (!keys.has(key)) return key
  }
}

async function write(operation: () => Promise<unknown>, close = false) {
  if (busy.value || props.disabled || !records.value) return
  if (!open.value) rememberFocus()
  busy.value = true
  emit('working', true)
  error.value = ''; sheetError.value = ''; status.value = ''
  try {
    await operation()
    if (!active) return
    if (close) open.value = false
    emit('changed')
    await reload('Saved')
  } catch (cause) {
    if (!active || expired(cause)) return
    const conflict = reason(cause)
    if (conflict === 'option_in_use') sheetError.value = 'Option in use'
    else if (conflict === 'detail_key_used') sheetError.value = 'Name already used'
    else {
      // Never replay an uncertain write with a fresh key. Read before allowing
      // another action; a partial reorder is likewise shown as actually stored.
      open.value = false
      const version = cause instanceof LocalApiError && [409, 412, 428].includes(cause.status)
      emit('changed')
      await reload(version ? 'Changed elsewhere. Reloaded.' : 'Save not confirmed. Reloaded.')
      if (active && conflict === 'detail_limit') error.value = '20 details maximum'
    }
  } finally { if (active) { busy.value = false; emit('working', false); if (!open.value) void restoreFocus() } }
}
function save() {
  const label = name.value.trim()
  const chosen = options.value.map(option => ({ key: option.key, label: option.label.trim() }))
  if (!label) { sheetError.value = 'Enter a name'; return }
  if (choice.value && (!chosen.length || chosen.some(option => !option.label) || new Set(chosen.map(option => option.label)).size !== chosen.length)) {
    sheetError.value = 'Enter unique option names'; return
  }
  const settings = { label, splitsDisplay: kind.value !== 'long_text' && splits.value,
    ...(kind.value === 'number' ? { unit: unit.value.trim() || null } : {}),
    ...(choice.value ? { options: chosen } : {}) }
  const row = original.value
  if (row) {
    const body: Update = settings
    void write(() => props.inventory.updateTypeDetail(props.itemId, row.id, body, row.version, newActionKey()), true)
  } else {
    const key = detailKey(label)
    const body: LocalInventory['CreateTypeDetail'] = { ...settings, kind: kind.value, key }
    void write(async () => {
      try { await props.inventory.createTypeDetail(props.itemId, body, newActionKey()) }
      catch (cause) {
        if (reason(cause) !== 'detail_key_used') throw cause
        // A definite refusal: retry exactly once with a different payload and key.
        if (active) await props.inventory.createTypeDetail(props.itemId, { ...body, key: numberedKey(key) }, newActionKey())
      }
    }, true)
  }
}
function archive(row: Detail, archived: boolean) {
  if (!archived && maximum.value) return
  void write(() => props.inventory.updateTypeDetail(props.itemId, row.id, { archived }, row.version, newActionKey()))
}
function move(index: number, direction: number) {
  const rows = [...activeDetails.value]
  const target = index + direction
  if (target < 0 || target >= rows.length) return
  // The contract only supports single-definition updates. Swap positions when
  // unique; normalize a tied order (e.g. after restoring an archived detail).
  const unique = new Set(rows.map(row => row.position)).size === rows.length
  const positions = rows.map(row => row.position)
  swap(rows, index, direction)
  void write(async () => {
    for (let i = 0; i < rows.length && active; ++i) {
      const row = rows[i]!
      const position = unique ? positions[i]! : i
      if (row.position !== position) await props.inventory.updateTypeDetail(props.itemId, row.id, { position }, row.version, newActionKey())
    }
  })
}
</script>

<template>
  <section ref="section" tabindex="-1" class="type-editor" aria-label="Details">
    <div class="type-editor-heading"><h3>Details</h3><button type="button" class="small-action" :disabled="disabled || busy || !records || maximum" @click="begin(null)">Add</button></div>
    <p v-if="busy" role="status">{{ records ? 'Saving…' : 'Loading…' }}</p>
    <p v-else-if="status" role="status">{{ status }}</p>
    <p v-if="error" role="alert">{{ error }} <button v-if="!records" type="button" class="small-action" :disabled="disabled || busy" @click="load">Retry</button></p>
    <p v-if="maximum" class="subtle">20 details maximum</p>
    <p v-else-if="records && !activeDetails.length" class="subtle">No details yet</p>
    <ul class="type-editor-rows">
      <li v-for="row in activeDetails" :key="row.id" :data-type-row="row.id">
        <div><strong>{{ row.label }}</strong><small>{{ kindLabel(row.kind) }}{{ row.unit ? ' · ' + row.unit : '' }}{{ row.splitsDisplay ? ' · Separate rows' : '' }}</small></div>
        <div class="type-editor-actions">
          <button type="button" class="small-action" :aria-label="'Move ' + row.label + ' up'" :disabled="disabled || busy || activeDetails[0] === row" @click="move(activeDetails.indexOf(row), -1)">↑</button>
          <button type="button" class="small-action" :aria-label="'Move ' + row.label + ' down'" :disabled="disabled || busy || activeDetails[activeDetails.length - 1] === row" @click="move(activeDetails.indexOf(row), 1)">↓</button>
          <button type="button" class="small-action" :aria-label="'Edit ' + row.label" :disabled="disabled || busy" @click="begin(row)">Edit</button>
          <button type="button" class="small-action" :aria-label="'Archive ' + row.label" :disabled="disabled || busy" @click="archive(row, true)">Archive</button>
        </div>
      </li>
      <li><div><strong>Purchased</strong><small>Date · Built in</small></div></li>
      <li><div><strong>Store</strong><small>Short text · Built in</small></div></li>
    </ul>
    <details v-if="archivedDetails.length">
      <summary>Archived ({{ archivedDetails.length }})</summary>
      <ul class="type-editor-rows">
        <li v-for="row in archivedDetails" :key="row.id" :data-type-row="row.id"><div><strong>{{ row.label }}</strong><small>{{ kindLabel(row.kind) }}</small></div>
          <button type="button" class="small-action" :aria-label="'Restore ' + row.label" :disabled="disabled || busy || maximum" @click="archive(row, false)">Restore</button></li>
      </ul>
    </details>
    <BottomSheet v-if="open" :open="open" :title="original ? 'Edit detail' : 'Add detail'" :close-blocked="busy" @close="open = false">
      <form class="local-container-form type-detail-form" @submit.prevent="save">
        <fieldset :disabled="busy">
          <label for="type-detail-name">Name</label><input id="type-detail-name" v-model="name" maxlength="100" required />
          <template v-if="original">
            <p>Kind: <strong>{{ kindLabel(kind) }}</strong></p>
            <p class="subtle">To change the kind, archive this and add a new one</p>
          </template>
          <template v-else>
            <p class="type-field-label">Kind</p>
            <LocalChoiceButtons label="Kind" :model-value="kind" :options="kinds" @update:model-value="changeKind" />
          </template>
          <template v-if="kind === 'number'"><label for="type-detail-unit">Unit (optional)</label><input id="type-detail-unit" v-model="unit" maxlength="20" /></template>
          <div v-if="choice" class="type-options">
            <h3>Options</h3>
            <div v-for="(option, index) in options" :key="option.key" class="type-option">
              <label :for="'detail-option-' + index">Option {{ index + 1 }}</label>
              <input :id="'detail-option-' + index" v-model="option.label" maxlength="100" required />
              <div class="type-editor-actions">
                <button type="button" class="small-action" :aria-label="'Move option ' + (index + 1) + ' up'" :disabled="index === 0" @click="swap(options, index, -1)">↑</button>
                <button type="button" class="small-action" :aria-label="'Move option ' + (index + 1) + ' down'" :disabled="index === options.length - 1" @click="swap(options, index, 1)">↓</button>
                <button type="button" class="small-action" :aria-label="'Remove option ' + (index + 1)" @click="options.splice(index, 1)">Remove</button>
              </div>
            </div>
            <button type="button" class="small-action" aria-label="Add option" :disabled="options.length >= 50" @click="addOption">Add</button>
            <p v-if="removedOption" class="subtle">Removing options: Cannot undo</p>
          </div>
          <label v-if="kind !== 'long_text'" class="local-privacy-setting">Show as separate rows <input v-model="splits" class="local-switch" type="checkbox" role="switch" /></label>
        </fieldset>
        <p v-if="sheetError" role="alert">{{ sheetError }}</p>
        <div class="local-form-actions"><button type="submit" class="local-primary" :disabled="busy">Save</button><button type="button" class="small-action" :disabled="busy" @click="open = false">Cancel</button></div>
      </form>
    </BottomSheet>
  </section>
</template>

<style scoped>
.type-editor { display: grid; gap: 8px; min-width: 0; }
.type-editor-heading, .type-editor-rows li { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.type-editor-heading h3, .type-options h3 { margin: 0; }
.type-editor-rows { list-style: none; margin: 0; padding: 0; }
.type-editor-rows li { padding: 8px 0; border-bottom: 1px solid var(--color-border); }
.type-editor-rows small { display: block; color: var(--color-secondary); }
.type-editor-actions { display: flex; flex-wrap: wrap; gap: 4px; }
.type-editor button { min-width: 44px; min-height: 44px; }
.type-editor-rows li > div { min-width: 0; overflow-wrap: anywhere; }
.type-field-label { margin: 0; font-weight: 650; font-size: 14px; }
summary { min-height: 44px; }
summary { cursor: pointer; padding: 10px 0; }
.type-option { display: grid; gap: 4px; padding: 8px 0; }
.type-detail-form fieldset { min-width: 0; }
</style>
