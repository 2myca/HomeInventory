<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
defineProps<{ title: string }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement | null>(null)
let previous: HTMLElement | null = null
onMounted(() => {
  previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
  const node = dialog.value
  if (!node) return
  if (typeof node.showModal === 'function') node.showModal()
  else node.setAttribute('open', '')
})
onBeforeUnmount(() => {
  if (dialog.value?.open && typeof dialog.value.close === 'function') dialog.value.close()
  if (previous?.isConnected) previous.focus()
})
</script>
<template>
  <dialog ref="dialog" class="local-modal" aria-modal="true" aria-labelledby="local-modal-title" @cancel.prevent="emit('close')">
    <header><h2 id="local-modal-title">{{ title }}</h2><button type="button" class="small-action" aria-label="Close dialog" autofocus @click="emit('close')">×</button></header>
    <slot />
  </dialog>
</template>
