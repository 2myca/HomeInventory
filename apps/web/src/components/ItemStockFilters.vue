<script setup lang="ts">
import SelectField from './ui/SelectField.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { itemStockFilters, type ItemStockFilters } from '../localRoutes'
import { useFilterValues, useModuleStates } from '../workspaces'
import LocalIcon from './LocalIcon.vue'
import BottomSheet from './ui/BottomSheet.vue'

type BoxOption = { id: string; number: number; label?: string | null }
const props = defineProps<{ filters: ItemStockFilters; boxes: BoxOption[]; boxesLoading: boolean; boxesError: boolean }>()
const emit = defineEmits<{ change: [ItemStockFilters]; open: [] }>()
const trigger = ref<HTMLButtonElement | null>(null)
const anchor = ref<HTMLElement | null>(null)
const panelId = useId()
const useIdLabel = useId(), expiryId = useId(), dateId = useId(), searchId = useId(), boxId = useId()
const open = ref(false)
const phone = ref(false)
const above = ref(false)
const panelHeight = ref(420)
let media: MediaQueryList | undefined
const search = ref(props.filters.q ?? '')
watch(() => props.filters.q, q => { if (search.value.trim() !== (q ?? '')) search.value = q ?? '' })
const expiryMode = computed(() => props.filters.expiry ? 'unknown' : props.filters.expiresBy ? 'before' : '')
const modules = useModuleStates()
const useOptions = computed(() => useFilterValues(modules.value))
const pills = computed(() => {
  const result: { key: keyof ItemStockFilters; label: string }[] = []
  const f = props.filters
  const use = useOptions.value.find(option => option.value === f.purpose)
  if (use) result.push({ key: 'purpose', label: use.label })
  if (f.expiresBy) result.push({ key: 'expiresBy', label: 'Expires by ' + f.expiresBy })
  else if (f.expiry) result.push({ key: 'expiry', label: 'No expiry recorded' })
  if (f.q) result.push({ key: 'q', label: 'Search: ' + f.q })
  if (f.barcode) result.push({ key: 'barcode', label: 'Barcode: ' + f.barcode })
  if (f.containerId) result.push({ key: 'containerId', label: 'Box: ' + (props.boxes.find(box => box.id === f.containerId)?.number ?? 'Selected box') })
  return result
})
function change(patch: ItemStockFilters) {
  emit('change', itemStockFilters({ ...props.filters, ...patch }))
}
function remove(key: keyof ItemStockFilters) {
  if (key === 'q') search.value = ''
  change({ [key]: undefined })
  void nextTick(() => trigger.value?.focus())
}
function clear() {
  search.value = ''
  emit('change', {})
  void nextTick(() => trigger.value?.focus())
}
function value(event: Event) { return (event.target as HTMLInputElement | HTMLSelectElement).value }
function chooseExpiry(mode: string) {
  const date = new Date()
  date.setDate(date.getDate() + 30)
  const cutoff = [date.getFullYear(), String(date.getMonth() + 1).padStart(2, '0'), String(date.getDate()).padStart(2, '0')].join('-')
  change({ expiry: mode === 'unknown' ? 'unknown' : undefined, expiresBy: mode === 'before' ? cutoff : undefined })
}
function updateDate(event: Event) {
  const date = value(event)
  if (!date || /^\d{4}-\d{2}-\d{2}$/.test(date)) change({ expiresBy: date || undefined, expiry: undefined })
}
function updateSearch(event: Event) {
  search.value = value(event)
  const q = search.value.trim()
  if (q !== (props.filters.q ?? '')) change({ q: q || undefined })
}
function close() {
  if (!open.value) return
  open.value = false
  void nextTick(() => trigger.value?.focus())
}
function positionPanel() {
  if (phone.value || !anchor.value) return
  const bounds = anchor.value.getBoundingClientRect()
  const below = window.innerHeight - bounds.bottom - 12
  const upper = bounds.top - 12
  above.value = below < 420 && upper > below
  panelHeight.value = Math.max(80, Math.floor(above.value ? upper : below))
}
function toggle() {
  if (open.value) { close(); return }
  trigger.value?.focus()
  positionPanel()
  open.value = true
  emit('open')
  if (!phone.value) void nextTick(() => document.getElementById(useIdLabel)?.focus())
}
function outside(event: PointerEvent) {
  if (open.value && !phone.value && event.target instanceof Node && !anchor.value?.contains(event.target)) close()
}
function escape(event: KeyboardEvent) {
  if (open.value && !phone.value && event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close() }
}
function syncPhone() {
  const next = media?.matches ?? window.innerWidth <= 700
  if (phone.value !== next) { close(); phone.value = next }
}
onMounted(() => {
  media = window.matchMedia?.('(max-width: 700px)')
  syncPhone()
  media?.addEventListener?.('change', syncPhone)
  document.addEventListener('pointerdown', outside)
  document.addEventListener('keydown', escape)
  window.addEventListener('resize', positionPanel)
})
onBeforeUnmount(() => {
  media?.removeEventListener?.('change', syncPhone)
  document.removeEventListener('pointerdown', outside)
  document.removeEventListener('keydown', escape)
  window.removeEventListener('resize', positionPanel)
})
</script>
<template>
  <div class="item-filter-heading">
    <div class="section-heading item-filter-section-heading">
      <h2>Where it is stored</h2>
      <slot name="count" />
      <div ref="anchor" class="item-filter-anchor">
        <button ref="trigger" type="button" class="small-action item-filter-trigger" :aria-expanded="open"
          :aria-controls="panelId" aria-haspopup="dialog" @click="toggle"><LocalIcon name="filter" /> Filter</button>
        <component :is="phone ? BottomSheet : 'div'" v-show="phone || open"
          v-bind="phone ? { open, title: 'Filter stock' } : { role: 'dialog', 'aria-label': 'Filter stock', class: ['item-filter-popover', { 'item-filter-above': above }], style: { maxHeight: panelHeight + 'px' } }"
          :id="panelId" @close="close">
          <div v-if="open" class="item-filter-fields">
            <label :for="useIdLabel">Use</label>
            <SelectField :id="useIdLabel" :value="filters.purpose ?? ''" @change="change({ purpose: (value($event) || undefined) as ItemStockFilters['purpose'] })">
              <option value="">All uses</option><option v-for="option in useOptions" :key="option.value" :value="option.value">{{ option.label }}</option>
            </SelectField>
            <label :for="expiryId">Expiry</label>
            <SelectField :id="expiryId" :value="expiryMode" @change="chooseExpiry(value($event))">
              <option value="">Any expiry</option><option value="before">Expires by</option><option value="unknown">No expiry recorded</option>
            </SelectField>
            <template v-if="expiryMode === 'before'">
              <label :for="dateId">Expires by</label>
              <input :id="dateId" type="date" min="1000-01-01" max="9999-12-31" :value="filters.expiresBy" @change="updateDate" />
            </template>
            <label :for="searchId">Search batch or box</label>
            <input :id="searchId" type="search" maxlength="200" :value="search" @input="updateSearch" />
            <label :for="boxId">Box</label>
            <SelectField :id="boxId" :value="filters.containerId ?? ''" @change="change({ containerId: value($event) || undefined })">
              <option value="">All boxes and loose places</option>
              <option v-if="filters.containerId && !boxes.some(box => box.id === filters.containerId)" :value="filters.containerId">Selected box</option>
              <option v-for="box in boxes" :key="box.id" :value="box.id">{{ box.number }}{{ box.label ? ' · ' + box.label : '' }}</option>
            </SelectField>
            <p v-if="boxesLoading" role="status" class="subtle">Loading boxes…</p>
            <p v-else-if="boxesError" role="status" class="subtle">Boxes unavailable <button type="button" class="small-action" @click="emit('open')">Retry</button></p>
            <button type="button" class="local-primary" @click="close">Done</button>
          </div>
        </component>
      </div>
    </div>
    <template v-if="pills.length">
      <div class="item-filter-pills">
        <button v-for="pill in pills" :key="pill.key" type="button" class="small-action item-filter-pill"
          :aria-label="'Remove filter: ' + pill.label" @click="remove(pill.key)">{{ pill.label }} <span aria-hidden="true">×</span></button>
        <button v-if="pills.length >= 2" type="button" class="text-button" @click="clear">Clear all</button>
      </div>
      <p class="subtle item-filter-note">Current stock only</p>
    </template>
  </div>
</template>
<style scoped>
.item-filter-section-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.item-filter-section-heading h2 { margin: 0; flex: 1 1 auto; }
.item-filter-anchor { position: relative; }
.item-filter-trigger { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; }
.item-filter-popover { position: absolute; inset: calc(100% + 6px) 0 auto auto; width: min(320px, 80vw); z-index: 10; box-sizing: border-box;
  padding: 16px; border: 1px solid var(--color-border); background: var(--color-card); border-radius: var(--radius-md); box-shadow: var(--shadow-card); overflow: auto; overscroll-behavior: contain; }
.item-filter-popover.item-filter-above { inset: auto 0 calc(100% + 6px) auto; }
.item-filter-fields { display: grid; gap: 7px; }
.item-filter-fields label { font-weight: 600; margin-top: 5px; }
.item-filter-fields input { width: 100%; min-width: 0; min-height: 44px; box-sizing: border-box; border: 1px solid var(--line); border-radius: 8px; padding: 8px 12px; background: var(--color-card); color: var(--color-ink); font: inherit; }
.item-filter-fields .local-primary { margin-top: 8px; min-height: 44px; }
.item-filter-pills { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.item-filter-pill { border-radius: 999px; min-height: 44px; max-width: 100%; overflow-wrap: anywhere; }
.item-filter-pills .text-button { min-height: 44px; }
.item-filter-note { margin: 6px 0 12px; }
</style>
