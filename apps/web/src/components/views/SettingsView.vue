<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { LocalApiError, newActionKey, type LocalInventory } from '../../localApi'
import type { InventoryClient } from '../../packingQuantity'
import { defaultSettingsTab, localRouteHash, settingsTabs, type SettingsRoute, type SettingsTab, type WarrantyPolicyRoute } from '../../localRoutes'
import { useRouteStore } from '../../stores/route'
import ModuleSettingsGroups from '../ModuleSettingsGroups.vue'
import LocalWorkspaceSettings from '../LocalWorkspaceSettings.vue'
import LocalWarrantyPolicies from '../LocalWarrantyPolicies.vue'
import ScannerSettings from '../ScannerSettings.vue'
import SettingRow from '../SettingRow.vue'
import { groupSettings, knownSetting, settingLevel, settingText } from '../../settingsCopy'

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
}>()
const routeStore = useRouteStore()
const phone = ref(window.innerWidth <= 700)
const title = ref<HTMLElement | null>(null)
const nav = ref<HTMLElement | null>(null)
const activeTab = computed(() => props.route.kind === 'warranty-policy' ? 'household' : props.route.tab)
type Setting = LocalInventory['Setting']
type Value = LocalInventory['SetSetting']['value']
const records = shallowRef<Setting[]>([])
const registryLoading = ref(false)
const registrySaving = ref(false)
const registryError = ref('')
const registryNotice = ref('')
const retries = ref<Partial<Record<Setting['key'], { value: Value }>>>({})
let alive = true

// Keep the existing device and non-setting groups; the registry determines
// the rest of the group and row structure. Account/Admin are not available.
const nonSettingGroups = { policies: 'household', workspaces: 'workspaces', deviceFeedback: 'scanner' } as const
const visibleTabs = computed(() => {
  const tabs = new Set<string>([...records.value.map(setting => setting.tab), ...Object.values(nonSettingGroups)])
  return settingsTabs.filter(tab => tabs.has(tab))
})
const groups = computed(() => activeTab.value ? groupSettings(records.value, activeTab.value) : [])
const tabLabel = (tab: SettingsTab) => settingText('tab.' + tab)
function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    emit('expired')
    return true
  }
  return false
}
async function loadRegistry(message = '') {
  registryLoading.value = true
  registryError.value = ''
  registryNotice.value = ''
  try {
    const result = await props.inventory.settings()
    if (!alive) return
    records.value = result.data.settings.filter(knownSetting)
    registryNotice.value = message
    // If the refreshed value already matches the attempt, no write is needed.
    for (const row of records.value) {
      const retry = retries.value[row.key]
      if (retry && (retry.value === row.value || (retry.value === null && settingLevel(row)?.value === null)))
        delete retries.value[row.key]
    }
  } catch (cause) {
    if (!alive || expired(cause)) return
    // Never offer a write against versions that could not be refreshed.
    records.value = []
    registryError.value = 'Couldn’t load settings. Retry.'
  } finally {
    if (alive) registryLoading.value = false
  }
}
async function changeSetting(setting: Setting, value: Value) {
  if (registryLoading.value || registrySaving.value) return
  const current = records.value.find(row => row.key === setting.key)
  if (current !== setting) return
  const level = settingLevel(current)
  if (!level?.canChange) return
  registrySaving.value = true
  emit('editing', true)
  registryNotice.value = ''
  registryError.value = ''
  delete retries.value[setting.key]
  try {
    await props.inventory.updateSetting(setting.key, level.level, { value }, level.version, newActionKey())
    if (alive) await loadRegistry('Saved')
  } catch (cause) {
    if (!alive || expired(cause)) return
    if (cause instanceof LocalApiError && cause.status === 412) {
      // Retain the attempted choice, not the old version or idempotency key.
      retries.value[setting.key] = { value }
      await loadRegistry('Changed elsewhere. Reloaded.')
    } else {
      // An uncertain outcome is reviewed by reading, never by replay.
      await loadRegistry('Couldn’t confirm the change. Reloaded.')
    }
  } finally {
    if (alive) { registrySaving.value = false; emit('editing', false) }
  }
}
function resize() {
  phone.value = window.innerWidth <= 700
  if (!phone.value && !activeTab.value) routeStore.setRoute(tabRoute(defaultSettingsTab(visibleTabs.value)), true)
}
onMounted(() => { window.addEventListener('resize', resize); void loadRegistry() })
onBeforeUnmount(() => {
  alive = false
  window.removeEventListener('resize', resize)
  if (registrySaving.value) emit('editing', false)
})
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
    <h1 v-if="route.kind !== 'warranty-policy'" ref="title" tabindex="-1">{{ phone && activeTab ? tabLabel(activeTab) : 'Settings' }}</h1>
    <div class="settings-layout">
      <nav v-if="!phone || !activeTab" ref="nav" class="settings-nav" aria-label="Settings tabs">
        <button v-for="tab in visibleTabs" :key="tab" type="button" :data-tab="tab"
          :aria-current="activeTab === tab ? 'page' : undefined" :disabled="routeStore.navigationLocked"
          @click="selectTab(tab)">{{ tabLabel(tab) }} <span v-if="phone" aria-hidden="true">›</span></button>
      </nav>
      <div v-if="activeTab" class="settings-groups">
        <button v-if="phone && route.kind !== 'warranty-policy'" class="small-action settings-back" type="button" :disabled="routeStore.navigationLocked" @click="back">Back</button>
        <LocalWarrantyPolicies v-if="route.kind === 'warranty-policy'" :key="localRouteHash(route)" :route="route" :inventory="inventory"
          @navigate="openWarrantyPolicies" @back="selectTab('household')" @editing="emit('editing', $event)" @expired="emit('expired')" />
        <template v-else>
          <p v-if="registryLoading" role="status">Loading settings…</p>
          <p v-if="registryNotice" role="status">{{ registryNotice }}</p>
          <div v-if="registryError" role="alert">{{ registryError }}
            <button type="button" class="small-action" :disabled="registrySaving" @click="loadRegistry()">Retry</button>
          </div>
          <section v-for="group in groups" :key="group.key" class="detail" :aria-label="group.label">
            <h2>{{ group.label }}</h2>
            <SettingRow v-for="setting in group.rows" :key="setting.key" :setting="setting"
              :busy="registryLoading || registrySaving" :retry="retries[setting.key]" @save="changeSetting(setting, $event)" />
          </section>
          <section v-if="activeTab === nonSettingGroups.policies" class="detail" aria-label="Purchases &amp; warranties">
            <h2>Purchases &amp; warranties</h2>
            <div class="workspace-setting-row">
              <span><strong>Warranty policies</strong><small>Manage shared extended warranty policies.</small></span>
              <button class="small-action settings-action" type="button" :disabled="routeStore.navigationLocked" @click="openWarrantyPolicies()">Manage</button>
            </div>
          </section>
          <LocalWorkspaceSettings v-if="activeTab === nonSettingGroups.workspaces" :preferences="preferences" :loading="loading" :saving="saving" :error="error" @save="emit('save', $event)" @retry="emit('retry')" />
          <ScannerSettings v-if="activeTab === nonSettingGroups.deviceFeedback" />
        </template>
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
