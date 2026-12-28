<script setup lang="ts">
import { ref, watch } from 'vue'
import ScannerSettings from './ScannerSettings.vue'
import { workspaces } from '../workspaces'
import type { LocalInventory } from '../localApi'
const props = defineProps<{ preferences: LocalInventory['WorkspacePreferences'] | null; loading: boolean; saving: boolean; error: string }>()
const emit = defineEmits<{ save: [LocalInventory['WorkspacePreferences']]; retry: []; warranty: [] }>()
const upcoming = ref(true)
const disabled = ref<string[]>([])
watch(() => props.preferences, value => {
  if (value) { upcoming.value = value.showUpcoming; disabled.value = [...value.disabledWorkspaces] }
}, { immediate: true })
function toggle(id: string, event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  disabled.value = checked ? disabled.value.filter(value => value !== id) : [...disabled.value, id]
}
function save() {
  emit('save', { showUpcoming: upcoming.value, disabledWorkspaces: [...disabled.value] })
}
</script>
<template>
  <section class="local-settings" aria-label="Settings">
    <h1>Settings</h1>
    <section class="detail" aria-label="Household settings">
      <h2>Household</h2>
      <button type="button" class="small-action" :disabled="saving" @click="emit('warranty')">Warranty policies</button>
      <p class="subtle">Manage reusable warranty extension definitions shared by your household.</p>
    </section>
    <h2>Workspaces</h2>
    <p class="subtle">Choose which workspaces appear on your Find dashboard. Availability depends on the features installed; these preferences never grant access.</p>
    <p v-if="loading" role="status">Loading preferences…</p>
    <p v-if="error" role="alert">{{ error }} <button v-if="!preferences" type="button" class="small-action" @click="emit('retry')">Retry</button></p>
    <form v-if="preferences" @submit.prevent="save">
      <fieldset :disabled="saving || loading">
        <label class="workspace-setting-row"><span><strong>Show upcoming workspaces</strong><small>Preview features that are not available yet.</small></span><input v-model="upcoming" type="checkbox" role="switch" class="local-switch" /></label>
        <label v-for="workspace in workspaces" :key="workspace.id" class="workspace-setting-row">
          <span><strong>{{ workspace.name }}</strong><small>{{ workspace.id === 'storage' ? 'Core workspace · always visible' : workspace.available ? 'Available' : 'Coming later · visibility preference only' }}</small></span>
          <input type="checkbox" role="switch" class="local-switch" :checked="!disabled.includes(workspace.id)" :disabled="workspace.id === 'storage'" @change="toggle(workspace.id, $event)" />
        </label>
        <button type="submit" class="local-primary">{{ saving ? 'Saving…' : 'Save preferences' }}</button>
      </fieldset>
    </form>
    <ScannerSettings />
  </section>
</template>
