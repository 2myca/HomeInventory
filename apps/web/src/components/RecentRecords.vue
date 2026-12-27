<script setup lang="ts">
import { computed, inject, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { roomGallery } from '../roomGallery'
import { findArtworkKey } from '../findArtwork'
import LocalIcon from './LocalIcon.vue'
import BoxPackingBadges from './BoxPackingBadges.vue'
import { useBoxPackingStates } from '../composables/useBoxPackingStates'
import { LocalApiError, type LocalInventory } from '../localApi'
import type { InventoryClient, PackingItem } from '../packingQuantity'

type Box = LocalInventory['Container']
type Location = LocalInventory['Location']
type Item = PackingItem
const props = withDefaults(defineProps<{
  boxes: Box[]; locations: Location[]; items: Item[]; allLocations: Location[]
  observedOrder?: readonly string[]; inventory?: InventoryClient; disabled?: boolean
  loading: boolean; unavailable: boolean; heading: string; limit?: number
  packingBusy?: boolean; packingError?: string
}>(), { limit: 5 })
const emit = defineEmits<{ box: [string]; location: [Location]; item: [Item]; retry: []; expired: [] }>()
defineSlots<{
  before?: (props: { imageFor: (record: Location) => string | null | undefined }) => unknown
  after?: (props: { imageFor: (record: Location) => string | null | undefined }) => unknown
}>()
const artwork = inject(findArtworkKey, null)
const allRecents = ref(false)
const recentSection = ref<HTMLElement | null>(null)
function viewRecent() { allRecents.value = !allRecents.value; recentSection.value?.focus() }
// Display-only artwork. These are not photos attached to inventory records.
function selectedRoom(id?: string | null) {
  const location = props.allLocations.find(row => row.id === id)
  return artwork?.room(location)?.gallery
}
// The live shell always supplies the inventory client. Fresh, account-scoped
// results supersede the detail-read cache, even when no image is returned.
const previews = shallowRef<LocalInventory['FindArtworkPreview'][]>([])
let generation = 0
watch(() => [props.loading, props.packingBusy, props.unavailable, props.packingError,
  props.locations, props.items, props.boxes] as const, async () => {
  const request = ++generation
  previews.value = []
  if (!props.inventory || props.loading || props.packingBusy ||
      (!props.locations.length && !props.items.length && !props.boxes.length)) return
  try {
    const { data } = await props.inventory.findArtwork()
    if (request === generation) previews.value = data
  } catch (cause) {
    if (request === generation && cause instanceof LocalApiError && cause.status === 401) emit('expired')
  }
}, { immediate: true })
onBeforeUnmount(() => { ++generation; previews.value = [] })
function preview(kind: LocalInventory['FindArtworkPreview']['kind'], record?: { id: string; version: number } | null) {
  return previews.value.find(row => row.kind === kind && row.id === record?.id && row.version === record?.version)
}
function thumbnail(kind: LocalInventory['FindArtworkPreview']['kind'], record?: { id: string; version: number } | null) {
  const row = preview(kind, record)
  return row?.thumbnail ? 'data:image/jpeg;base64,' + row.thumbnail : null
}
function roomFallback(kind: LocalInventory['FindArtworkPreview']['kind'], record?: { id: string; version: number } | null) {
  const key = preview(kind, record)?.roomGalleryKey
  return roomGallery.find(row => row.id === key)?.url ?? null
}
function locationImage(record: Location) {
  if (props.inventory) return thumbnail('location', record) ?? roomFallback('location', record)
  const room = artwork?.room(record)
  return room?.custom ?? artwork?.photo('location', record) ?? room?.gallery
}
function itemThumbnail(record: Item) { return props.inventory ? thumbnail('item', record) : artwork?.photo('item', record) }
function itemImage(record: Item) {
  return props.inventory ? thumbnail('item', record) ?? roomFallback('item', record) : artwork?.photo('item', record) ?? selectedRoom(artwork?.itemPlace(record))
}
type RecentRow =
  | { kind: 'container'; record: Box }
  | { kind: 'location'; record: Location }
  | { kind: 'catalogue'; record: Item }
function recentKey(row: RecentRow) { return row.kind + ':' + row.record.id }
const recents = computed(() => {
  // Merge the three already newest-first arrays. Confirmed session visits have
  // a known relative order; unobserved history has no cross-kind rank in the
  // API, so interleave its heads without inventing timestamps. Never reverse
  // the authoritative per-kind ordering.
  const queues: RecentRow[][] = [
    props.boxes.map(record => ({ kind: 'container', record })),
    props.locations.map(record => ({ kind: 'location', record })),
    props.items.map(record => ({ kind: 'catalogue', record })),
  ]
  const rank = new Map((props.observedOrder ?? []).map((key, index) => [key, index]))
  const result: RecentRow[] = []
  let next = 0
  while (queues.some(queue => queue.length)) {
    let selected = -1
    let best = Infinity
    for (let i = 0; i < queues.length; ++i) {
      const head = queues[i]?.[0]
      const known = head ? rank.get(recentKey(head)) : undefined
      if (known !== undefined && known < best) { selected = i; best = known }
    }
    if (selected < 0) {
      for (let i = 0; i < queues.length; ++i) {
        const index = (next + i) % queues.length
        if (queues[index]?.length) { selected = index; next = (index + 1) % queues.length; break }
      }
    }
    const row = queues[selected]?.shift()
    if (row) result.push(row)
    else break
  }
  return result
})
const limited = computed(() => allRecents.value ? recents.value : recents.value.slice(0, props.limit))
const states = useBoxPackingStates(() => props.inventory!, () => props.inventory ? limited.value.filter(row => row.kind === 'container').map(row => row.record.id) : [], () => emit('expired'))
function recentName(row: RecentRow) {
  return row.kind === 'container' ? 'Box ' + row.record.number + ' · ' + (row.record.label || 'Untitled box') : row.record.name
}
function recentIcon(row: RecentRow) { return row.kind === 'container' ? 'box' : row.kind === 'location' ? 'location' : 'items' }
function recentImage(row: RecentRow) {
  return row.kind === 'location' ? locationImage(row.record) : row.kind === 'catalogue' ? itemImage(row.record) : null
}
function openRecent(row: RecentRow) {
  if (row.kind === 'container') emit('box', row.record.id)
  else if (row.kind === 'location') emit('location', row.record)
  else emit('item', row.record)
}
</script>
<template>
    <p v-if="loading" role="status">Loading recent activity…</p>
    <p v-else-if="unavailable" role="alert">Recent activity could not be updated. <button type="button" class="comb-recent-retry" @click="emit('retry')">Retry</button></p>
    <slot name="before" :imageFor="locationImage" />
    <section v-if="recents.length && !unavailable" class="comb-recent-section" aria-label="Recent activity">
      <div class="find-section-heading"><h2>{{ heading }}</h2><button type="button" class="find-view-all" :aria-expanded="allRecents" @click="viewRecent">{{ allRecents ? 'Show less' : 'View all' }} →</button></div>
      <ul ref="recentSection" class="comb-home-recents" tabindex="-1" aria-label="Recent records">
        <li v-for="row in limited" :key="recentKey(row)">
          <button type="button" :disabled="disabled" :class="recentIcon(row) === 'items' ? 'item-art' : recentIcon(row) + '-art'" :data-recent-kind="row.kind" @click="openRecent(row)">
            <span class="comb-recent-type" :class="{ 'comb-recent-number': row.kind === 'container' }" aria-hidden="true">
              <template v-if="row.kind === 'container'">{{ row.record.number }}</template>
              <img v-else-if="recentImage(row)" :src="recentImage(row) || undefined" :class="['comb-recent-art', { 'find-recent-thumbnail': row.kind === 'catalogue' && itemThumbnail(row.record) }]" alt="" />
              <LocalIcon v-else :name="recentIcon(row)" />
            </span>
            <span class="comb-recent-name"><span>{{ recentName(row) }}</span><BoxPackingBadges v-if="row.kind === 'container'" :state="states[row.record.id]" /></span>
            <LocalIcon name="chevron-right" class="comb-recent-chevron" />
          </button>
        </li>
      </ul>
    </section>
    <slot name="after" :imageFor="locationImage" />
</template>
<style scoped>
.comb-recent-section { min-width: 0; }
.comb-recent-section h2 { font: 600 1.25rem/1.2 var(--font-display); margin: 0 0 8px; color: var(--color-ink); }
.comb-home-recents { list-style: none; margin: 4px 0 0; padding: 0 12px; background: var(--color-card); border-radius: var(--radius-md); box-shadow: var(--shadow-card); }
.comb-home-recents li + li { border-top: 1px solid var(--color-border); }
.comb-home-recents button { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 44px; padding: 8px 0; border: 0; background: transparent; color: var(--color-ink); font: inherit; text-align: left; }
.comb-home-recents button:hover:not(:disabled) { color: var(--color-primary); }
.comb-recent-type { display: grid; place-items: center; width: 44px; height: 44px; flex: none; overflow: hidden; border-radius: var(--radius-sm); color: var(--color-ink); background: var(--color-scan); }
.comb-recent-number { background: var(--color-pack); font: 600 1rem/1 var(--font-display); }
.comb-recent-name { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; flex: 1; overflow-wrap: anywhere; }
.comb-recent-chevron { width: 18px; height: 18px; flex: none; color: var(--color-secondary); }
.comb-home-recents:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 3px; }
.find-view-all { min-height: 44px; min-width: 44px; }
.comb-recent-art { width: 100%; height: 100%; object-fit: cover; }
.comb-recent-section button:disabled { opacity: .55; cursor: default; }
.comb-recent-section button:focus-visible, .comb-recent-retry:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 3px; }
.comb-recent-retry { min-height: 44px; min-width: 44px; }
@media (max-width: 700px) {
  .comb-home-recents { padding: 0 10px; }
}
</style>
