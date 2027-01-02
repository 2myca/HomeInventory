<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import SelectField from './SelectField.vue'
import SearchField from './SearchField.vue'

const props = defineProps<{
  id: string
  modelValue: string
  defaultCurrency?: string
  allowedCodes?: readonly string[]
  active?: boolean
  externalLabel?: boolean
  describedBy?: string
  disabled?: boolean
}>()
const emit = defineEmits<{ 'update:modelValue': [string] }>()
const select = ref<InstanceType<typeof SelectField> | null>(null)
const picker = ref<InstanceType<typeof SearchField> | null>(null)
const more = ref(false)
const query = ref('')
const common = ['CAD', 'USD', 'EUR', 'GBP', 'AUD', 'NZD', 'JPY', 'CHF', 'MXN']
const names = new Intl.DisplayNames(['en'], { type: 'currency' })
const all = Intl.supportedValuesOf('currency')
const available = computed(() => props.allowedCodes ?? all)
const options = computed(() => [...new Set([
  ...(props.defaultCurrency && !common.includes(props.defaultCurrency) ? [props.defaultCurrency] : []),
  ...common.filter(code => !props.allowedCodes || available.value.includes(code)), props.modelValue,
])])
const moreOptions = computed(() => {
  const term = query.value.trim().toLowerCase()
  return available.value.map(code => ({ id: code, label: code, detail: names.of(code) }))
    .filter(option => (option.id + ' ' + option.detail).toLowerCase().includes(term))
})
function close(restoreFocus = true) {
  more.value = false
  query.value = ''
  if (restoreFocus) void nextTick(() => select.value?.focus())
}
function choose(code: string) {
  if (props.disabled) return
  if (!options.value.includes(code) && !available.value.includes(code)) return
  emit('update:modelValue', code)
  close()
}
function change(event: Event) {
  if (props.disabled) return
  const element = event.target as HTMLSelectElement
  if (element.value === 'more') {
    element.value = props.modelValue
    query.value = ''
    more.value = true
    void nextTick(() => picker.value?.focus())
  } else choose(element.value)
}
watch(() => props.active, value => { if (value === false) close(false) })
watch(() => props.disabled, value => { if (value) close(false) })
</script>

<template>
  <div class="currency-field">
    <label v-if="!externalLabel" :for="id">Currency</label>
    <SelectField :id="id" ref="select" :value="modelValue" :disabled="disabled" :aria-describedby="describedBy" @change="change">
      <option v-for="code in options" :key="code" :value="code">{{ code }}</option>
      <option value="more">More currencies…</option>
    </SelectField>
  </div>
  <div v-if="more" class="currency-search">
    <SearchField :id="id + '-search'" ref="picker" label="Search currencies" :query="query" :options="moreOptions"
      :selected-id="modelValue" placeholder="Code or currency name" @query="query = $event" @choose="choose" />
    <button type="button" class="small-action" aria-label="Cancel currency search" @click="close()">Cancel</button>
  </div>
</template>

<style scoped>
.currency-field { display: grid; gap: 6px; min-width: 0; }
.currency-search { grid-column: 1 / -1; display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; align-items: end; }
.currency-search > button { min-height: 44px; }
</style>
