<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, useId } from 'vue'
import { LocalApiError } from '../localApi'
import { countedOne, isCounted, quantityText, sameQuantity, type InventoryClient, type PackingMatch } from '../packingQuantity'
import { displayGroupLabel, countAmount, exactAnchor, initialMembers, moreMembers, unitRows, validateExact, type Exact, type Member } from '../stockDetailGroups'
import { detailUnitText } from '../unitText'
import { dateLabels } from '../dateText'

const props = defineProps<{ row: PackingMatch; inventory: InventoryClient; expandable: boolean; disabled?: boolean }>()
const emit = defineEmits<{ expired: []; review: [] }>()
const listId = useId()
const unitList = ref<HTMLOListElement | null>(null)
const open = ref(false)
const busy = ref(false)
const error = ref('')
const choice = ref('')
const members = shallowRef<Member[]>([])
const exactRows = shallowRef(new Map<string, { row: Exact; label?: string }>())
const total = ref(0)
const limit = ref(50)
const counted = computed(() => isCounted(props.row.placement.quantity))
const available = computed(() => counted.value ? members.value.reduce((sum, member) => sum + countAmount(member.quantity), 0) : members.value.length)
const units = computed(() => counted.value ? unitRows(members.value, limit.value) :
  members.value.slice(0, limit.value).map((member, index) => ({ member, number: index + 1 })))
const more = computed(() => members.value.length < total.value || available.value > limit.value)
let active = true
onBeforeUnmount(() => { active = false })

// The group page only carries identity, quantity and intended use. Resolve
// at most one page of exact members (not one request per counted unit).
async function describeMembers(next: Member[], anchor?: Exact) {
  const result = new Map(exactRows.value)
  const missing = next.filter(member => !result.has(member.placementId))
  for (let i = 0; i < missing.length && active; i += 6) {
    await Promise.all(missing.slice(i, i + 6).map(async member => {
      const row = anchor?.placement.id === member.placementId ? anchor : (await props.inventory.placementInformation(member.placementId)).data
      validateExact(row, props.row, member, props.inventory)
      let serial: string | undefined
      let purchaseDate = row.purchasedOn
      if (countedOne(member.quantity)) {
        const { data } = await props.inventory.placementAsset(member.placementId)
        if (data.placementId !== member.placementId || data.version !== row.placement.version || !sameQuantity(data.quantity, member.quantity))
          throw new Error('Stock changed')
        serial = data.asset?.serialNumber ?? undefined
        if (!serial && !purchaseDate && !(row.details ?? []).some(detail => !detail.archived)) {
          const { data: purchase } = await props.inventory.purchaseWarranty(member.placementId)
          if (purchase.placementId !== member.placementId || purchase.version !== row.placement.version || purchase.assetId !== (data.asset?.id ?? null))
            throw new Error('Stock changed')
          purchaseDate = purchase.purchase?.purchaseDate
        }
      }
      const values = (row.details ?? []).filter(detail => !detail.archived && !(detail.kind === 'yes_no' && detail.value === false))
        .map(detail => detail.kind === 'yes_no' ? detail.label : detailUnitText(detail))
      const label = serial ? 'Serial ' + serial : values.length ? values.join(' · ') : purchaseDate ? dateLabels(purchaseDate).absolute : undefined
      result.set(member.placementId, { row, label })
    }))
  }
  if (active) exactRows.value = result
}
function memberName(unit: { member: Member; number: number }) {
  return exactRows.value.get(unit.member.placementId)?.label || (counted.value ? 'Item ' + unit.number : quantityText(unit.member.quantity))
}
async function expand() {
  if (open.value || busy.value || !props.expandable) return
  open.value = true
  if (members.value.length) return
  busy.value = true
  error.value = ''
  try {
    const exact = await exactAnchor(props.row, props.inventory)
    if (!active) return
    const next = initialMembers(exact)
    await describeMembers(next, exact)
    if (!active) return
    members.value = next
    total.value = exact.displayGroup?.memberCount ?? 0
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = 'Items unavailable. Reload to review.'
  } finally { if (active) busy.value = false }
}
function toggle() {
  if (open.value) { open.value = false; choice.value = ''; return }
  void expand()
}
function choose(action: string) {
  choice.value = action
  void expand()
}
async function showMore() {
  const previous = units.value.length
  busy.value = true
  error.value = ''
  try {
    if (units.value.length >= available.value && members.value.length < total.value) {
      const next = await moreMembers(props.row, props.inventory, members.value, total.value)
      if (!active) return
      await describeMembers(next)
      if (!active) return
      members.value = next
    }
    limit.value += 50
    await nextTick()
    if (active) unitList.value?.children[previous]?.querySelector<HTMLElement>('button')?.focus()
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = 'Items unavailable. Reload to review.'
  } finally { if (active) busy.value = false }
}
</script>
<template>
  <div class="stock-group-units">
    <slot :open="open" :toggle="toggle" :controls="listId" :choose="choose" :busy="busy" />
    <div v-if="expandable" v-show="open" :id="listId">
      <p v-if="choice" class="subtle" role="status">Choose an item to {{ choice }} using its menu.</p>
      <p v-if="busy" role="status">Loading items…</p>
      <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="emit('review')">Reload</button></p>
      <ol v-if="units.length" ref="unitList" class="stock-unit-list" :aria-label="'Items, ' + displayGroupLabel(row)">
        <li v-for="unit in units" :key="unit.number">
          <slot v-if="exactRows.has(unit.member.placementId)" name="member" :member="unit.member" :number="counted ? unit.number : undefined"
            :label="memberName(unit)" :exact="exactRows.get(unit.member.placementId)!.row" :disabled="disabled || !!error" />
        </li>
      </ol>
      <button v-if="more && !error" type="button" class="small-action" :disabled="disabled || busy"
        :aria-label="'Show more, ' + displayGroupLabel(row)" @click="showMore">Show more</button>
    </div>
  </div>
</template>
<style scoped>
.stock-unit-list { list-style: none; padding: 0 0 0 8px; margin: 6px 0 0 10px; border-left: 2px solid var(--color-border); }
.stock-unit-list li { padding: 5px 0; border-top: 1px solid var(--color-border); }
.small-action { min-height: 44px; }
</style>
