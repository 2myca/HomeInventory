<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import { LocalApiError, type createLocalApi, type LocalInventory } from '../localApi'
import { locationPath } from '../locationPath'

type Container = LocalInventory['Container']
type InventoryClient = ReturnType<ReturnType<typeof createLocalApi>['forSession']>
const props = defineProps<{
  box: Container
  locations: LocalInventory['Location'][]
  inventory: InventoryClient
}>()
const emit = defineEmits<{ confirm: []; refresh: []; expired: [] }>()
const confirmation = shallowRef<LocalInventory['LocationConfirmation'] | null>(null)
const loading = ref(false)
const error = ref(false)
const loaded = ref(false)
let active = true
const mismatch = computed(() => !!confirmation.value && (
  confirmation.value.locationId !== props.box.locationId || confirmation.value.version > props.box.version))
const hasLocation = computed(() => props.locations.some(location => location.id === props.box.locationId))
const location = computed(() => props.box.locationId ? locationPath(props.box.locationId, props.locations) : 'Not assigned')
async function load() {
  if (loading.value || !props.box.locationId) return
  loading.value = true
  loaded.value = false
  error.value = false
  confirmation.value = null
  try {
    const result = await props.inventory.confirmation(props.box.id)
    if (active) {
      confirmation.value = result.data.confirmation
      loaded.value = true
    }
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = true
  } finally {
    if (active) loading.value = false
  }
}
function formatTime(value: string) {
  // Server UTC; display in the user's browser timezone (local time).
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}
onMounted(load)
onBeforeUnmount(() => { active = false })
</script>

<template>
  <section class="local-confirmation" aria-label="Physical location confirmation">
    <div>
      <span class="meta-label">Last physically confirmed</span>
      <p v-if="!box.locationId">No expected location assigned.</p>
      <p v-else-if="loading" role="status">Checking confirmation…</p>
      <p v-else-if="error" role="alert">Confirmation status unavailable.</p>
      <p v-else-if="mismatch" role="status">Box details changed. Refresh before confirming.</p>
      <template v-else-if="confirmation">
        <strong><time :datetime="confirmation.recordedAt">{{ formatTime(confirmation.recordedAt) }}</time></strong>
        <p class="subtle">At {{ location }} · time recorded by BoxTrack</p>
      </template>
      <p v-else-if="loaded">Not confirmed at the current location.</p>
      <p v-else>Confirmation status not loaded.</p>
      <p v-if="box.locationId && !hasLocation" class="subtle">Location details unavailable; cannot confirm yet.</p>
      <p class="subtle">A sighting confirms the box location, not its contents.</p>
    </div>
    <div class="local-form-actions">
      <button v-if="error" type="button" class="small-action" @click="load">Retry status</button>
      <button v-else-if="mismatch" type="button" class="small-action" @click="emit('refresh')">Refresh box</button>
      <button v-else-if="box.locationId && hasLocation && loaded" type="button" class="small-action" @click="emit('confirm')">Confirm location</button>
    </div>
  </section>
</template>
