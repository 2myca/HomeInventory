<script setup lang="ts">
import { computed, inject, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import HomePlaces from './HomePlaces.vue'
import helloBee from '../../assets/brand/characters/comb-bee-hello.webp'
import { usePackingStore } from '../../stores/packing'
import { roomGallery } from '../../roomGallery'
import { findArtworkKey } from '../../findArtwork'
import LocalIcon from '../LocalIcon.vue'
import BoxPackingBadges from '../BoxPackingBadges.vue'
import { useBoxPackingStates } from '../../composables/useBoxPackingStates'
import { workspaces } from '../../workspaces'
import { LocalApiError, type LocalInventory } from '../../localApi'
import type { InventoryClient, PackingItem } from '../../packingQuantity'
type Box = LocalInventory['Container']
type Location = LocalInventory['Location']
type Item = PackingItem
const props = defineProps<{ packingBusy: boolean; packingError: string; preferences: LocalInventory['WorkspacePreferences'] | null; boxes: Box[]; locations: Location[]; allLocations: Location[]; items: Item[]; observedOrder?: readonly string[]; loading: boolean; unavailable: boolean; disabled?: boolean; inventory?: InventoryClient }>()
const emit = defineEmits<{ box: [string]; location: [Location]; item: [Item]; pack: []; resumePacking: []; locations: []; items: []; retry: []; settings: []; retryPacking: []; workspace: ['pantry' | 'make-sell']; expired: [] }>()
const artwork = inject(findArtworkKey, null)
const packingStore = usePackingStore()
const packingCount = computed(() => packingStore.session?.boxes.length ?? 0)
const places = computed(() => props.allLocations.filter(location => location.parentId === null))
const hour = new Date().getHours()
const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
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
const emptyHome = computed(() => !props.loading && !props.unavailable && !recents.value.length && !props.allLocations.length)
const limited = computed(() => allRecents.value ? recents.value : recents.value.slice(0, 5))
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
  <section class="comb-home" aria-label="Home">
    <div class="comb-home-greeting">
      <svg class="comb-home-honeycomb" viewBox="0 0 230 180" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true" focusable="false">
        <path d="M0 0 40-23 80 0v46L40 69 0 46ZM80 0l40-23 40 23v46l-40 23-40-23ZM160 0l40-23 40 23v46l-40 23-40-23ZM40 69l40-23 40 23v46l-40 23-40-23ZM120 69l40-23 40 23v46l-40 23-40-23ZM200 69l40-23 40 23v46l-40 23-40-23Z" />
      </svg>
      <div class="comb-home-greeting-copy">
        <p class="comb-greeting-time">{{ greeting }}</p>
        <h2>{{ emptyHome ? 'Welcome to Comb' : "Let's find a home for everything." }}</h2>
        <p v-if="emptyHome" class="comb-welcome-copy">Add your rooms and shelves, then start packing.</p>
        <div v-if="packingCount || places.length" class="comb-greeting-chips">
          <button v-if="packingCount" type="button" :disabled="disabled || packingBusy || packingStore.screenOpen" @click="emit('resumePacking')">{{ packingCount }} {{ packingCount === 1 ? 'box' : 'boxes' }} packing</button>
          <button v-if="places.length" type="button" :disabled="disabled" @click="emit('locations')">{{ places.length }} {{ places.length === 1 ? 'place' : 'places' }}</button>
        </div>
        <div v-if="emptyHome" class="comb-welcome-actions">
          <button type="button" :disabled="disabled" @click="emit('locations')">Set up places</button>
          <button type="button" :disabled="disabled" @click="emit('pack')">Start packing</button>
        </div>
      </div>
      <img :src="helloBee" class="comb-home-bee" alt="" width="140" height="140" />
    </div>
    <p v-if="packingBusy" role="status">Loading packing status…</p>
    <p v-else-if="packingError" role="alert">{{ packingError }} <button type="button" @click="emit('retryPacking')">Refresh status</button></p>
    <p v-if="loading" role="status">Loading recent activity…</p>
    <p v-else-if="unavailable" role="alert">Recent activity could not be updated. <button type="button" @click="emit('retry')">Retry</button></p>
    <HomePlaces v-if="places.length" :places="places" :all-locations="allLocations" :image-for="locationImage" :disabled="disabled"
      @location="emit('location', $event)" @locations="emit('locations')" />
    <section v-if="recents.length && !unavailable" aria-label="Recent activity">
      <div class="find-section-heading"><h2>Pick up where you left off</h2><button type="button" class="find-view-all" :aria-expanded="allRecents" @click="viewRecent">{{ allRecents ? 'Show less' : 'View all' }} →</button></div>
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
    <section v-if="visible.some(workspace => workspace.id !== 'storage')" aria-label="Workspaces">
      <h2>Workspaces</h2>
      <div class="comb-workspaces">
        <template v-for="workspace in visible" :key="workspace.id">
          <button v-if="workspace.id === 'pantry' || workspace.id === 'make-sell'" type="button" :disabled="disabled" class="comb-workspace-shortcut" :class="workspace.id" :aria-label="workspace.name" @click="emit('workspace', workspace.id)">
            <span class="comb-workspace-icon"><LocalIcon :name="workspace.id" /></span><span class="comb-workspace-copy"><strong>{{ workspace.name }}</strong><span>{{ workspace.id === 'pantry' ? 'See what is in your pantry' : 'Manage things you make and sell' }}</span></span><LocalIcon name="chevron-right" />
          </button>
        </template>
      </div>
    </section>
  </section>
</template>
<style scoped>
.comb-home { display: grid; gap: 18px; margin-top: 16px; min-width: 0; }
.comb-home h2 { font: 600 1.25rem/1.2 var(--font-display); margin: 0 0 8px; color: var(--color-ink); }
.comb-home-greeting { position: relative; isolation: isolate; overflow: hidden; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 24px; border-radius: 28px; background: var(--color-primary); color: var(--color-surface); }
.comb-home-honeycomb { position: absolute; inset: 0 0 auto auto; width: 230px; height: 180px; color: var(--color-scan); opacity: .18; z-index: -1; pointer-events: none; }
.comb-home-greeting-copy { min-width: 0; }
.comb-home-greeting .comb-greeting-time { margin: 0 0 6px; color: var(--color-scan); font-weight: 600; }
.comb-home-greeting h2 { color: var(--color-surface); font-size: clamp(1.5rem, 3vw, 2rem); max-width: 25ch; margin: 0; }
.comb-home-bee { flex: none; width: 140px; height: 140px; object-fit: contain; }
.comb-greeting-chips, .comb-welcome-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.comb-home-greeting button { min-height: 44px; min-width: 44px; border: 0; border-radius: 24px; padding: 6px 14px; font: inherit; font-weight: 600; }
.comb-greeting-chips button { background: rgba(255, 255, 255, .10); color: var(--color-surface); }
.comb-greeting-chips button:hover:not(:disabled) { background: rgba(255, 255, 255, .16); }
.comb-home-greeting button:focus-visible { outline: 3px solid var(--color-scan); outline-offset: 3px; }
.comb-welcome-copy { margin: 8px 0 0; }
.comb-welcome-actions button { background: var(--color-scan); color: var(--color-ink); }
.comb-welcome-actions button:last-child { background: var(--color-pack); }
.comb-workspace-shortcut { display: flex; gap: 12px; align-items: center; min-height: 64px; padding: 12px; border: 0; border-radius: var(--radius-md); color: var(--color-ink); background: #EEF7D6; font: inherit; text-align: left; }
.comb-workspace-shortcut.make-sell { background: #FDF0D7; }
.comb-workspace-icon { display: grid; place-items: center; flex: none; width: 44px; height: 44px; border-radius: var(--radius-sm); background: var(--color-scan); }
.make-sell .comb-workspace-icon { background: var(--color-pack); }
.comb-workspace-copy { flex: 1; display: grid; gap: 4px; min-width: 0; overflow-wrap: anywhere; }
.comb-workspace-copy > span { color: var(--color-ink); font-size: .85rem; }
.comb-workspaces { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.comb-home-recents { list-style: none; margin: 4px 0 0; padding: 0 12px; background: var(--color-card); border-radius: var(--radius-md); box-shadow: var(--shadow-card); }
.comb-home-recents li + li { border-top: 1px solid var(--color-border); }
.comb-home-recents button { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 44px; padding: 8px 0; border: 0; background: transparent; color: var(--color-ink); font: inherit; text-align: left; }
.comb-home-recents button:hover:not(:disabled) { color: var(--color-primary); }
.comb-recent-type { display: grid; place-items: center; width: 44px; height: 44px; flex: none; overflow: hidden; border-radius: var(--radius-sm); color: var(--color-ink); background: var(--color-scan); }
.comb-recent-number { background: var(--color-pack); font: 600 1rem/1 var(--font-display); }
.comb-recent-name { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; flex: 1; overflow-wrap: anywhere; }
.comb-recent-chevron { width: 18px; height: 18px; flex: none; color: var(--color-secondary); }
.comb-home-recents:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 3px; }
.find-view-all { min-height: 44px; }
.comb-recent-art { width: 100%; height: 100%; object-fit: cover; }
.comb-home button:disabled { opacity: .55; cursor: default; }
.comb-home button:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 3px; }
.comb-home .comb-home-greeting button:focus-visible { outline-color: var(--color-scan); }
@media (max-width: 700px) {
  .comb-home { margin-top: 6px; gap: 14px; }
  .comb-home-greeting { padding: 16px; align-items: flex-start; gap: 8px; }
  .comb-home-greeting h2 { font-size: 1.5rem; }
  .comb-home-bee { width: 84px; height: 84px; }
  .comb-home-honeycomb { width: 160px; height: 125px; }
  .comb-home-recents { padding: 0 10px; }
  .comb-workspaces { grid-template-columns: 1fr; }
}
</style>
