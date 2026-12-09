<script setup lang="ts">
import { computed, ref } from 'vue'
import { roomGallery } from '../roomGallery'
import LocalIcon from './LocalIcon.vue'
import { workspaces } from '../workspaces'
import type { LocalInventory } from '../localApi'
type Box = LocalInventory['Container']
type Location = LocalInventory['Location']
type Item = LocalInventory['CatalogueItem']
const props = defineProps<{ packing: LocalInventory['PackingContinuation'] | null; packingBusy: boolean; packingError: string; preferences: LocalInventory['WorkspacePreferences'] | null; boxes: Box[]; locations: Location[]; items: Item[]; loading: boolean; unavailable: boolean }>()
const emit = defineEmits<{ box: [string]; location: [Location]; item: [Item]; pack: []; locations: []; items: []; retry: []; settings: []; resumePacking: []; retryPacking: [] }>()
const dev = import.meta.env.DEV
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
const packingArt = roomGallery.find(image => image.id === 'garage')?.url
</script>
<template>
  <section class="find-dashboard" aria-label="Find dashboard">
    <div class="find-workspaces" aria-label="Inventory workspaces">
      <span v-for="workspace in visible" :key="workspace.id" class="find-workspace"
        :class="{ active: workspace.id === 'storage' }">
        <LocalIcon :name="workspace.id === 'storage' ? 'box' : workspace.id" /> {{ workspace.name }}
      </span>
      <button type="button" class="find-workspace" @click="emit('settings')"><LocalIcon name="plus" /> More</button>
    </div>
    <div class="find-section-heading"><h2>Continue where you left off</h2><button type="button" class="find-view-all" aria-label="View all recent records shown on Find" @click="viewRecent">View all →</button></div>
    <p v-if="loading" role="status">Loading recent activity…</p>
    <p v-else-if="unavailable" role="alert">Recent activity could not be updated. <button type="button" @click="emit('retry')">Retry</button></p>
    <div class="find-continuations">
      <article class="find-continuation">
        <div class="find-card-art packing-art"><img v-if="packingArt" :src="packingArt" alt="" /><LocalIcon v-else name="box" /></div>
        <div><h3>{{ packing?.box ? 'Packing in progress' : 'Packing' }}</h3>
          <p v-if="packingBusy">Loading packing status…</p>
          <p v-else-if="packingError" role="alert">{{ packingError }}</p>
          <p v-else>{{ packing?.box ? 'Box ' + packing.box.number + ' · ' + (packing.box.label || 'Untitled box') : 'Choose a box to start packing.' }}</p>
          <button v-if="packingError" type="button" @click="emit('retryPacking')">Refresh status</button>
          <button v-else class="find-pack-action" type="button" :disabled="packingBusy || !packing" @click="packing?.box ? emit('resumePacking') : emit('pack')">{{ packing?.box ? 'Keep packing' : 'Start packing' }} →</button>
        </div>
      </article>
      <article class="find-continuation">
        <div class="find-card-art item-art"><img v-if="shelfArt" :src="shelfArt" alt="" /><LocalIcon v-else name="items" /></div>
        <div><h3>{{ items.length ? 'Last opened item' : 'Your items' }}</h3><p>{{ items[0]?.name || 'Browse your item catalogue.' }}</p><button type="button" @click="items[0] ? emit('item', items[0]) : emit('items')">Open items →</button></div>
      </article>
      <article class="find-continuation">
        <div class="find-card-art location-art"><img v-if="shelfArt" :src="shelfArt" alt="" /><LocalIcon v-else name="location" /></div>
        <div><h3>{{ locations.length ? 'Last opened location' : 'Your locations' }}</h3><p>{{ locations[0]?.name || 'Explore your storage locations.' }}</p><button type="button" @click="locations[0] ? emit('location', locations[0]) : emit('locations')">Open locations →</button></div>
      </article>
    </div>
    <div ref="recentSection" class="find-recents" tabindex="-1" role="group" aria-label="Recent records">
      <section><h3><LocalIcon name="location" /> Recent locations</h3><button v-for="row in locations" :key="row.id" type="button" @click="emit('location', row)"><LocalIcon class="find-recent-icon" name="location" /><span class="find-recent-label">{{ row.name }}</span><LocalIcon name="chevron-right" /></button><p v-if="!locations.length && !loading && !unavailable">No locations opened yet.</p></section>
      <section><h3><LocalIcon name="box" /> Recent boxes</h3><button v-for="row in boxes" :key="row.id" type="button" @click="emit('box', row.id)"><LocalIcon class="find-recent-icon" name="box" /><span class="find-recent-label">Box {{ row.number }} · {{ row.label || 'Untitled box' }}</span><LocalIcon name="chevron-right" /></button><p v-if="!boxes.length && !loading && !unavailable">No boxes opened yet.</p></section>
      <section><h3><LocalIcon name="items" /> Recent items</h3><button v-for="row in items" :key="row.id" type="button" @click="emit('item', row)"><LocalIcon class="find-recent-icon" name="items" /><span class="find-recent-label">{{ row.name }}</span><LocalIcon name="chevron-right" /></button><p v-if="!items.length && !loading && !unavailable">No item details opened yet.</p></section>
    </div>
    <p v-if="dev" class="find-session-note">Recent views are saved to your account in this household.</p>
  </section>
</template>
