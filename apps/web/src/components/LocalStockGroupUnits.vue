<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, useId } from 'vue'
import { rowMarkers, useModuleStates } from '../workspaces'
import { LocalApiError } from '../localApi'
import { isCounted, quantityText, type InventoryClient, type PackingMatch } from '../packingQuantity'
import { displayGroupLabel, countAmount, exactAnchor, initialMembers, moreMembers, unitRows, type Member } from '../stockDetailGroups'
const props = defineProps<{ row: PackingMatch; inventory: InventoryClient; disabled?: boolean }>()
const emit = defineEmits<{ edit: [Member, number?]; view: [string]; expired: []; review: [] }>()
const modules = useModuleStates()
const listId = useId()
const unitList = ref<HTMLOListElement | null>(null)
const open = ref(false)
const busy = ref(false)
const error = ref('')
const members = shallowRef<Member[]>([])
const total = ref(0)
const limit = ref(50)
const counted = computed(() => isCounted(props.row.placement.quantity))
const available = computed(() => counted.value ? members.value.reduce((sum, member) => sum + countAmount(member.quantity), 0) : members.value.length)
const units = computed(() => counted.value ? unitRows(members.value, limit.value) :
  members.value.slice(0, limit.value).map((member, index) => ({ member, number: index + 1 })))
const more = computed(() => members.value.length < total.value || available.value > limit.value)
let active = true
onBeforeUnmount(() => { active = false })
async function toggle() {
  if (open.value) { open.value = false; return }
  open.value = true
  if (members.value.length) return
  busy.value = true
  error.value = ''
  try {
    const exact = await exactAnchor(props.row, props.inventory)
    if (!active) return
    members.value = initialMembers(exact)
    total.value = exact.displayGroup?.memberCount ?? 0
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = 'Units unavailable. Reload to review.'
  } finally { if (active) busy.value = false }
}
async function showMore() {
  const previous = units.value.length
  busy.value = true
  error.value = ''
  try {
    if (units.value.length >= available.value && members.value.length < total.value) {
      const next = await moreMembers(props.row, props.inventory, members.value, total.value)
      if (!active) return
      members.value = next
    }
    limit.value += 50
    await nextTick()
    if (active) unitList.value?.children[previous]?.querySelector<HTMLElement>('button')?.focus()
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = 'Units unavailable. Reload to review.'
  } finally { if (active) busy.value = false }
}
</script>
<template>
  <div class="stock-group-units">
    <button type="button" class="small-action" :aria-expanded="open" :aria-controls="listId"
      :aria-label="(open ? 'Hide ' : 'Show ') + (counted ? 'units, ' : 'records, ') + displayGroupLabel(row)" :disabled="disabled || busy" @click="toggle">
      {{ (open ? 'Hide ' : 'Show ') + (counted ? 'units' : 'records') }}
    </button>
    <div v-show="open" :id="listId">
      <p v-if="busy" role="status">Loading units…</p>
      <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="emit('review')">Reload</button></p>
      <ol v-if="units.length" ref="unitList" class="stock-unit-list" :aria-label="(counted ? 'Units, ' : 'Records, ') + displayGroupLabel(row)">
        <li v-for="unit in units" :key="unit.number">
          <span>{{ counted ? 'Unit ' + unit.number : quantityText(unit.member.quantity) }}</span>
          <span v-for="pill in rowMarkers(modules, unit.member)" :key="pill.key" class="item-use-pill" :class="'item-use-' + pill.key">{{ pill.label }}</span>
          <button type="button" class="small-action" :disabled="disabled || !!error"
            :aria-label="'Edit details, ' + displayGroupLabel(row) + (counted ? ', unit ' : ', record ') + unit.number" @click="emit('edit', unit.member, counted ? unit.number : undefined)">Edit details</button>
          <button type="button" class="small-action" :disabled="disabled || !!error"
            :aria-label="'View stock record, ' + displayGroupLabel(row) + (counted ? ', unit ' : ', record ') + unit.number" @click="emit('view', unit.member.placementId)">View</button>
        </li>
      </ol>
      <button v-if="more && !error" type="button" class="small-action" :disabled="disabled || busy"
        :aria-label="'Show more, ' + displayGroupLabel(row)" @click="showMore">Show more</button>
    </div>
  </div>
</template>
<style scoped>
.stock-group-units { margin-top: 8px; }
.stock-unit-list { list-style: none; padding: 0 0 0 12px; margin: 6px 0; border-left: 2px solid var(--color-border); }
.stock-unit-list li { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 6px 0; border-bottom: 1px solid var(--color-border); }
.stock-unit-list li > span:first-child { flex: 1; min-width: 60px; font-weight: 600; }
.item-use-pill { border-radius: 999px; padding: 4px 10px; font-size: .85rem; font-weight: 600; color: var(--color-ink); }
.item-use-sale { background: var(--color-pack); }
.item-use-household { background: var(--color-scan); }
.small-action { min-height: 44px; }
</style>
