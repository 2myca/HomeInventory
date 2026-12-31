<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { dateLabels } from '../../dateText'

const props = withDefaults(defineProps<{ value?: string | null; absolute?: boolean; fallback?: string }>(), {
  absolute: false, fallback: 'Not recorded',
})
const now = ref(new Date())
let timer: ReturnType<typeof setInterval> | undefined
// Keep a long-open screen current across midnight.
onMounted(() => { timer = setInterval(() => { now.value = new Date() }, 60_000) })
onBeforeUnmount(() => { if (timer !== undefined) clearInterval(timer) })
const labels = computed(() => props.value ? dateLabels(props.value, now.value) : null)
const relative = computed(() => props.absolute ? null : labels.value?.relative ?? null)
const actual = ref(false)
const visible = computed(() => actual.value || !relative.value ? labels.value?.absolute : relative.value)
const accessible = computed(() => relative.value && labels.value
  ? actual.value ? labels.value.absolute + ', ' + relative.value : relative.value + ', ' + labels.value.absolute
  : visible.value)
const hovered = ref(false)
const focused = ref(false)
const dismissed = ref(false)
const alignEnd = ref(false)
const below = ref(false)
let touch = false
const showTooltip = computed(() => !!relative.value && !actual.value && !dismissed.value && (hovered.value || focused.value))

function position(event: Event) {
  const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
  alignEnd.value = rect.left + 200 > window.innerWidth
  below.value = rect.top < 56
}
function enter(event: PointerEvent) {
  if (event.pointerType === 'touch') return
  position(event)
  hovered.value = true
  dismissed.value = false
}
function leave() {
  hovered.value = false
  if (!focused.value) dismissed.value = false
}
function focus(event: FocusEvent) {
  if (touch) return
  position(event)
  focused.value = true
  dismissed.value = false
}
function blur() {
  focused.value = false
  touch = false
  if (!hovered.value) dismissed.value = false
}
function pointerDown(event: PointerEvent) {
  touch = event.pointerType === 'touch'
  if (touch) { hovered.value = false; focused.value = false }
}
function toggle() {
  actual.value = !actual.value
  dismissed.value = true
}
function escape(event: KeyboardEvent) {
  if (!showTooltip.value) return
  dismissed.value = true
  event.stopPropagation()
  event.preventDefault()
}
watch(() => props.value, () => { actual.value = false; dismissed.value = false })
</script>

<template>
  <time v-if="labels" :datetime="value ?? undefined">
    <button v-if="relative" type="button" class="date-toggle" :aria-label="accessible"
      @pointerenter="enter" @pointerleave="leave" @pointerdown="pointerDown"
      @focus="focus" @blur="blur" @keydown.esc="escape" @click="toggle">
      {{ visible }}
      <span v-if="showTooltip" class="date-tooltip" :class="{ 'align-end': alignEnd, below }" role="tooltip" aria-hidden="true">{{ labels.absolute }}</span>
    </button>
    <template v-else>{{ labels.absolute }}</template>
  </time>
  <template v-else>{{ fallback }}</template>
</template>

<style scoped>
.date-toggle {
  position: relative;
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  max-width: 100%;
  border: 0;
  padding: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: start;
  text-decoration: underline dotted;
  text-underline-offset: 3px;
  cursor: pointer;
}
.date-toggle:focus-visible { outline: 3px solid var(--forest); outline-offset: 2px; }
.date-toggle .date-tooltip {
  position: absolute;
  z-index: 5;
  inset-inline-start: 0;
  bottom: 100%;
  padding: 6px 9px;
  width: max-content;
  max-width: calc(100vw - 24px);
  border-radius: 6px;
  background: var(--ink);
  color: var(--surface);
  font-size: 13px;
  font-weight: normal;
  text-decoration: none;
  box-shadow: 0 2px 6px #0003;
}
.date-tooltip.align-end { inset-inline-start: auto; inset-inline-end: 0; }
.date-tooltip.below { bottom: auto; top: 100%; }
</style>
