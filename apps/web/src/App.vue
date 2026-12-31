<script setup lang="ts">
import { stockQuantityText } from './packingQuantity'
import { computed, onMounted, ref } from 'vue'
import BoxDetail from './components/BoxDetail.vue'
import {
  getContainer, listCatalogue, listContainers, listLocations,
  listPlacements, searchInventory,
  type CatalogueItem, type Container, type Location, type Placement, type SearchMatch,
} from './api'

type View = 'find' | 'boxes'

const view = ref<View>('find')
const query = ref('')
const submittedQuery = ref('')
const containers = ref<Container[]>([])
const locations = ref<Location[]>([])
const catalogue = ref<CatalogueItem[]>([])
const matches = ref<SearchMatch[]>([])
const selected = ref<Container | null>(null)
const contents = ref<Placement[]>([])
const loading = ref(true)
const searching = ref(false)
const detailLoading = ref(false)
const error = ref('')
const detailError = ref('')
let selectionVersion = 0
let searchVersion = 0

const totalItems = computed(() => containers.value.length)
const shownContainers = computed(() => {
  if (view.value !== 'boxes') return containers.value.slice(0, 6)
  return containers.value
})

function locationName(locationId: string | null | undefined): string {
  return locations.value.find((place) => place.id === locationId)?.name ?? 'Location not assigned'
}

async function refresh() {
  error.value = ''
  loading.value = true
  try {
    const [boxes, rooms, items] = await Promise.all([
      listContainers(), listLocations(), listCatalogue(),
    ])
    containers.value = boxes
    locations.value = rooms
    catalogue.value = items
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Unable to load inventory.'
  } finally {
    loading.value = false
  }
}

async function search() {
  const term = query.value.trim()
  error.value = ''
  if (!term) {
    ++searchVersion
    searching.value = false
    matches.value = []
    submittedQuery.value = ''
    return
  }
  if (term.length > 200) {
    ++searchVersion
    searching.value = false
    error.value = 'Search must be 200 characters or fewer.'
    return
  }
  const requestId = ++searchVersion
  selected.value = null
  view.value = 'find'
  searching.value = true
  submittedQuery.value = term
  try {
    const found = await searchInventory(term)
    if (requestId === searchVersion) matches.value = found
  } catch (cause) {
    if (requestId === searchVersion) {
      error.value = cause instanceof Error ? cause.message : 'Search failed.'
      matches.value = []
    }
  } finally {
    if (requestId === searchVersion) searching.value = false
  }
}

async function selectBox(id: string) {
  const requestId = ++selectionVersion
  error.value = ''
  detailError.value = ''
  detailLoading.value = true
  contents.value = []
  // While loading, never display the previous box's contents alongside a new title.
  selected.value = null
  try {
    const [box, items] = await Promise.all([getContainer(id), listPlacements(id)])
    if (requestId === selectionVersion) {
      selected.value = box
      contents.value = items
    }
  } catch (cause) {
    if (requestId === selectionVersion) {
      detailError.value = cause instanceof Error ? cause.message : 'Box could not be loaded.'
    }
  } finally {
    if (requestId === selectionVersion) detailLoading.value = false
  }
}

function closeBox() {
  ++selectionVersion
  selected.value = null
  contents.value = []
  detailError.value = ''
  detailLoading.value = false
}

function changeView(next: View) {
  closeBox()
  view.value = next
  error.value = ''
  if (next === 'boxes') {
    ++searchVersion
    searching.value = false
    matches.value = []
    submittedQuery.value = ''
  }
}

onMounted(refresh)
</script>

<template>
  <div class="shell">
    <header class="topbar">
      <div class="logo" aria-label="BoxTrack">
        <div class="logo-icon" aria-hidden="true">▣</div>
        <span>box<span class="logo-accent">track</span></span>
      </div>
      <span class="environment">LOCAL DEVELOPMENT <span class="status-dot"></span></span>
    </header>

    <div class="app-layout">
      <aside class="sidebar">
        <div class="sidebar-label">WORKSPACE</div>
        <nav aria-label="Main navigation" class="nav">
          <button type="button" :class="['nav-link', { active: view === 'find' }]"
                  :aria-current="view === 'find' ? 'page' : undefined" @click="changeView('find')">
            <span class="nav-icon" aria-hidden="true">⌕</span> Find inventory
          </button>
          <button type="button" :class="['nav-link', { active: view === 'boxes' }]"
                  :aria-current="view === 'boxes' ? 'page' : undefined" @click="changeView('boxes')">
            <span class="nav-icon" aria-hidden="true">▢</span> My boxes
          </button>
        </nav>
        <div class="sidebar-foot">
          <span class="sidebar-label">CONNECTED TO</span>
          <strong>Local BoxTrack API</strong>
          <span>Existing Home Assistant inventory is unchanged.</span>
        </div>
      </aside>

      <main class="main">
        <div class="welcome">
          <div class="eyebrow">{{ view === 'find' ? 'YOUR INVENTORY, ONE SEARCH AWAY' : 'PHYSICAL STORAGE' }}</div>
          <h1>{{ view === 'find' ? 'Find what you own.' : 'Your boxes.' }}</h1>
          <p>{{ view === 'find'
            ? 'That camping gear, spare cable or box you packed months ago—find it without guessing.'
            : 'Everything you have packed, with its place and contents.' }}</p>
        </div>

        <form class="search-form" role="search" @submit.prevent="search">
          <label for="inventory-search" class="sr-only">Search your inventory</label>
          <span class="search-glyph" aria-hidden="true">⌕</span>
          <input id="inventory-search" v-model="query" type="search" maxlength="200"
                 autocomplete="off" placeholder="Search an item, UPC, or box name…" />
          <button type="submit" :disabled="searching || loading">
            {{ searching ? 'Searching…' : 'Find it' }}
          </button>
        </form>

        <p v-if="error" class="alert" role="alert">{{ error }}</p>
        <p v-if="detailError" class="alert" role="alert">{{ detailError }}</p>

        <div v-if="selected" class="detail-region">
          <BoxDetail :container="selected" :placements="contents" :catalogue="catalogue"
                     :locations="locations" :loading="detailLoading" @close="closeBox" />
        </div>
        <div v-else-if="detailLoading" role="status" class="loading-card">Opening box…</div>
        <template v-else>
          <section v-if="submittedQuery && view === 'find'" aria-label="Search results" class="results-section">
            <div class="section-heading">
              <div><div class="eyebrow">SEARCH RESULTS</div><h2>Found for “{{ submittedQuery }}”</h2></div>
              <span class="subtle">{{ matches.length }} match{{ matches.length === 1 ? '' : 'es' }}</span>
            </div>
            <p v-if="searching" role="status" class="empty-note">Looking through your inventory…</p>
            <p v-else-if="matches.length === 0" class="empty-note">Nothing matched this search. Try another item name, UPC or box label.</p>
            <ul v-else class="results-list">
              <li v-for="match in matches" :key="match.placement.id">
                <div class="result-symbol" aria-hidden="true">◈</div>
                <div class="result-info">
                  <strong>{{ match.item.name }}</strong>
                  <span v-if="match.container">Box {{ match.container.number }} · {{ match.container.label || 'Untitled box' }}</span>
                  <span v-else>{{ locationName(match.placement.locationId) }}{{ match.placement.locationNote ? ' · ' + match.placement.locationNote : '' }}</span>
                </div>
                <span class="quantity">{{ stockQuantityText(match.placement.quantity) }}</span>
                <button v-if="match.container" type="button" class="small-action" @click="selectBox(match.container.id)">
                  Open box <span aria-hidden="true">→</span>
                </button>
              </li>
            </ul>
          </section>

          <section v-else class="boxes-section" aria-label="Inventory boxes">
            <div class="section-heading">
              <div><div class="eyebrow">{{ view === 'find' ? 'GOOD PLACE TO START' : 'STORAGE INDEX' }}</div>
                <h2>{{ view === 'find' ? 'Your boxes at a glance' : 'All boxes' }}</h2>
              </div>
              <button v-if="view === 'find'" type="button" class="text-button" @click="changeView('boxes')">View all boxes →</button>
              <span v-else class="subtle">{{ totalItems }} boxes</span>
            </div>
            <p v-if="loading" role="status" class="empty-note">Loading your inventory…</p>
            <p v-else-if="shownContainers.length === 0" class="empty-note">
              No boxes available yet. Your data may not have been imported into this local test environment.
            </p>
            <div v-else class="box-grid">
              <button v-for="box in shownContainers" :key="box.id" type="button"
                      class="box-card" @click="selectBox(box.id)">
                <span class="box-card-icon" aria-hidden="true">▣</span>
                <span class="box-card-num">BOX {{ String(box.number).padStart(3, '0') }}</span>
                <strong>{{ box.label || 'Untitled box' }}</strong>
                <span class="box-location">{{ locationName(box.locationId) }}</span>
                <span class="box-card-open">Explore contents <span aria-hidden="true">↗</span></span>
              </button>
            </div>
          </section>
        </template>
        <footer class="page-foot">BoxTrack · Early development preview · Read-only inventory</footer>
      </main>
    </div>
  </div>
</template>
