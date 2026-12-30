<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { moduleStates } from '../workspaces'
import type { LocalInventory } from '../localApi'
const props = defineProps<{ preferences: LocalInventory['WorkspacePreferences'] | null; loading: boolean; saving: boolean; error: string }>()
const emit = defineEmits<{ save: [LocalInventory['WorkspacePreferences']]; retry: [] }>()
const upcoming = ref(true)
const disabled = ref<string[]>([])
watch(() => props.preferences, value => {
  if (value) { upcoming.value = value.showUpcoming; disabled.value = [...value.disabledWorkspaces] }
}, { immediate: true })
// The preference switch itself remains editable for upcoming modules, even
// when their previews are hidden by the separate Show upcoming switch.
const states = computed(() => moduleStates({ showUpcoming: true, disabledWorkspaces: disabled.value }))
function toggle(id: string, event: Event) {
  if (id === 'storage') return
  const checked = (event.target as HTMLInputElement).checked
  disabled.value = checked ? disabled.value.filter(value => value !== id) : [...disabled.value, id]
}
function save() {
  emit('save', { showUpcoming: upcoming.value, disabledWorkspaces: [...disabled.value] })
}
</script>
<template>
  <section class="detail" aria-label="Visible workspaces">
    <h2>Visible workspaces</h2>
    <p class="subtle">Your account</p>
    <p class="subtle">Choose which workspaces appear on your Find dashboard. Availability depends on the features installed; these preferences never grant access.</p>
    <p v-if="loading" role="status">Loading preferences…</p>
    <p v-if="error" role="alert">{{ error }} <button v-if="!preferences" type="button" class="small-action" @click="emit('retry')">Retry</button></p>
    <form v-if="preferences" @submit.prevent="save">
      <fieldset :disabled="saving || loading">
        <label class="workspace-setting-row"><span><strong>Show upcoming workspaces</strong><small>Preview features that are not available yet.</small></span><input v-model="upcoming" type="checkbox" role="switch" class="local-switch" /></label>
        <label v-for="state in states" :key="state.module.id" class="workspace-setting-row">
          <span><strong>{{ state.module.name }}</strong><small>{{ state.module.id === 'storage' ? 'Core workspace · always visible' : state.available ? 'Available' : 'Coming later · visibility preference only' }}</small></span>
          <input type="checkbox" role="switch" class="local-switch" :checked="state.shown" :disabled="state.module.id === 'storage'" @change="toggle(state.module.id, $event)" />
        </label>
        <button type="submit" class="local-primary">{{ saving ? 'Saving…' : 'Save' }}</button>
      </fieldset>
    </form>
  </section>
</template>
