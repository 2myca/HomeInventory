<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { SessionBox } from '../packingSession'
import LocalIcon from './LocalIcon.vue'

const props = defineProps<{ boxes: readonly SessionBox[]; activeId: string; disabled: boolean; currentAccountId?: string }>()
const emit = defineEmits<{ select: [id: string]; add: []; more: [] }>()
const strip = ref<HTMLElement | null>(null)
const tablist = ref<HTMLElement | null>(null)
const width = ref(0)
const phone = ref(window.innerWidth <= 700)
let observer: ResizeObserver | undefined
// Shared sizing for layout and fit calculation, including the two trailing controls.
const sizes = computed(() => phone.value ? { tab: 60, add: 44, more: 80, gap: 6 } : { tab: 168, add: 124, more: 88, gap: 6 })
const styles = computed(() => Object.fromEntries(Object.entries(sizes.value).map(([key, value]) => ['--pack-' + key, value + 'px'])))
function measure() { phone.value = window.innerWidth <= 700; width.value = strip.value?.clientWidth ?? 0 }
onMounted(() => {
  measure()
  if (strip.value && typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(measure)
    observer.observe(strip.value)
  }
  window.addEventListener('resize', measure)
})
onBeforeUnmount(() => { observer?.disconnect(); window.removeEventListener('resize', measure) })
const visible = computed(() => {
  const { tab, add, more, gap } = sizes.value
  const boxes = props.boxes
  if (!width.value || boxes.length * (tab + gap) + add <= width.value) return boxes
  const count = Math.max(1, Math.floor((width.value - add - more - gap) / (tab + gap)))
  const first = boxes.slice(0, count)
  const active = boxes.find(box => box.box.id === props.activeId)
  // Never hide the selected tab: it labels the panel even after a sheet selection.
  if (active && !first.includes(active)) first[first.length - 1] = active
  return first
})
const hiddenCount = computed(() => props.boxes.length - visible.value.length)
const focusedId = ref(props.activeId)
const visibleIds = computed(() => visible.value.map(entry => entry.box.id))
function tabId(id: string) { return 'packing-box-tab-' + id }
function focusTab(id: string) {
  focusedId.value = id
  void nextTick(() => document.getElementById(tabId(id))?.focus())
}
watch([() => props.activeId, visibleIds], ([active, ids], [previous]) => {
  if (active !== previous || !ids.includes(focusedId.value)) {
    const moveFocus = tablist.value?.contains(document.activeElement)
    focusedId.value = ids.includes(active) ? active : ids[0] ?? ''
    if (moveFocus && !props.disabled) focusTab(focusedId.value)
  }
}, { immediate: true })
function select(id: string) {
  if (props.disabled) return
  focusedId.value = id
  emit('select', id)
}
function keydown(event: KeyboardEvent, id: string) {
  if (props.disabled) return
  const ids = visibleIds.value
  const index = ids.indexOf(id)
  let next: string | undefined
  switch (event.key) {
    case 'ArrowLeft': next = ids[(index - 1 + ids.length) % ids.length]; break
    case 'ArrowRight': next = ids[(index + 1) % ids.length]; break
    case 'Home': next = ids[0]; break
    case 'End': next = ids.at(-1); break
    case 'Enter':
    case ' ': event.preventDefault(); select(id); return
    default: return
  }
  event.preventDefault()
  if (next) focusTab(next)
}
function partners(entry: SessionBox) { return entry.packingBy.filter(person => person.accountId !== props.currentAccountId) }
function label(entry: SessionBox) {
  const names = partners(entry).map(person => person.displayName || 'Another account')
  return ['Box ' + entry.box.number, entry.box.label || 'Untitled box',
    entry.itemKinds + (entry.itemKinds === 1 ? ' kind' : ' kinds'),
    ...(entry.state === 'closed' ? ['Closed'] : []),
    ...(names.length ? ['Packing with ' + names.join(', ')] : [])].join(', ')
}
</script>

<template>
  <div ref="strip" class="comb-pack-tabs" :style="styles" :class="{ 'comb-pack-tabs-phone': phone }">
    <div ref="tablist" class="comb-pack-tablist" role="tablist" aria-label="Open boxes">
      <button v-for="entry in visible" :id="tabId(entry.box.id)" :key="entry.box.id" type="button" role="tab"
        class="comb-pack-tab" :aria-label="label(entry)" :aria-selected="entry.box.id === activeId" aria-controls="packing-box-panel"
        :tabindex="!disabled && focusedId === entry.box.id ? 0 : -1" :disabled="disabled"
        @focus="focusedId = entry.box.id" @keydown="keydown($event, entry.box.id)" @click="select(entry.box.id)">
        <span class="comb-pack-tab-number">{{ entry.box.number }}</span>
        <span v-if="!phone" class="comb-pack-tab-name">{{ entry.box.label || 'Untitled box' }}</span>
        <span class="comb-pack-tab-count">{{ entry.itemKinds }}</span>
        <span v-if="partners(entry).length" class="comb-pack-tab-presence" aria-hidden="true">{{ partners(entry)[0]!.displayName?.trim().charAt(0).toUpperCase() || '?' }}</span>
        <LocalIcon v-if="entry.state === 'closed'" name="lock" class="comb-pack-tab-lock" />
      </button>
    </div>
    <button v-if="hiddenCount" type="button" class="comb-pack-tab-more" :disabled="disabled" aria-haspopup="dialog" @click="emit('more')">+{{ hiddenCount }} more</button>
    <button type="button" class="comb-pack-tab-add" aria-label="Open a box" :disabled="disabled" @click="emit('add')">{{ phone ? '+' : '+ Open a box' }}</button>
  </div>
</template>

<style scoped>
.comb-pack-tabs { display: flex; align-items: flex-end; gap: var(--pack-gap); min-width: 0; overflow: clip; }
.comb-pack-tablist { display: flex; gap: var(--pack-gap); min-width: 0; }
.comb-pack-tab, .comb-pack-tab-more, .comb-pack-tab-add { flex: none; min-height: 48px; color: var(--color-ink); font: inherit; font-size: .8rem; font-weight: 600; }
.comb-pack-tab { position: relative; display: flex; align-items: center; justify-content: flex-start; gap: 5px; width: var(--pack-tab); padding: 4px 7px; background: var(--color-surface-muted); border: 1px solid var(--color-border); border-top: 4px solid transparent; border-radius: 12px 12px 0 0; }
.comb-pack-tab[aria-selected="true"] { background: var(--color-card); border-top-color: var(--color-pack); border-bottom-color: var(--color-card); }
.comb-pack-tab-number { flex: none; max-width: 54px; overflow: hidden; text-overflow: ellipsis; border-radius: 7px; padding: 3px 5px; background: var(--color-card); font-weight: 700; }
.comb-pack-tab[aria-selected="true"] .comb-pack-tab-number { background: var(--color-pack); }
.comb-pack-tab-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.comb-pack-tab-count { flex: none; font-variant-numeric: tabular-nums; }
.comb-pack-tab-presence { flex: none; display: inline-grid; place-items: center; width: 18px; height: 18px; background: var(--color-scan); color: var(--color-ink); font-size: .68rem; font-weight: 700; border-radius: 50%; }
.comb-pack-tab-lock { flex: none; width: 15px; height: 15px; }
.comb-pack-tab-more, .comb-pack-tab-add { min-height: 44px; border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-card); margin-bottom: 2px; padding: 4px; }
.comb-pack-tab-more { width: var(--pack-more); }
.comb-pack-tab-add { width: var(--pack-add); border-style: dashed; color: var(--color-primary); }
.comb-pack-tabs button:focus-visible { outline: 3px solid var(--color-primary); outline-offset: -3px; }
.comb-pack-tabs button:disabled { opacity: .6; cursor: default; }
.comb-pack-tabs-phone .comb-pack-tab { display: grid; justify-items: center; align-content: center; justify-content: center; gap: 0; height: 60px; padding: 4px 2px; border: 0; border-bottom: 4px solid transparent; }
.comb-pack-tabs-phone .comb-pack-tab[aria-selected="true"] { background: var(--color-pack); border-bottom-color: var(--color-ink); }
.comb-pack-tabs-phone .comb-pack-tab-number { background: transparent; padding: 0; font-size: 1.25rem; font-family: var(--font-display); }
.comb-pack-tabs-phone .comb-pack-tab[aria-selected="true"] .comb-pack-tab-number { background: transparent; }
.comb-pack-tabs-phone .comb-pack-tab-presence { position: absolute; right: 2px; top: 2px; width: 16px; height: 16px; }
.comb-pack-tabs-phone .comb-pack-tab-lock { position: absolute; left: 2px; top: 3px; width: 12px; height: 12px; }
.comb-pack-tabs-phone .comb-pack-tab-add { font-size: 1.2rem; }
</style>
