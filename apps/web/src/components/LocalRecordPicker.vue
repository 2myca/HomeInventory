<script setup lang="ts">
import { computed, nextTick, ref, useId } from 'vue'
import LocalIcon from './LocalIcon.vue'
type Option = { id: string; label: string; detail?: string }
const props = defineProps<{ id: string; label: string; query: string; selectedId?: string; options: Option[]; loading?: boolean; disabled?: boolean; placeholder?: string }>()
const emit = defineEmits<{ query: [value: string]; choose: [id: string]; search: []; scan: [] }>()
const expanded = ref(false)
const active = ref(-1)
const input = ref<HTMLInputElement | null>(null)
const listId = useId()
const activeId = computed(() => active.value >= 0 && active.value < props.options.length ? listId + '-' + active.value : undefined)
function open() { if (!props.disabled) expanded.value = true }
function close() { expanded.value = false; active.value = -1 }
function focus() { input.value?.focus(); open() }
defineExpose({ focus, close })
function changed(event: Event) { open(); active.value = -1; emit('query', (event.target as HTMLInputElement).value) }
function choose(id: string) { if (props.disabled || props.loading) return; emit('choose', id); close() }
function key(event: KeyboardEvent) {
  if (event.key === 'Escape' && expanded.value) { event.preventDefault(); event.stopPropagation(); close() }
  else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault(); open()
    const count = props.options.length
    if (count) {
      active.value = (active.value < 0 ? (event.key === 'ArrowDown' ? 0 : count - 1) : (active.value + (event.key === 'ArrowDown' ? 1 : count - 1)) % count)
      void nextTick(() => { if (activeId.value) document.getElementById(activeId.value)?.scrollIntoView?.({ block: 'nearest' }) })
    }
  } else if (event.key === 'Enter') {
    event.preventDefault()
    const option = props.options[active.value]
    if (expanded.value && option && !props.loading) choose(option.id)
    else { open(); emit('search') }
  }
}
function lostFocus(event: FocusEvent) {
  const target = event.relatedTarget
  if (!(target instanceof Node) || !(event.currentTarget as HTMLElement).contains(target)) close()
}
</script>
<template>
  <div class="local-record-picker" @focusout="lostFocus">
    <label :for="id">{{ label }}</label>
    <div class="local-record-input">
      <input :id="id" ref="input" role="combobox" autocomplete="off" aria-autocomplete="list" :aria-expanded="expanded" :aria-controls="listId"
        :aria-activedescendant="expanded ? activeId : undefined" :value="query" :placeholder="placeholder || 'Search or select…'" :disabled="disabled" maxlength="200"
        @focus="open" @click="open" @input="changed" @keydown="key" />
      <button type="button" class="small-action" aria-label="Show choices" :aria-expanded="expanded" :disabled="disabled" @click="expanded ? close() : focus()">⌄</button>
      <button v-if="$slots.scan" type="button" class="small-action" aria-label="Scan item or box code" :disabled="disabled" @click="emit('scan')"><LocalIcon name="qr" /></button>
    </div>
    <div v-show="expanded && !disabled" class="local-record-options">
      <p v-if="loading" role="status" class="subtle">Finding matches…</p>
      <ul :id="listId" role="listbox" :aria-label="label" :aria-busy="!!loading">
        <li v-for="(option, index) in options" :id="listId + '-' + index" :key="option.id" role="option" :aria-selected="selectedId === option.id"
          :class="{ 'record-active': active === index }" @mousedown.prevent @click="choose(option.id)">
          <span>{{ option.label }}</span><small v-if="option.detail">{{ option.detail }}</small>
        </li>
      </ul>
      <slot name="results" />
    </div>
    <slot name="scan" />
  </div>
</template>
