<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import BottomSheet from './ui/BottomSheet.vue'
import LocalIcon from './LocalIcon.vue'
import ToastHost from './ui/ToastHost.vue'
import combMark from '../assets/brand/comb-mark.svg'
import { localRouteHash, type LocalRoute, type Workspace } from '../localRoutes'
import { usePackingStore } from '../stores/packing'
import { useRouteStore } from '../stores/route'

const emit = defineEmits<{ navigate: [destination: 'search' | 'boxes' | 'locations' | 'catalogue' | 'labels' | 'settings']; scan: [] }>()
const dev = import.meta.env.DEV
const routeStore = useRouteStore()
const packingStore = usePackingStore()
const nowPacking = computed(() => !packingStore.screenOpen ? packingStore.continuation?.box : null)
function resume() {
  const box = nowPacking.value
  if (!box || packingStore.busy || !routeStore.allowNavigation()) return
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
const destinations = [
  { page: 'home', label: 'Home', icon: 'belongings' },
  { page: 'find', label: 'Find', icon: 'search' },
  { page: 'pack', label: 'Pack', icon: 'box' },
  { page: 'locations', label: 'Locations', icon: 'location' },
  { page: 'items', label: 'Items', icon: 'items' },
  { page: 'labels', label: 'Labels', icon: 'tag' },
  { page: 'settings', label: 'Settings', icon: 'settings' },
] as const
const moreDestinations = destinations.slice(3)
const moreActive = computed(() => moreDestinations.some(item => item.page === activeNav.value))
const mobileDestinations = [destinations[0], destinations[1], { page: 'scan', label: 'Scan', icon: 'qr' }, destinations[2], { page: 'more', label: 'More', icon: 'plus' }] as const
const navItems = computed(() => phone.value ? mobileDestinations : destinations)
function current(page: Workspace | 'scan' | 'more') {
  return page === 'more' ? moreActive.value && !moreOpen.value : page === activeNav.value
}
function select(page: Workspace | 'scan' | 'more') {
  if (!routeStore.allowNavigation()) return
  if (page === 'more') { moreOpen.value = true; return }
  moreOpen.value = false
  if (page === 'scan') emit('scan')
  else if (page === 'home') routeStore.requestNavigation(homeRoute)
  else emit('navigate', page === 'find' ? 'search' : page === 'pack' ? 'boxes' : page === 'items' ? 'catalogue' : page)
}
function resize() {
  phone.value = window.innerWidth <= 700
  if (!phone.value) moreOpen.value = false
}
watch(() => routeStore.currentRoute, () => { moreOpen.value = false })
onMounted(() => window.addEventListener('resize', resize))
onBeforeUnmount(() => window.removeEventListener('resize', resize))
</script>

<template>
  <div class="app-layout" :class="{ 'comb-has-now-packing': nowPacking }">
    <aside class="sidebar">
      <a class="logo" :href="homeHash" aria-label="Comb home" @click.prevent="routeStore.requestNavigation(homeRoute)"><div class="logo-icon"><img :src="combMark" alt="" width="29" height="29" /></div><span class="comb-wordmark">Comb</span></a>
      <nav aria-label="Main navigation" class="nav">
        <button v-for="entry in navItems" :key="entry.page" class="nav-link"
          :class="{ active: current(entry.page), 'comb-nav-scan': entry.page === 'scan' }"
          :aria-current="current(entry.page) ? 'page' : undefined"
          :aria-haspopup="entry.page === 'more' ? 'dialog' : undefined"
          :aria-expanded="entry.page === 'more' ? moreOpen : undefined"
          :disabled="routeStore.navigationLocked" type="button" @click="select(entry.page)">
          <LocalIcon :name="entry.icon" /> {{ entry.label }}
        </button>
      </nav>
      <BottomSheet v-if="moreOpen" :open="moreOpen" title="More" @close="moreOpen = false">
        <nav class="comb-more-nav" aria-label="More destinations">
          <button v-for="entry in moreDestinations" :key="entry.page" type="button" class="comb-more-link"
            :class="{ active: activeNav === entry.page && moreOpen }"
            :aria-current="activeNav === entry.page && moreOpen ? 'page' : undefined"
            :disabled="routeStore.navigationLocked" @click="select(entry.page)">
            <LocalIcon :name="entry.icon" /> {{ entry.label }}
          </button>
        </nav>
        <p v-if="routeStore.navigationLocked" class="local-nav-note">Finish or cancel the current action to switch sections.</p>
      </BottomSheet>
      <p v-if="routeStore.navigationLocked" class="local-nav-note">Finish or cancel the current action to switch sections.</p>
      <div v-if="dev" class="sidebar-foot"><span class="sidebar-label">CONNECTED TO</span>
        <strong>Authenticated local API</strong><span>Authenticated interface preview</span></div>
    </aside>
    <main class="main">
      <div class="local-main-chrome"><slot name="account" /></div>
      <div v-if="nowPacking" class="comb-now-packing" aria-label="Now packing">
        <span>Now packing · <strong>Box {{ nowPacking.number }} · {{ nowPacking.label || 'Untitled box' }}</strong></span>
        <button type="button" class="small-action" :disabled="routeStore.navigationLocked || packingStore.busy" @click="resume">Resume</button>
      </div>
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
  .local-shell .nav .comb-nav-scan { background: var(--color-scan); color: var(--color-ink); border-radius: var(--radius-lg); transform: translateY(-10px); box-shadow: var(--shadow-card); }
  .local-shell .nav .comb-nav-scan:hover:not(:disabled) { background: var(--color-scan-hover); color: var(--color-ink); }
}
</style>
