<script setup lang="ts">
import { nextTick, onMounted, onBeforeUnmount, ref, useId } from 'vue'
const props = defineProps<{ title: string; closeBlocked?: boolean; packingNavigation?: boolean; fullscreenOnPhone?: boolean; closeOnBackdrop?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const titleId = useId()
const dialog = ref<HTMLDialogElement | null>(null)
let previous: HTMLElement | null = null
function requestClose() {
  if (!props.closeBlocked) emit('close')
}
// Native modal backdrops retarget pointer events to the dialog itself.
let backdropPress = false
function outside(event: MouseEvent) {
  const rect = dialog.value?.getBoundingClientRect()
  return !!rect && (event.clientX < rect.left || event.clientX >= rect.right ||
    event.clientY < rect.top || event.clientY >= rect.bottom)
}
function pointerDown(event: PointerEvent) {
  backdropPress = !!props.closeOnBackdrop && event.target === dialog.value && outside(event)
}
function backdropClick(event: MouseEvent) {
  if (backdropPress && event.target === dialog.value && outside(event)) requestClose()
  backdropPress = false
}
onMounted(async () => {
  previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
  // Child mounted hooks run before their parents. Let an enclosing sheet
  // open first so this dialog is placed above it in the browser's top layer.
  await nextTick()
  const node = dialog.value
  if (!node) return // The component may have unmounted while waiting.
  if (typeof node.showModal === 'function') node.showModal()
  else {
    node.setAttribute('open', '')
    node.querySelector<HTMLElement>('button:not(:disabled), input:not(:disabled)')?.focus()
  }
})
onBeforeUnmount(() => {
  if (dialog.value?.open && typeof dialog.value.close === 'function') dialog.value.close()
  if (previous?.isConnected) previous.focus()
})
</script>
<template>
  <dialog ref="dialog" class="local-modal" :class="{ 'local-modal--fullscreen-on-phone': fullscreenOnPhone }" aria-modal="true" :aria-labelledby="titleId" :data-close-blocked="closeBlocked ? 'true' : undefined" :data-packing-navigation="packingNavigation ? 'true' : undefined" @cancel.stop.prevent="requestClose" @pointerdown="pointerDown" @click="backdropClick">
    <header><h2 :id="titleId">{{ title }}</h2><button type="button" class="small-action" aria-label="Close dialog" :disabled="closeBlocked" autofocus @click="requestClose">×</button></header>
    <p v-if="closeBlocked" class="subtle" role="status">Finish saving, retry, or review the current record before closing.</p>
    <div v-if="fullscreenOnPhone" class="local-modal-content"><slot /></div>
    <slot v-else />
  </dialog>
</template>
