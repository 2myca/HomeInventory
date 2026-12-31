<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import LocalIcon from '../LocalIcon.vue'
type Option = { id: string; label: string; detail?: string }
const props = defineProps<{ id: string; label: string; query: string; selectedId?: string; options: Option[]; loading?: boolean; disabled?: boolean; placeholder?: string; scannable?: boolean; inlineResults?: boolean }>()
const emit = defineEmits<{ query: [value: string]; choose: [id: string]; search: []; scan: [] }>()
const expanded = ref(false)
const active = ref(-1)
const pending = ref(false)
// Never carry a highlighted row index into a newly loaded/reordered page.
// Even a same-length page can refer to entirely different records.
watch(() => props.options.map(option => option.id).join('\u0000'), () => { active.value = -1; pending.value = false }, { flush: 'sync' })
watch(() => props.loading, (loading, previous) => {
  active.value = -1
  if (previous && !loading) pending.value = false
}, { flush: 'sync' })
watch(() => props.disabled, disabled => { if (disabled) close() }, { flush: 'sync' })
const input = ref<HTMLInputElement | null>(null)
const listId = useId()
const anchor = ref<HTMLElement | null>(null)
const overlay = ref<HTMLElement | null>(null)
const overlayStyle = ref({ position: 'fixed' as const, left: '0px', top: '0px', width: '0px', maxHeight: '0px', transform: 'none' })
const gap = 4
function positionOverlay() {
  if (!expanded.value || !anchor.value || props.inlineResults) return
  const bounds = anchor.value.getBoundingClientRect()
  const viewport = window.visualViewport
  const viewportTop = viewport?.offsetTop ?? 0
  const viewportBottom = viewportTop + (viewport?.height ?? window.innerHeight)
  const below = Math.max(0, viewportBottom - bounds.bottom - gap * 2)
  const above = Math.max(0, bounds.top - viewportTop - gap * 2)
  const phone = window.innerWidth <= 700
  const desiredHeight = Math.min(320, overlay.value?.scrollHeight || 320)
  const flip = !phone && below < desiredHeight && above > below
  overlayStyle.value = {
    position: 'fixed',
    left: bounds.left + 'px',
    top: (flip ? bounds.top - gap : bounds.bottom + gap) + 'px',
    width: bounds.width + 'px',
    maxHeight: Math.min(320, flip ? above : below) + 'px',
    transform: flip ? 'translateY(-100%)' : 'none',
  }
}
function viewportChanged() {
  positionOverlay()
}
let observer: ResizeObserver | undefined
onMounted(() => {
  window.addEventListener('resize', viewportChanged)
  window.addEventListener('scroll', viewportChanged, true)
  window.visualViewport?.addEventListener('resize', viewportChanged)
  window.visualViewport?.addEventListener('scroll', viewportChanged)
  if (typeof ResizeObserver !== 'undefined' && anchor.value) {
    observer = new ResizeObserver(viewportChanged)
    observer.observe(anchor.value)
  }
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', viewportChanged)
  window.removeEventListener('scroll', viewportChanged, true)
  window.visualViewport?.removeEventListener('resize', viewportChanged)
  window.visualViewport?.removeEventListener('scroll', viewportChanged)
  observer?.disconnect()
})
watch([expanded, () => props.options, () => props.loading, () => props.inlineResults], positionOverlay, { flush: 'post' })
const activeId = computed(() => !props.loading && !props.disabled && active.value >= 0 && active.value < props.options.length ? listId + '-' + active.value : undefined)
function open() { if (!props.disabled) expanded.value = true }
function close() { expanded.value = false; active.value = -1 }
function focus() { if (!props.disabled) { input.value?.focus(); open() } }
defineExpose({ focus, close })
function changed(event: Event) { if (!props.disabled) { open(); active.value = -1; pending.value = true; emit('query', (event.target as HTMLInputElement).value) } }
function choose(id: string) { if (props.disabled || props.loading || !props.options.some(option => option.id === id)) return; emit('choose', id); close() }
function key(event: KeyboardEvent) {
  if (props.disabled || event.isComposing) return
  if (event.key === 'Escape' && expanded.value) { event.preventDefault(); event.stopPropagation(); close() }
  else if (event.key === 'ArrowDown' || event.key === 'ArrowUp' || (expanded.value && (event.key === 'Home' || event.key === 'End'))) {
    event.preventDefault(); open()
    const count = props.options.length
    if (count && !props.loading) {
      active.value = event.key === 'Home' ? 0 : event.key === 'End' ? count - 1 : (active.value < 0 ? (event.key === 'ArrowDown' ? 0 : count - 1) : (active.value + (event.key === 'ArrowDown' ? 1 : count - 1)) % count)
      void nextTick(() => { if (activeId.value) document.getElementById(activeId.value)?.scrollIntoView?.({ block: 'nearest' }) })
    }
  } else if (event.key === 'Enter') {
    event.preventDefault()
    const option = props.options[active.value]
    if (expanded.value && option && !props.loading) choose(option.id)
    else { open(); pending.value = true; emit('search') }
  }
}
function overlayKey(event: KeyboardEvent) {
  if (event.key === 'Escape' && expanded.value && !event.isComposing) {
    event.preventDefault()
    event.stopPropagation()
    input.value?.focus()
    close()
  }
}
function lostFocus(event: FocusEvent) {
  const target = event.relatedTarget
  if (!(target instanceof Node) || !(event.currentTarget as HTMLElement).contains(target)) close()
}
</script>
<template>
  <div class="local-record-picker" @focusout="lostFocus" @keydown="overlayKey">
    <label :for="id">{{ label }}</label>
    <div ref="anchor" class="local-record-input">
      <input :id="id" ref="input" role="combobox" autocomplete="off" aria-autocomplete="list" :aria-expanded="expanded" :aria-controls="listId"
        :aria-activedescendant="expanded ? activeId : undefined" :value="query" :placeholder="placeholder || 'Search or select…'" :disabled="disabled" maxlength="200"
        @focus="open" @click="open" @input="changed" @keydown="key" />
      <button type="button" class="small-action" aria-label="Show choices" :aria-expanded="expanded" :disabled="disabled" @click="expanded ? close() : focus()">⌄</button>
      <button v-if="scannable" type="button" class="small-action" aria-label="Scan barcode or box label" :disabled="disabled" @click="emit('scan')"><LocalIcon name="qr" /></button>
    </div>
    <div v-show="expanded && !disabled" ref="overlay" class="local-record-options" :class="inlineResults ? 'comb-search-inline' : 'comb-search-overlay'" :style="inlineResults ? undefined : overlayStyle">
      <p v-if="loading" role="status" class="subtle">Finding matches…</p>
      <ul :id="listId" role="listbox" :aria-label="label" :aria-busy="!!loading">
        <li v-for="(option, index) in options" :id="listId + '-' + index" :key="option.id" role="option" :aria-selected="selectedId === option.id" :aria-disabled="loading || disabled ? true : undefined"
          :class="{ 'record-active': active === index }" @mousedown.prevent @click="choose(option.id)">
          <span>{{ option.label }}</span><small v-if="option.detail">{{ option.detail }}</small>
        </li>
      </ul>
      <p v-if="query.trim() !== '' && !pending && !loading && options.length === 0" class="subtle comb-search-empty">No matches. Try another word or scan.</p>
      <slot name="results" />
    </div>
  </div>
</template>

<style scoped>
.comb-search-overlay {
  box-sizing: border-box;
  z-index: 30;
  overflow: auto;
  overscroll-behavior: contain;
  box-shadow: var(--shadow-card);
}
.comb-search-overlay ul {
  max-height: none;
  overflow: visible;
}
.comb-search-overlay:has([role="alert"]) .comb-search-empty,
.comb-search-inline:has([role="alert"]) .comb-search-empty {
  display: none;
}
</style>
