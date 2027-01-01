<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { LocalInventory } from '../localApi'
import { householdCurrencies, isHouseholdCurrency } from '../householdCurrencies'
import { settingLevel, settingText } from '../settingsCopy'
import CurrencyPicker from './ui/CurrencyPicker.vue'
import SelectField from './ui/SelectField.vue'

type Setting = LocalInventory['Setting']
type Value = LocalInventory['SetSetting']['value']
const props = defineProps<{
  setting: Setting
  busy: boolean
  retry?: { value: Value }
}>()
const emit = defineEmits<{ save: [Value] }>()
const id = computed(() => 'setting-' + props.setting.key)
const label = computed(() => settingText(props.setting.labelKey))
const description = computed(() => settingText(props.setting.descriptionKey))
// This screen does not edit global settings. A household tab edits the
// household level; other tabs edit the most specific non-global level.
const level = computed(() => settingLevel(props.setting))
const higher = computed(() => {
  const index = props.setting.levels.findIndex(row => row.level === level.value?.level)
  return index > 0 ? props.setting.levels.slice(0, index) : []
})
const lockedAbove = computed(() => higher.value.find(row => row.locked))
const readOnly = computed(() => !level.value?.canChange)
const disabled = computed(() => props.busy || readOnly.value)
const canReset = computed(() => !readOnly.value && level.value?.value !== null &&
  higher.value.some(row => row.value !== null))
const sourceLabel: Record<Setting['source'], string> = {
  default: 'App default', global: 'Instance default', household: 'Household default', user: 'Personal default',
}
const sourceNote = computed(() => {
  const source = props.setting.source
  if (source === level.value?.level) return ''
  const value = typeof props.setting.value === 'boolean' ? (props.setting.value ? 'On' : 'Off') : props.setting.value
  return sourceLabel[source] + ': ' + value
})
const lockNote = computed(() => lockedAbove.value?.level === 'global' ? 'Locked by the instance'
  : lockedAbove.value?.level === 'household' ? 'Locked by the household' : readOnly.value ? 'Read-only' : '')

const describedBy = computed(() => [id.value + '-description', sourceNote.value && id.value + '-source', lockNote.value && id.value + '-lock'].filter(Boolean).join(' '))

const draft = ref<Value>(props.setting.value)
function syncDraft() {
  const value = !readOnly.value && props.retry?.value != null ? props.retry.value : props.setting.value
  draft.value = props.setting.valueType === 'number' ? String(value) : value
}
watch([() => props.setting, () => props.retry], syncDraft, { immediate: true })
const textDraft = computed(() => String(draft.value ?? ''))
const parsed = computed<Value | undefined>(() => {
  const limits = props.setting.constraints
  switch (props.setting.valueType) {
    case 'bool': return typeof draft.value === 'boolean' ? draft.value : undefined
    case 'currency': return typeof draft.value === 'string' && isHouseholdCurrency(draft.value) ? draft.value : undefined
    case 'enum': return typeof draft.value === 'string' && limits.values?.includes(draft.value) ? draft.value : undefined
    case 'string': return textDraft.value && textDraft.value.trim() === textDraft.value &&
      (limits.maxLength === undefined || [...textDraft.value].length <= limits.maxLength) ? textDraft.value : undefined
    case 'number': {
      const text = textDraft.value.trim()
      if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(text)) return undefined
      const number = Number(text)
      return Number.isFinite(number) && (limits.min === undefined || number >= limits.min) &&
        (limits.max === undefined || number <= limits.max) ? number : undefined
    }
  }
})
const dirty = computed(() => props.setting.valueType === 'number'
  ? textDraft.value !== String(props.setting.value)
  : draft.value !== props.setting.value)
const invalid = computed(() => dirty.value && parsed.value === undefined)
function save() {
  if (!disabled.value && dirty.value && parsed.value !== undefined && parsed.value !== props.setting.value)
    emit('save', parsed.value)
}
function reset() {
  if (!disabled.value && canReset.value) emit('save', null)
}
</script>

<template>
  <form class="workspace-setting-row generated-setting-row" :aria-label="label" @submit.prevent="save">
    <div class="setting-copy">
      <label :for="id"><strong>{{ label }}</strong></label>
      <small :id="id + '-description'">{{ description }}</small>
      <small v-if="sourceNote" :id="id + '-source'">{{ sourceNote }}</small>
      <small v-if="lockNote" :id="id + '-lock'">{{ lockNote }}</small>
      <small v-if="retry && !readOnly" role="status">{{ retry.value === null ? 'Reset not saved. Try again.' : 'Choice not saved. Review and save again.' }}</small>
    </div>
    <div class="setting-control">
      <input v-if="setting.valueType === 'bool'" :id="id" type="checkbox" role="switch" class="local-switch"
        :checked="draft === true" :disabled="disabled" :aria-describedby="describedBy"
        @change="draft = ($event.target as HTMLInputElement).checked" />
      <SelectField v-else-if="setting.valueType === 'enum'" :id="id" :value="textDraft" :disabled="disabled"
        :aria-describedby="describedBy" @change="draft = ($event.target as HTMLSelectElement).value">
        <option v-for="option in setting.constraints.values" :key="option" :value="option">{{ option }}</option>
      </SelectField>
      <CurrencyPicker v-else-if="setting.valueType === 'currency'" :id="id" :model-value="textDraft"
        :default-currency="String(setting.value)" :allowed-codes="householdCurrencies" :disabled="disabled"
        external-label :described-by="describedBy" @update:model-value="draft = $event" />
      <input v-else :id="id" type="text" :inputmode="setting.valueType === 'number' ? 'decimal' : undefined"
        :maxlength="setting.valueType === 'string' ? setting.constraints.maxLength : undefined"
        :value="textDraft" :disabled="disabled" :aria-invalid="invalid || undefined" :aria-describedby="describedBy"
        @input="draft = ($event.target as HTMLInputElement).value" />
      <small v-if="invalid" role="alert">{{ setting.valueType === 'number'
        ? 'Enter a number' + (setting.constraints.min !== undefined ? ' from ' + setting.constraints.min : '') +
          (setting.constraints.max !== undefined ? ' up to ' + setting.constraints.max : '') + '.'
        : 'Enter a valid value.' }}</small>
      <div v-if="!readOnly && (dirty || canReset)" class="setting-actions">
        <button v-if="dirty" type="submit" class="small-action" :disabled="disabled || invalid || parsed === setting.value" :aria-label="'Save ' + label">Save</button>
        <button v-if="canReset" type="button" class="small-action" :disabled="disabled" :aria-label="'Reset ' + label" @click="reset">Reset</button>
      </div>
    </div>
  </form>
</template>

<style scoped>
.generated-setting-row { gap: 12px; align-items: start; margin: 0; }
.setting-copy { min-width: 0; flex: 1; align-self: center; overflow-wrap: anywhere; }
.setting-control { display: grid; justify-items: end; gap: 6px; min-width: 0; width: min(45%, 220px); }
.setting-control :deep(.currency-field), .setting-control :deep(.currency-search), .setting-control > input:not(.local-switch) { width: 100%; min-width: 0; }
.setting-control :deep(.currency-search) { grid-template-columns: minmax(0, 1fr); }
.setting-control > input:not(.local-switch) { box-sizing: border-box; min-height: 44px; font: inherit; padding: 8px 12px; color: var(--ink); background: var(--surface); border: 1px solid var(--line); border-radius: 8px; }
.setting-control > input:not(.local-switch):focus-visible { outline: 3px solid var(--forest); outline-offset: 3px; }
.setting-control > input[aria-invalid="true"] { border-color: var(--danger); }
.setting-control:has(.currency-search) { width: min(55%, 340px); }
.setting-control .local-switch { height: 44px; border: 9px solid var(--color-card); width: 62px; margin: 0; }
.setting-control .local-switch:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 2px; }
.setting-actions { display: flex; gap: 6px; flex-wrap: wrap; justify-content: end; }
.setting-actions button { min-height: 44px; }
.setting-control small { text-align: right; }
@media (max-width: 700px) {
  .setting-control { width: 42%; }
  .generated-setting-row:has(.currency-search) { flex-wrap: wrap; }
  .generated-setting-row:has(.currency-search) .setting-copy, .setting-control:has(.currency-search) { flex-basis: 100%; width: 100%; }
}
</style>
