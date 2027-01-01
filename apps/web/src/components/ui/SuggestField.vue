<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'

defineOptions({ inheritAttrs: false })
const props = withDefaults(defineProps<{
  modelValue: string
  suggest: (query: string, signal: AbortSignal) => Promise<readonly string[]>
  disabled?: boolean
  active?: boolean
}>(), { active: true })
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const input = ref<HTMLInputElement | null>(null)
const anchor = ref<HTMLElement | null>(null)
const list = ref<HTMLUListElement | null>(null)
const listId = useId()
const focused = ref(false)
const expanded = ref(false)
const options = ref<{ value: string; label: string }[]>([])
const highlighted = ref(-1)
const enabled = computed(() => !props.disabled && props.active)
const activeId = computed(() => expanded.value && highlighted.value >= 0 ? listId + '-' + highlighted.value : undefined)
let debounce: ReturnType<typeof setTimeout> | undefined
let timeout: ReturnType<typeof setTimeout> | undefined
let request: AbortController | undefined
let pendingArrow: 'ArrowDown' | 'ArrowUp' | undefined
const composing = ref(false)
let currentValue = props.modelValue

const overlayStyle = ref({ left: '0px', top: '0px', width: '0px', maxHeight: '0px', transform: 'none' })
function position() {
  if (!expanded.value || !anchor.value) return
  const bounds = anchor.value.getBoundingClientRect()
  const viewport = window.visualViewport
  const top = viewport?.offsetTop ?? 0
  const bottom = top + (viewport?.height ?? window.innerHeight)
  const below = Math.max(0, bottom - bounds.bottom - 8)
  const above = Math.max(0, bounds.top - top - 8)
  const desired = Math.min(320, list.value?.scrollHeight || 320)
  const flip = window.innerWidth > 700 && below < desired && above > below
  overlayStyle.value = {
    left: bounds.left + 'px', top: (flip ? bounds.top - 4 : bounds.bottom + 4) + 'px',
    width: bounds.width + 'px', maxHeight: Math.min(320, flip ? above : below) + 'px',
    transform: flip ? 'translateY(-100%)' : 'none',
  }
}
function cancelRead() {
  clearTimeout(debounce)
  debounce = undefined
  clearTimeout(timeout)
  request?.abort()
  request = undefined
}
function close() {
  cancelRead()
  expanded.value = false
  options.value = []
  highlighted.value = -1
  pendingArrow = undefined
}
async function read(value: string) {
  const controller = new AbortController()
  request = controller
  // This optional read must never hold the form hostage to a slow network.
  timeout = setTimeout(() => { if (request === controller) close() }, 5000)
  try {
    const query = value.trim()
    const matches = await props.suggest(query, controller.signal)
    if (request !== controller || controller.signal.aborted || !enabled.value || !focused.value) return
    const choices = matches.map(name => ({ value: name, label: name }))
    if (query && !matches.some(name => name.trim().toLowerCase() === query.toLowerCase()))
      choices.push({ value: query, label: 'Use "' + query + '"' })
    options.value = choices
    expanded.value = choices.length > 0
    if (choices.length && pendingArrow) highlighted.value = pendingArrow === 'ArrowDown' ? 0 : choices.length - 1
    pendingArrow = undefined
  } catch {
    // The input is still usable, including when the server is unavailable.
    if (request === controller) close()
  } finally {
    if (request === controller) {
      clearTimeout(timeout)
      request = undefined
    }
  }
}
function schedule(value: string, delay = 200) {
  close()
  if (!enabled.value || !focused.value) return
  if (delay === 0) void read(value)
  else debounce = setTimeout(() => { debounce = undefined; void read(value) }, delay)
}
function focus() {
  focused.value = true
  schedule(props.modelValue, 0)
}
function reopen() {
  if (focused.value && !expanded.value && !request && debounce === undefined && !composing.value)
    schedule(props.modelValue, 0)
}
function blur() {
  focused.value = false
  close()
}
function change(event: Event) {
  if (!enabled.value || composing.value || (event as InputEvent).isComposing) return
  const value = (event.target as HTMLInputElement).value
  currentValue = value
  emit('update:modelValue', value)
  schedule(value)
}
function choose(index: number) {
  const option = options.value[index]
  if (!enabled.value || !expanded.value || !option) return
  currentValue = option.value
  emit('update:modelValue', option.value)
  close()
}
function key(event: KeyboardEvent) {
  if (!enabled.value || event.isComposing || composing.value) return
  if (event.key === 'Escape' && (expanded.value || request || debounce !== undefined)) {
    event.preventDefault()
    event.stopPropagation()
    close()
  } else if (event.key === 'Tab') {
    close()
  } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp' ||
      (expanded.value && (event.key === 'Home' || event.key === 'End'))) {
    if (!expanded.value) {
      if (!request && debounce === undefined) schedule(props.modelValue, 0)
      if (request || debounce !== undefined) {
        event.preventDefault()
        pendingArrow = event.key === 'ArrowUp' ? 'ArrowUp' : 'ArrowDown'
      }
      return
    }
    event.preventDefault()
    const count = options.value.length
    highlighted.value = event.key === 'Home' ? 0 : event.key === 'End' ? count - 1 :
      highlighted.value < 0 ? (event.key === 'ArrowDown' ? 0 : count - 1) :
        (highlighted.value + (event.key === 'ArrowDown' ? 1 : count - 1)) % count
    void nextTick(() => { if (activeId.value) document.getElementById(activeId.value)?.scrollIntoView?.({ block: 'nearest' }) })
  } else if (event.key === 'Enter' && (expanded.value || request || debounce !== undefined)) {
    event.preventDefault()
    if (expanded.value && highlighted.value >= 0) choose(highlighted.value)
  }
}
watch(() => props.modelValue, value => {
  if (value !== currentValue) { currentValue = value; close() }
}, { flush: 'sync' })
watch(enabled, value => { if (!value) blur() }, { flush: 'sync' })
watch(() => props.suggest, () => close(), { flush: 'sync' })
watch(expanded, position, { flush: 'post' })
watch(options, position, { flush: 'post' })
let observer: ResizeObserver | undefined
onMounted(() => {
  window.addEventListener('resize', position)
  window.addEventListener('scroll', position, true)
  window.visualViewport?.addEventListener('resize', position)
  window.visualViewport?.addEventListener('scroll', position)
  if (typeof ResizeObserver !== 'undefined' && anchor.value) {
    observer = new ResizeObserver(position)
    observer.observe(anchor.value)
  }
})
onBeforeUnmount(() => {
  close()
  observer?.disconnect()
  window.removeEventListener('resize', position)
  window.removeEventListener('scroll', position, true)
  window.visualViewport?.removeEventListener('resize', position)
  window.visualViewport?.removeEventListener('scroll', position)
})
defineExpose({ focus: () => input.value?.focus() })
</script>

<template>
  <div ref="anchor" class="suggest-field">
    <input ref="input" v-bind="$attrs" class="suggest-field-input" type="text" role="combobox"
      autocomplete="off" aria-autocomplete="list" :aria-expanded="expanded" :aria-controls="listId"
      :aria-activedescendant="activeId" :value="modelValue" :disabled="disabled"
      @focus="focus" @click="reopen" @blur="blur" @input="change" @keydown="key"
      @compositionstart="composing = true; close()" @compositionend="composing = false; change($event)" />
    <ul v-show="expanded" :id="listId" ref="list" role="listbox" aria-label="Suggestions"
      class="suggest-field-list" :style="overlayStyle">
      <li v-for="(option, index) in options" :id="listId + '-' + index" :key="index" role="option"
        :aria-selected="highlighted === index" @mousedown.prevent @click="choose(index)">{{ option.label }}</li>
    </ul>
  </div>
</template>

<style scoped>
.suggest-field { min-width: 0; }
.suggest-field-input {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  height: 44px;
  padding: 8px 12px;
  font: inherit;
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--surface);
}
.suggest-field-input:focus-visible { outline: 3px solid var(--forest); outline-offset: 3px; }
.suggest-field-input:disabled { opacity: .65; cursor: default; }
.suggest-field-input[aria-invalid="true"] { border-color: var(--danger); }
.suggest-field-list {
  position: fixed;
  z-index: 30;
  box-sizing: border-box;
  overflow: auto;
  overscroll-behavior: contain;
  margin: 0;
  padding: 4px;
  list-style: none;
  background: var(--surface);
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 8px;
  box-shadow: var(--shadow-card);
}
.suggest-field-list li {
  display: flex;
  align-items: center;
  box-sizing: border-box;
  min-height: 44px;
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  overflow-wrap: anywhere;
}
.suggest-field-list li:hover, .suggest-field-list li[aria-selected="true"] { background: var(--sage-active); }
@media (forced-colors: active) {
  .suggest-field-list li[aria-selected="true"] { background: Highlight; color: HighlightText; }
}
</style>
