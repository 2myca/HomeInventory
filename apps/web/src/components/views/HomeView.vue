<script setup lang="ts">
import { computed, inject, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { roomGallery } from '../../roomGallery'
import { findArtworkKey } from '../../findArtwork'
import LocalIcon from '../LocalIcon.vue'
import combMark from '../../assets/brand/comb-mark.svg'
import { workspaces } from '../../workspaces'
import { LocalApiError, type LocalInventory } from '../../localApi'
import type { InventoryClient, PackingItem } from '../../packingQuantity'
type Box = LocalInventory['Container']
type Location = LocalInventory['Location']
type Item = PackingItem
const props = defineProps<{ packing: LocalInventory['PackingContinuation'] | null; packingBusy: boolean; packingError: string; preferences: LocalInventory['WorkspacePreferences'] | null; boxes: Box[]; locations: Location[]; allLocations: Location[]; items: Item[]; loading: boolean; unavailable: boolean; disabled?: boolean; inventory?: InventoryClient }>()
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
  props.packing?.box, props.locations, props.items, props.boxes] as const, async () => {
  const request = ++generation
  previews.value = []
  if (!props.inventory || props.loading || props.packingBusy ||
      (!props.packing?.box && !props.locations.length && !props.items.length && !props.boxes.length)) return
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
const hasRecents = computed(() => props.boxes.length + props.locations.length + props.items.length > 0)
const phone = ref(window.innerWidth <= 700)
function resize() { phone.value = window.innerWidth <= 700 }
onMounted(() => window.addEventListener('resize', resize))
onBeforeUnmount(() => window.removeEventListener('resize', resize))
// Round-robin available types: a compact five-row phone preview, without inventing a cross-type timestamp.
const limited = computed(() => {
  if (allRecents.value) return { boxes: props.boxes, locations: props.locations, items: props.items }
  if (!phone.value) return { boxes: props.boxes.slice(0, 5), locations: props.locations.slice(0, 5), items: props.items.slice(0, 5) }
  const result = { boxes: [] as Box[], locations: [] as Location[], items: [] as Item[] }
  let count = 0
  for (let i = 0; count < 5 && i < Math.max(props.boxes.length, props.locations.length, props.items.length); ++i) {
    const box = props.boxes[i], location = props.locations[i], item = props.items[i]
    if (box && count < 5) { result.boxes.push(box); ++count }
    if (location && count < 5) { result.locations.push(location); ++count }
    if (item && count < 5) { result.items.push(item); ++count }
  }
  return result
})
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
    <button v-else-if="packing?.box" class="comb-resume packing-art" type="button" :disabled="disabled" @click="emit('resumePacking')">
      <img :src="boxImage(packing.box) || combMark" alt="" />
      <span><strong>Resume packing</strong><span>Box {{ packing.box.number }} · {{ packing.box.label || 'Untitled box' }}</span></span>
      <LocalIcon name="chevron-right" />
    </button>
    <p v-if="loading" role="status">Loading recent activity…</p>
    <p v-else-if="unavailable" role="alert">Recent activity could not be updated. <button type="button" @click="emit('retry')">Retry</button></p>
    <section v-if="hasRecents && !unavailable" aria-label="Recent activity">
      <div class="find-section-heading"><h2>Continue where you left off</h2><button type="button" class="find-view-all" :aria-expanded="allRecents" @click="viewRecent">{{ allRecents ? 'Show less' : 'View all' }} →</button></div>
      <div ref="recentSection" class="find-recents comb-home-recents" tabindex="-1" role="group" aria-label="Recent records">
        <section v-if="limited.boxes.length"><h3><LocalIcon name="box" /> Recent boxes</h3><button v-for="row in limited.boxes" :key="row.id" type="button" :disabled="disabled" @click="emit('box', row.id)"><img v-if="boxImage(row)" :src="boxImage(row) || undefined" class="comb-recent-art" alt="" /><LocalIcon v-else class="find-recent-icon" name="box" /><span class="find-recent-label">Box {{ row.number }} · {{ row.label || 'Untitled box' }}</span><LocalIcon name="chevron-right" /></button></section>
        <section v-if="limited.locations.length"><h3><LocalIcon name="location" /> Recent locations</h3><button v-for="row in limited.locations" :key="row.id" type="button" :disabled="disabled" class="location-art" @click="emit('location', row)"><img v-if="locationImage(row)" :src="locationImage(row) || undefined" class="comb-recent-art" alt="" /><LocalIcon v-else class="find-recent-icon" name="location" /><span class="find-recent-label">{{ row.name }}</span><LocalIcon name="chevron-right" /></button></section>
        <section v-if="limited.items.length"><h3><LocalIcon name="items" /> Recent items</h3><button v-for="row in limited.items" :key="row.id" type="button" :disabled="disabled" class="item-art" @click="emit('item', row)"><img v-if="itemImage(row)" :class="['comb-recent-art', { 'find-recent-thumbnail': itemThumbnail(row) }]" :src="itemImage(row) || undefined" alt="" /><LocalIcon v-else class="find-recent-icon" name="items" /><span class="find-recent-label">{{ row.name }}</span><LocalIcon name="chevron-right" /></button></section>
      </div>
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
.comb-home-recents { margin-top: 4px; }
.comb-home-recents button, .find-view-all { min-height: 44px; }
.comb-recent-art { width: 36px; height: 36px; object-fit: cover; border-radius: var(--radius-sm); flex-shrink: 0; }
.comb-home button:disabled { opacity: .55; cursor: default; }
.comb-home button:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 3px; }
@media (max-width: 700px) {
  .comb-home { margin-top: 6px; gap: 14px; }
  .comb-home-actions { gap: 6px; }
  .comb-home-action { min-height: 88px; padding: 8px; }
  .comb-home-action strong { font-size: 1.1rem; }
  .comb-home-action span { font-size: .75rem; }
  .comb-home-recents { gap: 4px; }
  .comb-home-recents section { padding: 7px 10px; }
  .comb-workspaces { grid-template-columns: 1fr; }
}
</style>
