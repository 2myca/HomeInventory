<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, useId } from 'vue'
const props = defineProps<{ title: string; closeBlocked?: boolean; packingNavigation?: boolean; fullscreenOnPhone?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const titleId = useId()
const dialog = ref<HTMLDialogElement | null>(null)
let previous: HTMLElement | null = null
function requestClose() {
  if (!props.closeBlocked) emit('close')
}
onMounted(() => {
  previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
  const node = dialog.value
  if (!node) return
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
  <dialog ref="dialog" class="local-modal" :class="{ 'local-modal--fullscreen-on-phone': fullscreenOnPhone }" aria-modal="true" :aria-labelledby="titleId" :data-close-blocked="closeBlocked ? 'true' : undefined" :data-packing-navigation="packingNavigation ? 'true' : undefined" @cancel.prevent="requestClose">
    <header><h2 :id="titleId">{{ title }}</h2><button type="button" class="small-action" aria-label="Close dialog" :disabled="closeBlocked" autofocus @click="requestClose">×</button></header>
    <p v-if="closeBlocked" class="subtle" role="status">Finish saving, retry, or review the current record before closing.</p>
    <div v-if="fullscreenOnPhone" class="local-modal-content"><slot /></div>
    <slot v-else />
  </dialog>
</template>
