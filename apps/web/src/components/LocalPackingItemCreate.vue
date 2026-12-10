<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import { isCandidate, catalogueBasis, type CatalogueCreateClient, type PackingItem } from '../packingQuantity'
import type { QuantityBasis } from '../quantity'
import LocalQuantityBasis from './LocalQuantityBasis.vue'
import LocalModal from './LocalModal.vue'

const props = defineProps<{
  inventory: CatalogueCreateClient
  initialName: string
  initialUpc?: string
  lockUpc?: boolean
}>()
const emit = defineEmits<{ created: [PackingItem]; cancel: []; review: [string]; expired: [] }>()
const name = ref(props.initialName)
const upc = ref(props.initialUpc ?? '')
const category = ref('')
const basis = ref<QuantityBasis>('count')
const candidate = computed(() => isCandidate(props.inventory))
const busy = ref(false)
const blocked = ref(false)
const error = ref('')
const pending = shallowRef<{ body: LocalInventory['CreateCatalogueItem']; key: string; started: number; basis?: QuantityBasis } | null>(null)
const locked = computed(() => busy.value || !!pending.value || blocked.value)
let active = true

function cancel() {
  if (!locked.value) emit('cancel')
}
async function save() {
  if (busy.value || blocked.value) return
  error.value = ''
  const priorUncertain = !!pending.value
  if (pending.value) {
    const elapsed = Date.now() - pending.value.started
    if (elapsed < 0 || elapsed >= 23 * 60 * 60 * 1000) {
      blocked.value = true
      error.value = 'The safe retry window ended. Review existing definitions before creating another.'
      return
    }
  } else {
    const trimmed = name.value.trim()
    if (!trimmed) { error.value = 'Enter an item name.'; return }
    pending.value = {
      body: { name: trimmed, upc: upc.value.trim() || null, category: category.value.trim() || null },
      key: newActionKey(), started: Date.now(), basis: candidate.value ? basis.value : undefined,
    }
  }
  busy.value = true
  try {
    const operation = pending.value
    if (!operation) throw new Error('Missing create request')
    const inventory = props.inventory
    if (isCandidate(inventory) !== (operation.basis !== undefined)) throw new Error('Quantity contract changed.')
    const result = isCandidate(inventory)
      ? await inventory.createCatalogueItem({ ...operation.body, quantityUnit: operation.basis! }, operation.key)
      : await inventory.createCatalogueItem(operation.body, operation.key)
    if (!active) return
    const row = result.data
    if (row.groupId !== props.inventory.groupId || !row.id || row.name !== operation.body.name ||
        row.upc !== operation.body.upc || row.category !== operation.body.category ||
        (operation.basis !== undefined && catalogueBasis(row) !== operation.basis)) {
      blocked.value = true
      error.value = 'Creation response did not match the requested definition. Review existing definitions.'
      return
    }
    emit('created', row)
  } catch (cause) {
    if (!active) return
    const status = cause instanceof LocalApiError ? cause.status : undefined
    if (status === 401) { active = false; emit('expired'); return }
    if (priorUncertain || status === undefined || status >= 500 || status === 409) {
      blocked.value = status === 409
      error.value = 'Creation could not be confirmed. Retry the same request or review existing definitions.'
    } else {
      pending.value = null
      error.value = cause instanceof LocalApiError ? cause.message : 'Unable to create item.'
    }
  } finally { if (active) busy.value = false }
}
onBeforeUnmount(() => { active = false })
</script>
<template>
  <LocalModal title="Create catalogue item" :close-blocked="locked" @close="cancel">
    <p class="subtle">Create a definition only. Choose an existing match instead if this item is already defined. No inventory quantity is added by creating a definition.</p>
    <form class="quick-pack-create-form" @submit.prevent="save">
      <fieldset :disabled="locked">
        <label for="pack-create-name">Item name</label>
        <input id="pack-create-name" v-model="name" maxlength="200" required />
        <label for="pack-create-upc">UPC / barcode (optional)</label>
        <input id="pack-create-upc" v-model="upc" :readonly="lockUpc" maxlength="64" autocomplete="off" />
        <label for="pack-create-category">Category (optional)</label>
        <input id="pack-create-category" v-model="category" maxlength="200" />
        <LocalQuantityBasis v-if="candidate" v-model="basis" :disabled="locked" />
      </fieldset>
      <p v-if="error" role="alert">{{ error }}</p>
      <div class="local-form-actions">
        <button v-if="!blocked" type="submit" class="local-primary" :disabled="busy">{{ busy ? 'Creating…' : pending ? 'Retry same creation' : 'Create item' }}</button>
        <button v-if="!pending && !blocked" type="button" class="small-action" :disabled="busy" @click="cancel">Cancel creation</button>
        <button v-else type="button" class="small-action" :disabled="busy" @click="emit('review', name.trim())">Review existing definitions</button>
      </div>
      <p v-if="pending || blocked" class="subtle">Review discards the in-memory retry key. Search for the item before creating another.</p>
    </form>
  </LocalModal>
</template>
