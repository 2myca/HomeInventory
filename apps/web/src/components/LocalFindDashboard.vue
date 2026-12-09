<script setup lang="ts">
import { computed, inject, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { roomGallery } from '../roomGallery'
import { findArtworkKey } from '../findArtwork'
import packingArt from '../assets/find-packing.webp'
import neutralShelfArt from '../assets/find-storage.webp'
import LocalIcon from './LocalIcon.vue'
import { workspaces } from '../workspaces'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'
type Box = LocalInventory['Container']
type Location = LocalInventory['Location']
type Item = LocalInventory['CatalogueItem']
const props = defineProps<{ packing: LocalInventory['PackingContinuation'] | null; packingBusy: boolean; packingError: string; preferences: LocalInventory['WorkspacePreferences'] | null; boxes: Box[]; locations: Location[]; allLocations: Location[]; items: Item[]; loading: boolean; unavailable: boolean; inventory?: ReturnType<ReturnType<typeof createLocalApi>['forSession']> }>()
const emit = defineEmits<{ box: [string]; location: [Location]; item: [Item]; pack: []; locations: []; items: []; retry: []; settings: []; resumePacking: []; retryPacking: []; workspace: ['pantry' | 'make-sell']; expired: [] }>()
const dev = import.meta.env.DEV
const artwork = inject(findArtworkKey, null)
type Workspace = { id: (typeof workspaces)[number]['id']; available: boolean }
function isVisible(workspace: Workspace) {
  return workspace.id === 'storage' || (workspace.available && props.preferences !== null && !props.preferences.disabledWorkspaces.includes(workspace.id))
}
const visible = computed(() => workspaces.filter(isVisible))
const recentSection = ref<HTMLElement | null>(null)
function viewRecent() {
  recentSection.value?.focus()
  recentSection.value?.scrollIntoView({ block: 'nearest' })
}
// Display-only artwork. These are not photos attached to inventory records.
const shelfArt = roomGallery.find(image => image.id === 'storage-room')?.url
function selectedRoom(id?: string | null) {
  const location = props.allLocations.find(row => row.id === id)
  return artwork?.room(location)?.gallery
}
// The live shell always supplies the inventory client. Fresh, account-scoped
// results supersede the detail-read cache, even when no image is returned.
const previews = shallowRef<LocalInventory['FindArtworkPreview'][]>([])
let generation = 0
watch(() => [props.loading, props.packingBusy, props.unavailable, props.packingError,
  props.packing?.box, props.locations[0], props.items] as const, async () => {
  const request = ++generation
  previews.value = []
  if (!props.inventory || props.loading || props.packingBusy ||
      (!props.packing?.box && !props.locations.length && !props.items.length)) return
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
const packingImage = computed(() => (props.inventory
  ? thumbnail('box', props.packing?.box) ?? roomFallback('box', props.packing?.box)
  : artwork?.photo('box', props.packing?.box) ?? selectedRoom(props.packing?.box?.locationId)) ?? packingArt)
const actualItemArt = computed(() => props.inventory
  ? thumbnail('item', props.items[0]) ?? roomFallback('item', props.items[0])
  : artwork?.photo('item', props.items[0]) ?? selectedRoom(artwork?.itemPlace(props.items[0])))
const itemImage = computed(() => actualItemArt.value ?? neutralShelfArt)
const locationImage = computed(() => {
  const location = props.locations[0]
  if (props.inventory) return thumbnail('location', location) ?? roomFallback('location', location) ?? shelfArt
  const room = artwork?.room(location)
  return room?.custom ?? artwork?.photo('location', location) ?? room?.gallery ?? shelfArt
})
function itemThumbnail(record: Item) { return props.inventory ? thumbnail('item', record) : artwork?.photo('item', record) }

</script>
<template>
  <section class="find-dashboard" aria-label="Find dashboard">
    <div class="find-workspaces" role="group" aria-label="Inventory workspaces">
      <template v-for="workspace in visible" :key="workspace.id">
        <button v-if="workspace.id === 'pantry' || workspace.id === 'make-sell'" type="button" class="find-workspace" @click="emit('workspace', workspace.id)">
          <LocalIcon :name="workspace.id" /> {{ workspace.name }}
        </button>
        <span v-else class="find-workspace" :class="{ active: workspace.id === 'storage' }"><LocalIcon :name="workspace.id === 'storage' ? 'box' : workspace.id" /> {{ workspace.name }}</span>
      </template>
      <button type="button" class="find-workspace" @click="emit('settings')"><LocalIcon name="plus" /> More</button>
    </div>
    <div class="find-section-heading"><h2>Continue where you left off</h2><button type="button" class="find-view-all" aria-label="View all recent records shown on Find" @click="viewRecent">View all →</button></div>
    <p v-if="loading" role="status">Loading recent activity…</p>
    <p v-else-if="unavailable" role="alert">Recent activity could not be updated. <button type="button" @click="emit('retry')">Retry</button></p>
    <div class="find-continuations">
      <article class="find-continuation">
        <div class="find-card-art packing-art"><img v-if="packingImage" :src="packingImage" alt="" /><LocalIcon v-else name="box" /></div>
        <div><h3>{{ packing?.box ? 'Packing in progress' : 'Packing' }}</h3>
          <p v-if="packingBusy">Loading packing status…</p>
          <p v-else-if="packingError" role="alert">{{ packingError }}</p>
          <p v-else>{{ packing?.box ? 'Box ' + packing.box.number + ' · ' + (packing.box.label || 'Untitled box') : 'Choose a box to start packing.' }}</p>
          <button v-if="packingError" type="button" @click="emit('retryPacking')">Refresh status</button>
          <button v-else class="find-pack-action" type="button" :disabled="packingBusy || !packing" @click="packing?.box ? emit('resumePacking') : emit('pack')">{{ packing?.box ? 'Keep packing' : 'Start packing' }} →</button>
        </div>
      </article>
      <article class="find-continuation">
        <div class="find-card-art item-art"><img v-if="itemImage" :src="itemImage" :class="{ 'find-generic-item': !actualItemArt }" alt="" /><LocalIcon v-else name="items" /></div>
        <div><h3>{{ items.length ? 'Last opened item' : 'Your items' }}</h3><p>{{ items[0]?.name || 'Browse your item catalogue.' }}</p><button type="button" @click="items[0] ? emit('item', items[0]) : emit('items')">Open items →</button></div>
      </article>
      <article class="find-continuation">
        <div class="find-card-art location-art"><img v-if="locationImage" :src="locationImage" alt="" /><LocalIcon v-else name="location" /></div>
        <div><h3>{{ locations.length ? 'Last opened location' : 'Your locations' }}</h3><p>{{ locations[0]?.name || 'Explore your storage locations.' }}</p><button type="button" @click="locations[0] ? emit('location', locations[0]) : emit('locations')">Open locations →</button></div>
      </article>
    </div>
    <div ref="recentSection" class="find-recents" tabindex="-1" role="group" aria-label="Recent records">
      <section><h3><LocalIcon name="location" /> Recent locations</h3><button v-for="row in locations" :key="row.id" type="button" @click="emit('location', row)"><LocalIcon class="find-recent-icon" name="location" /><span class="find-recent-label">{{ row.name }}</span><LocalIcon name="chevron-right" /></button><p v-if="!locations.length && !loading && !unavailable">No locations opened yet.</p></section>
      <section><h3><LocalIcon name="box" /> Recent boxes</h3><button v-for="row in boxes" :key="row.id" type="button" @click="emit('box', row.id)"><LocalIcon class="find-recent-icon" name="box" /><span class="find-recent-label">Box {{ row.number }} · {{ row.label || 'Untitled box' }}</span><LocalIcon name="chevron-right" /></button><p v-if="!boxes.length && !loading && !unavailable">No boxes opened yet.</p></section>
      <section><h3><LocalIcon name="items" /> Recent items</h3><button v-for="row in items" :key="row.id" type="button" @click="emit('item', row)"><img v-if="itemThumbnail(row)" class="find-recent-thumbnail" :src="itemThumbnail(row) || undefined" alt="" /><LocalIcon v-else class="find-recent-icon" name="items" /><span class="find-recent-label">{{ row.name }}</span><LocalIcon name="chevron-right" /></button><p v-if="!items.length && !loading && !unavailable">No item details opened yet.</p></section>
    </div>
    <p v-if="dev" class="find-session-note">Recent views are saved to your account in this household.</p>
  </section>
</template>
