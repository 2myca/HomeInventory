<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { shownModules, useModuleStates } from '../workspaces'
import ModuleTeasers from './ModuleTeasers.vue'
import BottomSheet from './ui/BottomSheet.vue'
import LocalIcon from './LocalIcon.vue'
import ToastHost from './ui/ToastHost.vue'
import combMark from '../assets/brand/comb-mark.svg'
import { localRouteHash, type LocalRoute, type Workspace } from '../localRoutes'
import { usePackingStore } from '../stores/packing'
import { useRouteStore } from '../stores/route'

const props = defineProps<{ groupId?: string }>()
const emit = defineEmits<{ navigate: [destination: 'search' | 'boxes' | 'locations' | 'catalogue' | 'labels' | 'settings']; scan: [] }>()
const dev = import.meta.env.DEV
const routeStore = useRouteStore()
const packingStore = usePackingStore()
const openBoxes = computed(() => {
  const boxes = packingStore.session?.boxes ?? []
  const active = boxes.find(entry => entry.box.id === packingStore.session?.activeBoxId)
  return active ? [active, ...boxes.filter(entry => entry !== active)] : boxes
})
const boxCount = computed(() => openBoxes.value.length)
function resume() {
  const box = packingStore.activeBox
  if (packingStore.screenOpen || !box || packingStore.busy || !routeStore.allowNavigation()) return
  packingStore.resumeRequested = true
  const route = { kind: 'task', action: 'pack-box', groupId: box.groupId, id: box.id } as const
  if (routeStore.acceptedHash === localRouteHash(route)) void routeStore.restoreRoute(true)
  else routeStore.requestNavigation(route)
}
const homeRoute = { kind: 'workspace', page: 'home' } as const
const homeHash = localRouteHash(homeRoute)

// The same route determines both the visual highlight and aria-current.
// Box records use Pack even when opened from another section; their URL
// has no origin information and must highlight consistently on reload.
function navForRoute(route: LocalRoute | null): Workspace {
  if (!route) return 'find'
  switch (route.kind) {
    case 'workspace': return route.page
    case 'scanner': return route.page
    case 'resource':
    case 'section':
    case 'create': return route.resource === 'boxes' ? 'pack' : route.resource
    case 'stock': return 'items'
    case 'settings':
    case 'warranty-policy': return 'settings'
    case 'task':
      if (route.action === 'pack-box' || route.action === 'box-action') return 'pack'
      if (route.action === 'item-action') return 'items'
      return 'locations'
    case 'production':
    case 'stock-view':
    case 'barcode': return 'find'
  }
}
const activeNav = computed(() => navForRoute(routeStore.currentRoute))
const phone = ref(window.innerWidth <= 700)
const moreOpen = ref(false)
const searchExpanded = ref(false)
const searchArea = ref<HTMLElement | null>(null)
const searchButton = ref<HTMLButtonElement | null>(null)
function focusSearch() {
  if (phone.value) searchExpanded.value = true
  void nextTick(() => searchArea.value?.querySelector<HTMLInputElement>('input[type="search"]')?.focus())
}
function closeSearch() {
  if (!phone.value || !searchExpanded.value) return
  searchExpanded.value = false
  void nextTick(() => searchButton.value?.focus())
}
function searchEscape(event: KeyboardEvent) {
  if (!phone.value || !searchExpanded.value || document.querySelector('dialog[open]')) return
  event.preventDefault()
  event.stopPropagation()
  closeSearch()
}
defineExpose({ focusSearch })
const destinations = [
  { page: 'home', label: 'Home', icon: 'belongings' },
  { page: 'find', label: 'Find', icon: 'search' },
  { page: 'pack', label: 'Pack', icon: 'box' },
  { page: 'locations', label: 'Locations', icon: 'location' },
  { page: 'items', label: 'Items', icon: 'items' },
  { page: 'labels', label: 'Labels', icon: 'tag' },
  { page: 'settings', label: 'Settings', icon: 'settings' },
] as const
const sectionName = computed(() => destinations.find(entry => entry.page === activeNav.value)?.label ?? 'Find')
const moreDestinations = destinations.slice(3)
const modules = useModuleStates()
const moduleNav = computed(() => props.groupId ? shownModules(modules.value).flatMap(module =>
  module.navEntry ? [{ module, icon: module.navEntry.icon, route: module.navEntry.route(props.groupId!) }] : []) : [])
const moduleActive = computed(() => moduleNav.value.find(entry => localRouteHash(entry.route) === routeStore.acceptedHash))
const moreActive = computed(() => !!moduleActive.value || moreDestinations.some(item => item.page === activeNav.value))
function selectModule(route: LocalRoute) {
  if (!routeStore.allowNavigation()) return
  moreOpen.value = false
  routeStore.requestNavigation(route)
}
const mobileDestinations = [destinations[0], destinations[1], { page: 'scan', label: 'Scan', icon: 'qr' }, destinations[2], { page: 'more', label: 'More', icon: 'plus' }] as const
const navItems = computed(() => phone.value ? mobileDestinations : destinations)
function current(page: Workspace | 'scan' | 'more') {
  return page === 'more' ? moreActive.value && !moreOpen.value : !moduleActive.value && page === activeNav.value
}
function select(page: Workspace | 'scan' | 'more', event: MouseEvent) {
  if (!routeStore.allowNavigation()) return
  if (page === 'more') { moreOpen.value = true; return }
  moreOpen.value = false
  if (page === 'scan') {
    if (event.currentTarget instanceof HTMLElement) event.currentTarget.focus()
    emit('scan')
  }
  else if (page === 'home') routeStore.requestNavigation(homeRoute)
  else emit('navigate', page === 'find' ? 'search' : page === 'pack' ? 'boxes' : page === 'items' ? 'catalogue' : page)
}
function resize() {
  phone.value = window.innerWidth <= 700
  if (!phone.value) { moreOpen.value = false; searchExpanded.value = false }
}
watch(() => routeStore.currentRoute, (route, previous) => {
  moreOpen.value = false
  if (route?.kind !== 'scanner' && previous?.kind !== 'scanner') searchExpanded.value = false
})
onMounted(() => window.addEventListener('resize', resize))
onBeforeUnmount(() => window.removeEventListener('resize', resize))
</script>

<template>
  <div class="app-layout">
    <aside class="sidebar">
      <a v-if="!phone" class="logo" :href="homeHash" aria-label="Comb home" @click.prevent="routeStore.requestNavigation(homeRoute)"><div class="logo-icon"><img :src="combMark" alt="" width="29" height="29" /></div><span class="comb-wordmark">Comb</span></a>
      <nav aria-label="Main navigation" class="nav">
        <button v-for="entry in navItems" :key="entry.page" class="nav-link"
          :class="{ active: current(entry.page), 'comb-nav-scan': entry.page === 'scan' }"
          :aria-current="current(entry.page) ? 'page' : undefined"
          :aria-haspopup="entry.page === 'more' ? 'dialog' : undefined"
          :aria-expanded="entry.page === 'more' ? moreOpen : undefined"
          :disabled="routeStore.navigationLocked" type="button" @click="select(entry.page, $event)">
          <LocalIcon :name="entry.icon" /> {{ entry.label }}
        </button>
        <template v-if="!phone">
          <button v-for="entry in moduleNav" :key="entry.module.id" type="button" class="nav-link"
            :class="{ active: moduleActive === entry }" :aria-current="moduleActive === entry ? 'page' : undefined"
            :disabled="routeStore.navigationLocked" @click="selectModule(entry.route)">
            <LocalIcon :name="entry.icon" /> {{ entry.module.name }}
          </button>
          <ModuleTeasers place="nav" :disabled="routeStore.navigationLocked" />
        </template>
      </nav>
      <BottomSheet v-if="moreOpen" :open="moreOpen" title="More" @close="moreOpen = false">
        <nav class="comb-more-nav" aria-label="More destinations">
          <button v-for="entry in moreDestinations" :key="entry.page" type="button" class="comb-more-link"
            :class="{ active: !moduleActive && activeNav === entry.page && moreOpen }"
            :aria-current="!moduleActive && activeNav === entry.page && moreOpen ? 'page' : undefined"
            :disabled="routeStore.navigationLocked" @click="select(entry.page, $event)">
            <LocalIcon :name="entry.icon" /> {{ entry.label }}
          </button>
          <button v-for="entry in moduleNav" :key="entry.module.id" type="button" class="comb-more-link"
            :class="{ active: moduleActive === entry }" :aria-current="moduleActive === entry ? 'page' : undefined"
            :disabled="routeStore.navigationLocked" @click="selectModule(entry.route)">
            <LocalIcon :name="entry.icon" /> {{ entry.module.name }}
          </button>
          <ModuleTeasers place="nav" :disabled="routeStore.navigationLocked" />
        </nav>
        <p v-if="routeStore.navigationLocked" class="local-nav-note">Finish or cancel the current action to switch sections.</p>
      </BottomSheet>
      <p v-if="routeStore.navigationLocked" class="local-nav-note">Finish or cancel the current action to switch sections.</p>
      <div v-if="dev" class="sidebar-foot"><span class="sidebar-label">CONNECTED TO</span>
        <strong>Authenticated local API</strong><span>Authenticated interface preview</span></div>
    </aside>
    <main class="main">
      <header class="comb-top-bar" :class="{ 'comb-search-expanded': phone && searchExpanded }">
        <a v-if="phone" class="logo" :href="homeHash" aria-label="Comb home" @click.prevent="routeStore.requestNavigation(homeRoute)"><div class="logo-icon"><img :src="combMark" alt="" width="29" height="29" /></div><span class="comb-wordmark">Comb</span></a>
        <span v-else class="comb-top-section">{{ sectionName }}</span>
        <button v-if="phone && !searchExpanded" ref="searchButton" type="button" class="comb-top-search-toggle" aria-label="Open search" aria-controls="comb-top-search" :aria-expanded="searchExpanded" @click="focusSearch"><LocalIcon name="search" /></button>
        <div v-show="!phone || searchExpanded" id="comb-top-search" ref="searchArea" class="comb-top-search" @keydown.esc="searchEscape">
          <slot name="search" />
          <button v-if="phone" type="button" class="comb-top-search-close" aria-label="Close search" @click="closeSearch">Close</button>
        </div>
        <button v-if="boxCount" type="button" class="comb-packing-pill" :aria-label="'Packing, ' + boxCount + (boxCount === 1 ? ' box open' : ' boxes open')"
          :aria-current="packingStore.screenOpen ? 'page' : undefined" :disabled="routeStore.navigationLocked || packingStore.busy" @click="resume">
          <template v-if="phone"><LocalIcon name="box" /><span>{{ boxCount }}</span></template>
          <template v-else>
            <span v-for="entry in openBoxes.slice(0, 2)" :key="entry.box.id" class="comb-packing-number" :class="{ 'comb-packing-active': entry.box.id === packingStore.session?.activeBoxId }">{{ entry.box.number }}</span>
            <span v-if="boxCount > 2" class="comb-packing-number">+{{ boxCount - 2 }}</span>
            <span>Packing · {{ boxCount }} {{ boxCount === 1 ? 'box' : 'boxes' }}</span>
          </template>
        </button>
        <slot name="account" />
      </header>
      <slot />
      <footer v-if="dev" class="page-foot">Comb · Authenticated local preview</footer>
    </main>
    <ToastHost />
  </div>
</template>

<style scoped>
.comb-wordmark {
  font-family: var(--font-display);
}
 .comb-more-nav { display: grid; gap: 4px; }
.comb-more-link { display: flex; align-items: center; gap: 12px; min-height: 44px; padding: 10px 12px; border: 0; border-radius: var(--radius-md); background: var(--color-card); color: var(--color-ink); text-align: left; font: inherit; }
.comb-more-link.active, .comb-more-link:hover:not(:disabled) { background: var(--color-nav-active); color: var(--color-primary); }
.comb-more-link:disabled { opacity: .55; }
.nav-link:focus-visible, .comb-more-link:focus-visible { outline: 3px solid var(--color-primary); outline-offset: -3px; }
@media (max-width: 700px) {
  .local-shell .sidebar { padding: 0; border: 0; gap: 0; }
  .local-shell .nav .comb-nav-scan { background: var(--color-scan); color: var(--color-ink); border-radius: var(--radius-lg); transform: translateY(-10px); box-shadow: var(--shadow-card); }
  .local-shell .nav .comb-nav-scan:hover:not(:disabled) { background: var(--color-scan-hover); color: var(--color-ink); }
}
</style>
