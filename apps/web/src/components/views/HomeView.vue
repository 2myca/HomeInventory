<script setup lang="ts">
import { computed } from 'vue'
import HomePlaces from './HomePlaces.vue'
import RecentRecords from '../RecentRecords.vue'
import helloBee from '../../assets/brand/characters/comb-bee-hello.webp'
import { usePackingStore } from '../../stores/packing'
import LocalIcon from '../LocalIcon.vue'
import { workspaces } from '../../workspaces'
import type { LocalInventory } from '../../localApi'
import type { InventoryClient, PackingItem } from '../../packingQuantity'
type Box = LocalInventory['Container']
type Location = LocalInventory['Location']
type Item = PackingItem
const props = defineProps<{ packingBusy: boolean; packingError: string; preferences: LocalInventory['WorkspacePreferences'] | null; boxes: Box[]; locations: Location[]; allLocations: Location[]; items: Item[]; observedOrder?: readonly string[]; loading: boolean; unavailable: boolean; lookupLoading?: boolean; lookupError?: string; disabled?: boolean; inventory?: InventoryClient }>()
const emit = defineEmits<{ box: [string]; location: [Location]; item: [Item]; pack: []; resumePacking: []; locations: []; items: []; retry: []; settings: []; retryPacking: []; workspace: ['pantry' | 'make-sell']; expired: [] }>()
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
const emptyHome = computed(() => !props.loading && !props.unavailable && !props.lookupLoading && !props.lookupError &&
  !props.boxes.length && !props.locations.length && !props.items.length && !props.allLocations.length)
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
    <RecentRecords heading="Pick up where you left off" :boxes="boxes" :locations="locations" :items="items"
      :all-locations="allLocations" :observed-order="observedOrder" :loading="loading" :unavailable="unavailable"
      :inventory="inventory" :disabled="disabled" :packing-busy="packingBusy" :packing-error="packingError" :limit="5"
      @box="emit('box', $event)" @location="emit('location', $event)" @item="emit('item', $event)" @retry="emit('retry')" @expired="emit('expired')">
      <template #before="{ imageFor }">
        <HomePlaces v-if="places.length" :places="places" :all-locations="allLocations" :image-for="imageFor" :disabled="disabled"
          @location="emit('location', $event)" @locations="emit('locations')" />
      </template>
    </RecentRecords>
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
.comb-home button:disabled { opacity: .55; cursor: default; }
.comb-home button:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 3px; }
.comb-home .comb-home-greeting button:focus-visible { outline-color: var(--color-scan); }
@media (max-width: 700px) {
  .comb-home { margin-top: 6px; gap: 14px; }
  .comb-home-greeting { padding: 16px; align-items: flex-start; gap: 8px; }
  .comb-home-greeting h2 { font-size: 1.5rem; }
  .comb-home-bee { width: 84px; height: 84px; }
  .comb-home-honeycomb { width: 160px; height: 125px; }
  .comb-workspaces { grid-template-columns: 1fr; }
}
</style>
