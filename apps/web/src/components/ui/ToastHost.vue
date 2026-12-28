<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { useToastStore } from '../../stores/toasts'

const toast = useToastStore()
const hovered = ref(false)
const focused = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let remaining = 0
let started = 0

function pause() {
  if (timer === undefined) return
  clearTimeout(timer)
  timer = undefined
  remaining = Math.max(0, remaining - (Date.now() - started))
}

function resume() {
  const entry = toast.current
  if (!entry || entry.persistent || hovered.value || focused.value || timer !== undefined) return
  started = Date.now()
  timer = setTimeout(() => {
    timer = undefined
    toast.dismiss(entry.id)
  }, remaining)
}

watch(() => toast.current?.id, () => {
  pause()
  const timeout = toast.current?.timeout ?? 5000
  remaining = Number.isFinite(timeout) ? Math.max(0, timeout) : 5000
  focused.value = false
  hovered.value = false
  resume()
}, { immediate: true })

watch([hovered, focused], () => {
  if (hovered.value || focused.value) pause()
  else resume()
}, { flush: 'sync' })

function focusOut(event: FocusEvent) {
  const next = event.relatedTarget
  focused.value = next instanceof Node && (event.currentTarget as HTMLElement).contains(next)
}

async function perform(id: number) {
  try {
    await toast.runAction(id)
  } catch {
    toast.show({ message: 'Could not complete the action.' })
  }
}

onBeforeUnmount(pause)
</script>

<template>
  <span class="comb-toast-announcement" role="status" aria-live="polite" aria-atomic="true">{{ toast.current?.message ?? '' }}</span>
  <div v-if="toast.current" :key="toast.current.id" class="comb-toast"
    @mouseenter="hovered = true" @mouseleave="hovered = false"
    @focusin="focused = true" @focusout="focusOut">
    <span>{{ toast.current.message }}</span>
    <button v-if="toast.current.action" type="button" class="comb-toast-action"
      @click="perform(toast.current.id)">{{ toast.current.action.label }}</button>
    <button type="button" class="comb-toast-dismiss" aria-label="Dismiss notification"
      @click="toast.dismiss(toast.current.id)">×</button>
  </div>
</template>

<style scoped>
.comb-toast-announcement { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0; }
.comb-toast { position: fixed; right: 16px; bottom: calc(16px + var(--comb-toast-offset, 0px)); z-index: 100; max-width: min(440px, calc(100% - 32px)); display: flex; align-items: center; gap: 8px; padding: 8px 12px; border: 1px solid var(--color-border); border-radius: var(--radius-md); background: var(--color-card); color: var(--color-ink); box-shadow: var(--shadow-card); overflow-wrap: anywhere; }
.comb-toast button { min-width: 44px; min-height: 44px; flex-shrink: 0; padding: 4px 8px; border: 1px solid var(--color-border); border-radius: var(--radius-sm); background: var(--color-card); color: var(--color-primary); }
.comb-toast button:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 2px; }
.comb-toast-action { font-weight: 700; }
.comb-toast-dismiss { font-size: 1.25rem; }
@media (max-width: 700px) {
  .comb-toast { left: 16px; right: 16px; bottom: calc(var(--mobile-nav-space, 0px) + var(--comb-toast-offset, 0px) + 12px); max-width: none; }
}
</style>
