<script setup lang="ts">
import { computed, inject, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { roomGallery } from '../../roomGallery'
import { findArtworkKey } from '../../findArtwork'
import LocalIcon from '../LocalIcon.vue'
import BoxPackingBadges from '../BoxPackingBadges.vue'
import { useBoxPackingStates } from '../../composables/useBoxPackingStates'
import combMark from '../../assets/brand/comb-mark.svg'
import { workspaces } from '../../workspaces'
import { LocalApiError, type LocalInventory } from '../../localApi'
import type { InventoryClient, PackingItem } from '../../packingQuantity'
type Box = LocalInventory['Container']
type Location = LocalInventory['Location']
type Item = PackingItem
const props = defineProps<{ packingBox: Box | null; packingBusy: boolean; packingError: string; preferences: LocalInventory['WorkspacePreferences'] | null; boxes: Box[]; locations: Location[]; allLocations: Location[]; items: Item[]; observedOrder?: readonly string[]; loading: boolean; unavailable: boolean; disabled?: boolean; inventory?: InventoryClient }>()
const emit = defineEmits<{ box: [string]; location: [Location]; item: [Item]; find: []; scan: []; pack: []; locations: []; items: []; retry: []; settings: []; resumePacking: []; retryPacking: []; workspace: ['pantry' | 'make-sell']; expired: [] }>()
const artwork = inject(findArtworkKey, null)
type Workspace = { id: (typeof workspaces)[number]['id']; available: boolean }
function isVisible(workspace: Workspace) {
  return workspace.id === 'storage' || (workspace.available && props.preferences !== null && !props.preferences.disabledWorkspaces.includes(workspace.id))
}
const visible = computed(() => workspaces.filter(isVisible))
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
  props.packingBox, props.locations, props.items, props.boxes] as const, async () => {
  const request = ++generation
  previews.value = []
  if (!props.inventory || props.loading || props.packingBusy ||
      (!props.packingBox && !props.locations.length && !props.items.length && !props.boxes.length)) return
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
function boxImage(record: Box) {
  return props.inventory ? thumbnail('box', record) ?? roomFallback('box', record) : artwork?.photo('box', record) ?? selectedRoom(record.locationId)
}
function locationImage(record: Location) {
  if (props.inventory) return thumbnail('location', record) ?? roomFallback('location', record)
  const room = artwork?.room(record)
  return room?.custom ?? artwork?.photo('location', record) ?? room?.gallery
}
function itemImage(record: Item) {
  return props.inventory ? thumbnail('item', record) ?? roomFallback('item', record) : artwork?.photo('item', record) ?? selectedRoom(artwork?.itemPlace(record))
}
function itemThumbnail(record: Item) { return props.inventory ? thumbnail('item', record) : artwork?.photo('item', record) }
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
const limited = computed(() => allRecents.value ? recents.value : recents.value.slice(0, 5))
const states = useBoxPackingStates(() => props.inventory!, () => props.inventory ? limited.value.filter(row => row.kind === 'container').map(row => row.record.id) : [], () => emit('expired'))
function recentName(row: RecentRow) {
  return row.kind === 'container' ? 'Box ' + row.record.number + ' · ' + (row.record.label || 'Untitled box') : row.record.name
}
function recentIcon(row: RecentRow) { return row.kind === 'container' ? 'box' : row.kind === 'location' ? 'location' : 'items' }
function recentImage(row: RecentRow) {
  return row.kind === 'container' ? boxImage(row.record) : row.kind === 'location' ? locationImage(row.record) : itemImage(row.record)
}
function openRecent(row: RecentRow) {
  if (row.kind === 'container') emit('box', row.record.id)
  else if (row.kind === 'location') emit('location', row.record)
  else emit('item', row.record)
}
</script>
<template>
  <section class="comb-home" aria-label="Home">
    <div class="comb-home-actions" role="group" aria-label="Home actions">
      <button type="button" :disabled="disabled" class="comb-home-action comb-find-action" @click="emit('find')"><LocalIcon name="search" /><strong>Find</strong><span>Where is it?</span></button>
      <button type="button" :disabled="disabled" class="comb-home-action comb-scan-action" @click="emit('scan')"><LocalIcon name="qr" /><strong>Scan</strong><span>Box, shelf or barcode</span></button>
      <button type="button" :disabled="disabled" class="comb-home-action comb-pack-action" @click="emit('pack')"><LocalIcon name="box" /><strong>Pack</strong><span>Fill a box</span></button>
    </div>
    <p v-if="packingBusy" role="status">Loading packing status…</p>
    <p v-else-if="packingError" role="alert">{{ packingError }} <button type="button" @click="emit('retryPacking')">Refresh status</button></p>
    <button v-else-if="packingBox" class="comb-resume packing-art" type="button" :disabled="disabled" @click="emit('resumePacking')">
      <img :src="boxImage(packingBox) || combMark" alt="" />
      <span><strong>Resume packing</strong><span>Box {{ packingBox.number }} · {{ packingBox.label || 'Untitled box' }}</span></span>
      <LocalIcon name="chevron-right" />
    </button>
    <p v-if="loading" role="status">Loading recent activity…</p>
    <p v-else-if="unavailable" role="alert">Recent activity could not be updated. <button type="button" @click="emit('retry')">Retry</button></p>
    <section v-if="recents.length && !unavailable" aria-label="Recent activity">
      <div class="find-section-heading"><h2>Continue where you left off</h2><button type="button" class="find-view-all" :aria-expanded="allRecents" @click="viewRecent">{{ allRecents ? 'Show less' : 'View all' }} →</button></div>
      <ul ref="recentSection" class="comb-home-recents" tabindex="-1" aria-label="Recent records">
        <li v-for="row in limited" :key="recentKey(row)">
          <button type="button" :disabled="disabled" :class="recentIcon(row) === 'items' ? 'item-art' : recentIcon(row) + '-art'" :data-recent-kind="row.kind" @click="openRecent(row)">
            <LocalIcon :name="recentIcon(row)" class="comb-recent-type" />
            <span class="comb-recent-name">{{ recentName(row) }}<BoxPackingBadges v-if="row.kind === 'container'" :state="states[row.record.id]" /></span>
            <img v-if="recentImage(row)" :src="recentImage(row) || undefined" :class="['comb-recent-art', { 'find-recent-thumbnail': row.kind === 'catalogue' && itemThumbnail(row.record) }]" alt="" />
            <LocalIcon name="chevron-right" class="comb-recent-chevron" />
          </button>
        </li>
      </ul>
    </section>
    <section v-if="visible.some(workspace => workspace.id !== 'storage')" aria-label="Workspaces">
      <h2>Workspaces</h2>
      <div class="find-workspaces comb-workspaces">
        <template v-for="workspace in visible" :key="workspace.id">
          <button v-if="workspace.id === 'pantry' || workspace.id === 'make-sell'" type="button" :disabled="disabled" class="comb-workspace-shortcut" :aria-label="workspace.name" @click="emit('workspace', workspace.id)">
            <LocalIcon :name="workspace.id" /><span><strong>{{ workspace.name }}</strong><span>{{ workspace.id === 'pantry' ? 'See what is in your pantry' : 'Manage things you make and sell' }}</span></span><LocalIcon name="chevron-right" />
          </button>
        </template>
      </div>
    </section>
  </section>
</template>
<style scoped>
.comb-home { display: grid; gap: 18px; margin-top: 16px; }
.comb-home h2 { font-size: 1.1rem; margin: 0 0 8px; color: var(--color-ink); }
.comb-home-actions { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.comb-home-action { display: flex; flex-direction: column; align-items: flex-start; justify-content: center; gap: 5px; min-width: 0; min-height: 100px; padding: 12px; border: 0; border-radius: var(--radius-md); font: inherit; text-align: left; box-shadow: var(--shadow-card); }
.comb-home-action strong { font-family: var(--font-display); font-size: 1.25rem; }
.comb-home-action span { font-size: .82rem; overflow-wrap: anywhere; }
.comb-find-action { background: var(--color-primary); color: var(--color-card); }
.comb-find-action:hover { background: var(--color-primary-hover); }
.comb-scan-action { background: var(--color-scan); color: var(--color-ink); }
.comb-scan-action:hover { background: var(--color-scan-hover); }
.comb-pack-action { background: var(--color-pack); color: var(--color-ink); }
.comb-resume, .comb-workspace-shortcut { display: flex; gap: 12px; align-items: center; min-height: 64px; padding: 12px; border: 1px solid var(--color-border); border-radius: var(--radius-md); color: var(--color-ink); background: var(--color-card); box-shadow: var(--shadow-card); font: inherit; text-align: left; }
.comb-resume img { width: 54px; height: 54px; object-fit: contain; border-radius: var(--radius-sm); }
.comb-resume > span, .comb-workspace-shortcut > span { flex: 1; display: grid; gap: 4px; min-width: 0; overflow-wrap: anywhere; }
.comb-resume > span > span, .comb-workspace-shortcut > span > span { color: var(--color-secondary); font-size: .85rem; }
.comb-workspaces { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.comb-home-recents { list-style: none; margin: 4px 0 0; padding: 0 12px; background: var(--color-card); border-radius: var(--radius-md); box-shadow: var(--shadow-card); }
.comb-home-recents li + li { border-top: 1px solid var(--color-border); }
.comb-home-recents button { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 44px; padding: 6px 0; border: 0; background: transparent; color: var(--color-ink); font: inherit; text-align: left; }
.comb-home-recents button:hover:not(:disabled) { color: var(--color-primary); }
.comb-recent-type { width: 22px; height: 22px; color: var(--color-primary); }
.comb-recent-name { min-width: 0; flex: 1; overflow-wrap: anywhere; }
.comb-recent-chevron { width: 18px; height: 18px; color: var(--color-secondary); }
.comb-home-recents:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 3px; }
.find-view-all { min-height: 44px; }
.comb-recent-art { width: 28px; height: 28px; object-fit: cover; border-radius: var(--radius-sm); flex-shrink: 0; }
.comb-home button:disabled { opacity: .55; cursor: default; }
.comb-home button:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 3px; }
@media (max-width: 700px) {
  .comb-home { margin-top: 6px; gap: 14px; }
  .comb-home-actions { gap: 6px; }
  .comb-home-action { min-height: 88px; padding: 8px; }
  .comb-home-action strong { font-size: 1.1rem; }
  .comb-home-action span { font-size: .75rem; }
  .comb-home-recents { padding: 0 10px; }
  .comb-workspaces { grid-template-columns: 1fr; }
}
</style>
