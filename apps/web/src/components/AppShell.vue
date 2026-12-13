<script setup lang="ts">
import { computed } from 'vue'
import LocalIcon from './LocalIcon.vue'
import ToastHost from './ui/ToastHost.vue'
import combMark from '../assets/brand/comb-mark.svg'
import { localRouteHash, type LocalRoute, type Workspace } from '../localRoutes'
import { useRouteStore } from '../stores/route'

defineProps<{ navigationDisabled: boolean; preferencesSaving: boolean }>()
const emit = defineEmits<{ navigate: [destination: 'search' | 'boxes' | 'locations' | 'catalogue' | 'labels' | 'settings'] }>()
const dev = import.meta.env.DEV
const routeStore = useRouteStore()
const homeRoute = { kind: 'workspace', page: 'home' } as const
const homeHash = localRouteHash(homeRoute)

// The same route determines both the visual highlight and aria-current.
// Box records use Pack even when opened from another section; their URL
// has no origin information and must highlight consistently on reload.
function navForRoute(route: LocalRoute | null): Exclude<Workspace, 'home'> {
  if (!route) return 'find'
  switch (route.kind) {
    case 'workspace': return route.page === 'home' ? 'find' : route.page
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
</script>

<template>
  <div class="app-layout">
    <aside class="sidebar">
      <a class="logo" :href="homeHash" aria-label="Comb home" @click.prevent="routeStore.requestNavigation(homeRoute)"><div class="logo-icon"><img :src="combMark" alt="" width="29" height="29" /></div><span class="comb-wordmark">Comb</span></a>
      <nav aria-label="Main navigation" class="nav">
        <button class="nav-link" :class="{ active: activeNav === 'find' }"
          :aria-current="activeNav === 'find' ? 'page' : undefined"
          :disabled="navigationDisabled" type="button" @click="emit('navigate', 'search')">
          <LocalIcon name="search" /> Find</button>
        <button class="nav-link" :class="{ active: activeNav === 'locations' }"
          :aria-current="activeNav === 'locations' ? 'page' : undefined"
          :disabled="navigationDisabled" type="button" @click="emit('navigate', 'locations')">
          <LocalIcon name="location" /> Locations</button>
        <button class="nav-link" :class="{ active: activeNav === 'pack' }"
          :aria-current="activeNav === 'pack' ? 'page' : undefined"
          :disabled="navigationDisabled" type="button" @click="emit('navigate', 'boxes')">
          <LocalIcon name="box" /> Pack</button>
        <button class="nav-link" :class="{ active: activeNav === 'labels' }"
          :aria-current="activeNav === 'labels' ? 'page' : undefined"
          :disabled="navigationDisabled" type="button" @click="emit('navigate', 'labels')">
          <LocalIcon name="box" /> Labels</button>
        <button class="nav-link" :class="{ active: activeNav === 'items' }"
          :aria-current="activeNav === 'items' ? 'page' : undefined"
          :disabled="navigationDisabled" type="button" @click="emit('navigate', 'catalogue')">
          <LocalIcon name="items" /> Items</button>
        <button class="nav-link" :class="{ active: activeNav === 'settings' }" :aria-current="activeNav === 'settings' ? 'page' : undefined" :disabled="navigationDisabled || preferencesSaving" type="button" @click="emit('navigate', 'settings')"><LocalIcon name="settings" /> Settings</button>
      </nav>
      <p v-if="navigationDisabled" class="local-nav-note">Finish or cancel the current action to switch sections.</p>
      <div v-if="dev" class="sidebar-foot"><span class="sidebar-label">CONNECTED TO</span>
        <strong>Authenticated local API</strong><span>Authenticated interface preview</span></div>
    </aside>
    <main class="main">
      <div class="local-main-chrome"><slot name="account" /></div>
      <slot />
      <footer v-if="dev" class="page-foot">BoxTrack · Authenticated local preview</footer>
    </main>
    <ToastHost />
  </div>
</template>

<style scoped>
.comb-wordmark {
  font-family: var(--font-display);
}
</style>
