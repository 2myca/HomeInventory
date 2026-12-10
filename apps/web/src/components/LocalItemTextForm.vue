<script setup lang="ts">
import LocalModal from './LocalModal.vue'
import { onBeforeUnmount, ref } from 'vue'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { InventoryClient } from '../packingQuantity'

const props = defineProps<{
  original: Pick<LocalInventory['ItemInformation'], 'item' | 'description' | 'notes'>
  inventory: Pick<InventoryClient, 'updateItemText'>
}>()
const emit = defineEmits<{ saved: []; review: []; cancel: []; expired: [] }>()
const description = ref(props.original.description ?? '')
const notes = ref(props.original.notes ?? '')
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
let active = true

const clean = (value: string) => value.trim() || null

async function save() {
  if (busy.value || blocked.value) return
  const body: LocalInventory['UpdateItemText'] = {}
  if (clean(description.value) !== props.original.description) body.description = clean(description.value)
  if (clean(notes.value) !== props.original.notes) body.notes = clean(notes.value)
  if (!Object.keys(body).length) {
    error.value = 'No changes to save.'
    return
  }
  if (description.value.length > 500 || notes.value.length > 500) {
    error.value = 'Use at most 500 characters per field.'
    return
  }
  busy.value = true
  error.value = ''
  try {
    await props.inventory.updateItemText(props.original.item.id, body, props.original.item.version)
    if (active) emit('saved')
  } catch (cause) {
    if (!active) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === 401) {
      active = false
      emit('expired')
    } else if (status === undefined || status >= 500 || status === 409 || status === 412 || status === 428) {
      blocked.value = true
      error.value = 'Save could not be confirmed or the item changed. Review the current item before editing again.'
    } else {
      error.value = status === 413 ? 'The request is too large. Shorten the text and try again.'
        : cause instanceof LocalApiError ? cause.message : 'Unable to save.'
    }
  } finally {
    if (active) busy.value = false
  }
}
onBeforeUnmount(() => { active = false })
</script>

<template>
  <LocalModal :title="'Edit description &amp; notes'" :close-blocked="busy || blocked" @close="emit('cancel')">
  <section class="detail local-container-form">
    <h2>Edit description &amp; notes</h2>
    <p class="subtle">For {{ original.item.name }}. These fields are shared household information for the catalogue definition, not a specific stock record. Do not enter private or gift information.</p>
    <form aria-label="Edit description and notes" @submit.prevent="save">
      <fieldset :disabled="busy || blocked">
        <label for="item-description">Description (optional)</label>
        <textarea id="item-description" v-model="description" maxlength="500" rows="4" />
        <label for="item-notes">Catalogue notes (optional)</label>
        <textarea id="item-notes" v-model="notes" maxlength="500" rows="4" />
        <p class="subtle">Up to 500 characters per field. Clear a field to remove its text. Stock and placement notes are not changed.</p>
      </fieldset>
      <p v-if="error" role="alert" class="alert">{{ error }}</p>
      <div class="local-form-actions">
        <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy">{{ busy ? 'Saving…' : 'Save' }}</button>
        <button v-if="!blocked" type="button" class="small-action" :disabled="busy" @click="emit('cancel')">Cancel</button>
        <button v-else type="button" class="small-action" :disabled="busy" @click="emit('review')">Review current item</button>
      </div>
    </form>
  </section>
  </LocalModal>
</template>
