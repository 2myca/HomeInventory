<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import { type InventoryClient, type PackingItem, assertPackingItem, isCandidate } from '../packingQuantity'
import { isStoredBarcode } from '../productBarcode'
import LocalCodePicker from './LocalCodePicker.vue'
import BottomSheet from './ui/BottomSheet.vue'

const props = defineProps<{ item: PackingItem; inventory: InventoryClient; disabled?: boolean }>()
const emit = defineEmits<{ refreshed: [item: PackingItem]; changed: []; expired: []; working: [boolean] }>()
const state = shallowRef<LocalInventory['TypeBarcodes'] | null>(null)
const oldCode = ref('')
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
const scannerError = ref('')
const scanner = ref(false)
const removing = ref<{ code: string; legacy: boolean } | null>(null)
const maximum = computed(() => (state.value?.barcodes.length ?? 0) >= 20)
let active = true
onBeforeUnmount(() => { active = false })

function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) { active = false; emit('expired'); return true }
  return false
}
async function read() {
  const { data } = await props.inventory.typeBarcodes(props.item.id)
  if (!active) return
  if (data.itemId !== props.item.id || !Number.isInteger(data.version) || data.version < 1 ||
      !Array.isArray(data.barcodes) || data.barcodes.length > 20 ||
      data.barcodes.some(code => !isStoredBarcode(code)) || new Set(data.barcodes).size !== data.barcodes.length)
    throw new Error('Unexpected barcode list')
  // When the version changed, read the exact Type too, so clearing legacy
  // text and the parent name/category save cannot overwrite a newer version.
  let item = props.item
  if (item.version !== data.version) {
    const result = await props.inventory.itemInformation(item.id)
    if (!active) return
    item = result.data.item
    assertPackingItem(item, isCandidate(props.inventory))
    if (item.id !== data.itemId || item.groupId !== props.inventory.groupId || item.version !== data.version)
      throw new Error('Type changed during read')
  }
  if (item.groupId !== props.inventory.groupId) throw new Error('Unexpected Type scope')
  oldCode.value = item.upc && !isStoredBarcode(item.upc) ? item.upc : ''
  state.value = data
  emit('refreshed', item)
}
async function reload(message = '') {
  state.value = null
  error.value = ''
  try {
    await read()
    if (active) status.value = message
  } catch (cause) {
    if (active && !expired(cause)) { status.value = ''; error.value = message ? 'Save not confirmed. Barcodes could not be reloaded.' : 'Barcodes could not be loaded.' }
  }
}
async function load() {
  if (busy.value) return
  busy.value = true
  try { await reload() } finally { if (active) busy.value = false }
}
onMounted(load)

async function change(operation: () => Promise<unknown>) {
  if (props.disabled || busy.value || !state.value) return
  if (!scanner.value && !removing.value) rememberFocus()
  busy.value = true
  emit('working', true)
  error.value = ''; scannerError.value = ''; status.value = ''
  try {
    await operation()
    if (!active) return
    scanner.value = false; removing.value = null
    emit('changed')
    await reload('Saved')
  } catch (cause) {
    if (!active || expired(cause)) return
    const reason = cause instanceof LocalApiError && cause.status === 409 && cause.problem && 'reason' in cause.problem ? cause.problem.reason : undefined
    if (reason === 'barcode_used' && scanner.value) scannerError.value = 'Already added'
    else {
      scanner.value = false; removing.value = null
      emit('changed')
      await reload(cause instanceof LocalApiError && [409, 412, 428].includes(cause.status) ? 'Changed elsewhere. Reloaded.' : 'Save not confirmed. Reloaded.')
      if (active && reason === 'barcode_limit') error.value = '20 barcodes maximum'
    }
  } finally { if (active) { busy.value = false; emit('working', false); if (!scanner.value && !removing.value) void restoreFocus() } }
}
function patch(body: LocalInventory['ChangeTypeBarcodes']) {
  const version = state.value?.version
  if (version === undefined) return
  void change(() => props.inventory.changeTypeBarcodes(props.item.id, body, version, newActionKey()))
}
function add(code: string) {
  if (!isStoredBarcode(code)) { scannerError.value = 'Enter 1–64 digits'; return }
  if (state.value?.barcodes.includes(code)) { scannerError.value = 'Already added'; return }
  if (maximum.value) { scannerError.value = '20 barcodes maximum'; return }
  patch({ action: 'add', code })
}
function move(index: number, direction: number) {
  const barcodes = [...(state.value?.barcodes ?? [])]
  const next = index + direction
  if (index < 0 || next < 0 || next >= barcodes.length) return
  ;[barcodes[index], barcodes[next]] = [barcodes[next]!, barcodes[index]!]
  patch({ action: 'reorder', barcodes })
}
function remove() {
  const target = removing.value
  const version = state.value?.version
  if (!target || version === undefined) return
  if (!target.legacy) patch({ action: 'remove', code: target.code })
  // Only the legacy upc field can clear old non-barcode text. The server
  // preserves the actual barcode list and promotes its first code.
  else if (target.code === oldCode.value) void change(() => props.inventory.updateCatalogueItem(props.item.id, { upc: null }, version))
}
</script>

<template>
  <section ref="section" tabindex="-1" class="type-barcodes" aria-label="Barcodes">
    <div class="barcode-heading"><h3>Barcodes</h3><button type="button" class="small-action" :disabled="disabled || busy || !state || maximum" @click="rememberFocus(); scannerError = ''; scanner = true">Add</button></div>
    <p v-if="busy" role="status">{{ state ? 'Saving…' : 'Loading…' }}</p>
    <p v-else-if="status" role="status">{{ status }}</p>
    <p v-if="error" role="alert">{{ error }} <button v-if="!state" type="button" class="small-action" :disabled="busy || disabled" @click="load">Retry</button></p>
    <p v-if="maximum" class="subtle">20 barcodes maximum</p>
    <p v-else-if="state && !state.barcodes.length" class="subtle">No barcodes yet</p>
    <ul v-if="state" class="barcode-rows">
      <li v-for="(code, index) in state.barcodes" :key="code" :data-type-row="code">
        <div><strong class="barcode-code">{{ code }}</strong> <small v-if="index === 0">Main</small></div>
        <div class="barcode-actions">
          <button type="button" class="small-action" :disabled="disabled || busy || index === 0" :aria-label="'Move ' + code + ' up'" @click="move(index, -1)">↑</button>
          <button type="button" class="small-action" :disabled="disabled || busy || index === state.barcodes.length - 1" :aria-label="'Move ' + code + ' down'" @click="move(index, 1)">↓</button>
          <button type="button" class="small-action" :disabled="disabled || busy" :aria-label="'Remove ' + code" @click="rememberFocus(); removing = { code, legacy: false }">Remove</button>
        </div>
      </li>
      <li v-if="oldCode"><strong class="barcode-code">Old code: {{ oldCode }}</strong><button type="button" class="small-action" :disabled="disabled || busy" aria-label="Remove old code" @click="rememberFocus(); removing = { code: oldCode, legacy: true }">Remove</button></li>
    </ul>
    <LocalCodePicker v-if="scanner" :busy="busy" :error="scannerError" barcode-only @code="add" @close="scanner = false" />
    <BottomSheet v-if="removing" :open="true" title="Remove code" :close-blocked="busy" @close="removing = null">
      <p class="barcode-code">{{ removing.code }}</p><p>Cannot undo</p>
      <div class="local-form-actions"><button type="button" class="local-primary" :disabled="busy" @click="remove">Remove</button><button type="button" class="small-action" :disabled="busy" @click="removing = null">Cancel</button></div>
    </BottomSheet>
  </section>
</template>

<style scoped>
.type-barcodes { display: grid; gap: 8px; min-width: 0; }
.barcode-heading, .barcode-rows li { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.barcode-heading h3 { margin: 0; }
.barcode-rows { list-style: none; padding: 0; margin: 0; }
.barcode-rows li { border-bottom: 1px solid var(--color-border); padding: 8px 0; }
.barcode-code { overflow-wrap: anywhere; max-width: 100%; font-variant-numeric: tabular-nums; }
.barcode-rows small { padding: 2px 8px; border-radius: 12px; background: var(--color-scan); color: var(--color-ink); }
.barcode-actions { display: flex; flex-wrap: wrap; gap: 4px; }
.barcode-rows li > div { min-width: 0; max-width: 100%; }
.type-barcodes button { min-width: 44px; min-height: 44px; }
</style>
