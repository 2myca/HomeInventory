<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import type { LocalInventory } from '../../localApi'
import type { InventoryClient } from '../../packingQuantity'
import { defaultSettingsTab, localRouteHash, settingsTabs, type SettingsRoute, type SettingsTab, type WarrantyPolicyRoute } from '../../localRoutes'
import { useRouteStore } from '../../stores/route'
import ModuleSettingsGroups from '../ModuleSettingsGroups.vue'
import LocalWorkspaceSettings from '../LocalWorkspaceSettings.vue'
import LocalWarrantyPolicies from '../LocalWarrantyPolicies.vue'
import ScannerSettings from '../ScannerSettings.vue'
import HouseholdCurrencySettings from '../HouseholdCurrencySettings.vue'

const props = defineProps<{
  inventory: InventoryClient
  groupId: string
  route: SettingsRoute | WarrantyPolicyRoute
  preferences: LocalInventory['WorkspacePreferences'] | null
  loading: boolean
  saving: boolean
  error: string
}>()
const emit = defineEmits<{
  save: [LocalInventory['WorkspacePreferences']]
  retry: []
  editing: [boolean]
  expired: []
  signOut: []
}>()
const routeStore = useRouteStore()
const phone = ref(window.innerWidth <= 700)
const title = ref<HTMLElement | null>(null)
const nav = ref<HTMLElement | null>(null)
const activeTab = computed(() => props.route.kind === 'warranty-policy' ? 'workspaces' : props.route.tab)
const labels: Record<SettingsTab, string> = { account: 'Account', household: 'Household', workspaces: 'Workspaces', scanner: 'Scanner' }
function resize() {
  phone.value = window.innerWidth <= 700
  if (!phone.value && !activeTab.value) routeStore.setRoute(tabRoute(defaultSettingsTab()), true)
}
onMounted(() => window.addEventListener('resize', resize))
onBeforeUnmount(() => window.removeEventListener('resize', resize))
function tabRoute(tab?: SettingsTab): SettingsRoute {
  return { kind: 'settings', groupId: props.groupId, ...(tab ? { tab } : {}) }
}
function selectTab(tab: SettingsTab) {
  if (!routeStore.allowNavigation()) return
  routeStore.requestNavigation(tabRoute(tab))
  if (phone.value) void nextTick(() => title.value?.focus())
}
function back() {
  if (!routeStore.allowNavigation()) return
  const previous = activeTab.value
  routeStore.requestNavigation(tabRoute())
  void nextTick(() => nav.value?.querySelector<HTMLElement>('[data-tab="' + previous + '"]')?.focus())
}
function openWarrantyPolicies(policyId?: string, operation?: 'new' | 'edit') {
  const route: WarrantyPolicyRoute = { kind: 'warranty-policy', groupId: props.groupId, ...(policyId ? { policyId } : {}), ...(operation ? { operation } : {}) }
  routeStore.setRoute(route)
}
</script>

<template>
  <section class="local-settings settings-shell" aria-label="Settings">
    <h1 v-if="route.kind !== 'warranty-policy'" ref="title" tabindex="-1">{{ phone && activeTab ? labels[activeTab] : 'Settings' }}</h1>
    <div class="settings-layout">
      <nav v-if="!phone || !activeTab" ref="nav" class="settings-nav" aria-label="Settings tabs">
        <button v-for="tab in settingsTabs" :key="tab" type="button" :data-tab="tab"
          :aria-current="activeTab === tab ? 'page' : undefined" :disabled="routeStore.navigationLocked"
          @click="selectTab(tab)">{{ labels[tab] }} <span v-if="phone" aria-hidden="true">›</span></button>
      </nav>
      <div v-if="activeTab" class="settings-groups">
        <button v-if="phone && route.kind !== 'warranty-policy'" class="small-action settings-back" type="button" :disabled="routeStore.navigationLocked" @click="back">Back</button>
        <LocalWarrantyPolicies v-if="route.kind === 'warranty-policy'" :key="localRouteHash(route)" :route="route" :inventory="inventory"
          @navigate="openWarrantyPolicies" @back="selectTab('workspaces')" @editing="emit('editing', $event)" @expired="emit('expired')" />
        <section v-else-if="activeTab === 'account'" class="detail" aria-label="Sign out">
          <h2>Sign out</h2>
          <p class="subtle">Your account</p>
          <button class="small-action settings-action" type="button" :disabled="routeStore.navigationLocked" @click="emit('signOut')">Sign out</button>
        </section>
        <HouseholdCurrencySettings v-else-if="activeTab === 'household'" :inventory="inventory" @editing="emit('editing', $event)" @expired="emit('expired')" />
        <template v-else-if="activeTab === 'workspaces'">
          <LocalWorkspaceSettings :preferences="preferences" :loading="loading" :saving="saving" :error="error" @save="emit('save', $event)" @retry="emit('retry')" />
          <section class="detail" aria-label="Warranty policies">
            <h2>Warranty policies</h2>
            <p class="subtle">This household</p>
            <p>Manage reusable warranty extension definitions shared by your household.</p>
            <button class="small-action settings-action" type="button" :disabled="saving" @click="openWarrantyPolicies()">Manage</button>
          </section>
        </template>
        <ScannerSettings v-else-if="activeTab === 'scanner'" />
        <ModuleSettingsGroups v-if="route.kind === 'settings'" :tab="activeTab" :inventory="inventory" :group-id="groupId" />
      </div>
    </div>
  </section>
</template>

<style scoped>
.settings-shell { max-width: 1000px; }
.settings-shell h1 { margin-bottom: 20px; }
.settings-layout { display: grid; grid-template-columns: minmax(160px, 210px) minmax(0, 1fr); gap: 24px; align-items: start; }
.settings-nav, .settings-groups { display: grid; gap: 8px; min-width: 0; }
.settings-groups { gap: 16px; }
.settings-nav button { display: flex; justify-content: space-between; align-items: center; min-height: 48px; padding: 10px 16px; text-align: left; font: inherit; font-weight: 600; color: var(--forest); background: var(--surface); border: 1px solid var(--line); border-radius: 10px; cursor: pointer; }
.settings-nav button[aria-current="page"] { background: var(--sage-active); border-color: var(--forest); }
.settings-nav button:focus-visible { outline: 3px solid var(--forest); outline-offset: 2px; }
.settings-action, .settings-back { min-height: 44px; justify-self: start; }
.settings-groups :deep(h2) { margin-bottom: 4px; }
.settings-groups :deep(.detail) { margin: 0; }
@media (max-width: 700px) {
  .settings-layout { grid-template-columns: minmax(0, 1fr); gap: 12px; }
}
</style>
