<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../localApi'
import type { InventoryClient } from '../packingQuantity'
import { householdCurrencies, isHouseholdCurrency } from '../householdCurrencies'
import CurrencyPicker from './ui/CurrencyPicker.vue'

const props = defineProps<{ inventory: InventoryClient }>()
const emit = defineEmits<{ editing: [boolean]; expired: [] }>()
const saved = shallowRef<LocalInventory['HouseholdSettings'] | null>(null)
const draft = ref('')
const loading = ref(false)
const saving = ref(false)
const readOnly = ref(false)
const error = ref('')
const notice = ref('')
const pending = shallowRef<{ code: LocalInventory['CurrencyCode']; version: number; key: string } | null>(null)
const canSave = computed(() => !!saved.value && !loading.value && !saving.value && !readOnly.value &&
  isHouseholdCurrency(draft.value) && draft.value !== saved.value.defaultCurrency)
let active = true
function accept(row: LocalInventory['HouseholdSettings']) {
  saved.value = row
  draft.value = row.defaultCurrency
}
function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    emit('expired')
    return true
  }
  return false
}
async function load(message = '') {
  loading.value = true
  error.value = ''
  notice.value = ''
  saved.value = null
  try {
    const result = await props.inventory.householdSettings()
    if (!active) return
    accept(result.data)
    notice.value = message
  } catch (cause) {
    if (active && !expired(cause)) error.value = 'Could not load currency.'
  } finally {
    if (active) loading.value = false
  }
}
async function save() {
  if (!canSave.value || !saved.value || !isHouseholdCurrency(draft.value)) return
  const code = draft.value
  const version = saved.value.version
  // Retry an ambiguous result with the exact same payload, version and key.
  const action = pending.value?.code === code && pending.value.version === version
    ? pending.value : { code, version, key: newActionKey() }
  pending.value = action
  saving.value = true
  emit('editing', true)
  error.value = ''
  notice.value = ''
  try {
    const result = await props.inventory.updateHouseholdSettings({ defaultCurrency: code }, version, action.key)
    if (!active) return
    accept(result.data)
    pending.value = null
    notice.value = 'Saved.'
  } catch (cause) {
    if (!active || expired(cause)) return
    if (cause instanceof LocalApiError && cause.status === 403) {
      readOnly.value = true
      pending.value = null
      draft.value = saved.value.defaultCurrency
    } else if (cause instanceof LocalApiError && cause.status === 412) {
      pending.value = null
      await load('Changed elsewhere. Reloaded.')
    } else {
      error.value = 'Save could not be confirmed. Retry or reload.'
    }
  } finally {
    if (active) { saving.value = false; emit('editing', false) }
  }
}
function reload() {
  pending.value = null
  void load()
}
onMounted(() => load())
onBeforeUnmount(() => { active = false; if (saving.value) emit('editing', false) })
</script>

<template>
  <section class="detail" aria-label="Default currency">
    <h2>Default currency</h2>
    <p class="subtle">This household</p>
    <p>Prefills new prices. Saved prices keep their own currency.</p>
    <p v-if="loading" role="status">Loading…</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="error && !saving" type="button" class="small-action" @click="reload">{{ saved ? 'Reload' : 'Retry' }}</button>
    <template v-if="saved">
      <div v-if="readOnly">
        <p><strong>{{ saved.defaultCurrency }}</strong></p>
        <p role="status">Only the owner can change this</p>
      </div>
      <form v-else aria-label="Default currency" @submit.prevent="save">
        <fieldset :disabled="saving || loading">
          <fieldset class="currency-choice" :disabled="!!pending">
            <CurrencyPicker id="household-currency" v-model="draft" :default-currency="saved.defaultCurrency" :allowed-codes="householdCurrencies" />
          </fieldset>
          <button type="submit" class="local-primary" :disabled="!canSave">{{ saving ? 'Saving…' : 'Save' }}</button>
        </fieldset>
      </form>
    </template>
  </section>
</template>

<style scoped>
fieldset { min-width: 0; display: grid; gap: 12px; }
fieldset :deep(.currency-field) { max-width: 240px; }
.currency-choice { margin: 0; }
.local-primary, .small-action { min-height: 44px; justify-self: start; }
</style>
