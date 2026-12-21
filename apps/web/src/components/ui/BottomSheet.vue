<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'

const props = defineProps<{ open: boolean; title?: string; labelledby?: string; closeBlocked?: boolean; packingNavigation?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const titleId = useId()
const dialog = ref<HTMLDialogElement | null>(null)
let opener: HTMLElement | null = null
let dragStart: { id: number; y: number } | null = null

function requestClose() {
  if (props.open && !props.closeBlocked) emit('close')
}

function restoreFocus() {
  if (opener?.isConnected) opener.focus()
  opener = null
}

function syncDialog() {
  const node = dialog.value
  if (!node) return
  if (props.open && !node.open) {
    opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    if (typeof node.showModal === 'function') node.showModal()
    else node.setAttribute('open', '')
    // Also supports the jsdom dialog fallback used by the existing LocalModal.
    if (!node.contains(document.activeElement)) node.focus()
  } else if (!props.open && node.open) {
    if (typeof node.close === 'function') node.close()
    else node.removeAttribute('open')
    dragStart = null
    restoreFocus()
  }
}

function nativeClose() {
  if (!props.open || dialog.value?.open) return
  if (props.closeBlocked) syncDialog()
  else {
    emit('close')
    restoreFocus()
  }
}

function backdrop(event: MouseEvent) {
  const node = dialog.value
  if (!node || event.target !== node) return
  const bounds = node.getBoundingClientRect()
  if (event.clientX < bounds.left || event.clientX > bounds.right ||
      event.clientY < bounds.top || event.clientY > bounds.bottom) requestClose()
}

function startDrag(event: PointerEvent) {
  if (props.closeBlocked || event.button !== 0) return
  dragStart = { id: event.pointerId, y: event.clientY }
  const handle = event.currentTarget as HTMLElement
  handle.setPointerCapture?.(event.pointerId)
}

function endDrag(event: PointerEvent) {
  const start = dragStart
  dragStart = null
  if (start && start.id === event.pointerId && event.clientY - start.y >= 72) requestClose()
}

onMounted(syncDialog)
watch(() => props.open, async () => { await nextTick(); syncDialog() })
watch(() => props.closeBlocked, blocked => { if (blocked) dragStart = null })
onBeforeUnmount(() => {
  if (dialog.value?.open) {
    if (typeof dialog.value.close === 'function') dialog.value.close()
    else dialog.value.removeAttribute('open')
  }
  restoreFocus()
})
</script>

<template>
  <dialog ref="dialog" class="comb-sheet" tabindex="-1" aria-modal="true"
    :aria-labelledby="labelledby || (title ? titleId : undefined)"
    :aria-label="!labelledby && !title ? 'Options' : undefined"
    :data-close-blocked="closeBlocked ? 'true' : undefined"
    :data-packing-navigation="packingNavigation ? 'true' : undefined"
    @cancel.prevent="requestClose" @close="nativeClose" @click="backdrop">
    <div class="comb-sheet-handle" aria-hidden="true" @pointerdown="startDrag"
      @pointerup="endDrag" @pointercancel="dragStart = null"><span /></div>
    <header class="comb-sheet-heading">
      <h2 v-if="title" :id="titleId">{{ title }}</h2>
      <button type="button" class="comb-sheet-close" aria-label="Close dialog"
        :disabled="closeBlocked" @click="requestClose">×</button>
    </header>
    <div class="comb-sheet-content">
      <p v-if="closeBlocked" role="status">Finish saving, retry, or review the current record before closing.</p>
      <slot />
    </div>
  </dialog>
</template>

<style scoped>
.comb-sheet {
  box-sizing: border-box;
  width: min(520px, calc(100% - 32px));
  max-height: 90vh;
  max-height: 90dvh;
  padding: 0;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-lg);
  color: var(--color-ink);
  background: var(--color-card);
  overflow: hidden;
}
.comb-sheet[open] { display: flex; flex-direction: column; }
.comb-sheet::backdrop { background: color-mix(in srgb, var(--color-ink) 50%, transparent); }
.comb-sheet-heading { display: flex; align-items: center; justify-content: space-between; padding: 12px 16px; gap: 12px; }
.comb-sheet-heading h2 { margin: 0; font-size: 1.25rem; }
.comb-sheet-close { margin-left: auto; min-width: 44px; min-height: 44px; background: var(--color-card); color: var(--color-ink); border: 1px solid var(--color-border); border-radius: var(--radius-sm); font-size: 1.5rem; }
.comb-sheet-close:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 2px; }
.comb-sheet-content { min-height: 0; overflow: auto; overscroll-behavior: contain; padding: 0 16px 16px; }
.comb-sheet-handle { display: none; }
@media (max-width: 700px) {
  .comb-sheet { width: 100%; max-width: 100%; margin: auto 0 0; border-radius: var(--radius-lg) var(--radius-lg) 0 0; padding-bottom: env(safe-area-inset-bottom, 0px); }
  .comb-sheet-handle { display: grid; place-items: center; min-height: 44px; flex-shrink: 0; touch-action: none; }
  .comb-sheet-handle span { width: 40px; height: 4px; border-radius: 4px; background: var(--color-secondary); }
  .comb-sheet-heading { padding-top: 0; }
  @media (prefers-reduced-motion: no-preference) {
    .comb-sheet[open] { animation: comb-sheet-enter 160ms ease-out; }
    @keyframes comb-sheet-enter { from { transform: translateY(100%); } to { transform: translateY(0); } }
  }
}
</style>
