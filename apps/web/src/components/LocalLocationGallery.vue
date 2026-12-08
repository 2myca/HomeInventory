<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import LocalModal from './LocalModal.vue'
import { roomGallery } from '../roomGallery'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

type ImageId = LocalInventory['RoomGalleryImageId']
const props = defineProps<{ locationId: string; inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']> }>()
const emit = defineEmits<{ expired: []; changed: [] }>()
const state = shallowRef<LocalInventory['LocationGalleryState'] | null>(null)
const chosen = ref<ImageId | null>(null)
const picking = ref(false)
const busy = ref(false)
const error = ref('')
const current = computed(() => roomGallery.find(row => row.id === state.value?.imageId))
const installed = computed(() => roomGallery.some(row => row.url))
let active = true
async function load() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await props.inventory.locationGallery(props.locationId)
    if (active) state.value = result.data
  } catch (cause) {
    if (!active) return
    state.value = null
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = 'Room image could not be loaded.'
  } finally { if (active) busy.value = false }
}
function open() {
  if (!state.value || busy.value) return
  chosen.value = state.value.imageId
  picking.value = true
}
async function save() {
  if (!state.value || busy.value) return
  if (chosen.value === state.value.imageId) { picking.value = false; return }
  if (chosen.value !== null && !roomGallery.some(row => row.id === chosen.value && row.url)) return
  busy.value = true
  error.value = ''
  try {
    const result = await props.inventory.setLocationGallery(props.locationId, { imageId: chosen.value }, state.value.version)
    if (!active) return
    state.value = result.data
    picking.value = false
    emit('changed')
  } catch (cause) {
    if (!active) return
    picking.value = false
    state.value = null
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = 'Image change could not be confirmed. Refresh before editing again.'
  } finally { if (active) busy.value = false }
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false })
</script>
<template>
  <section class="location-gallery" aria-label="Room image">
    <img v-if="current?.url" :src="current.url" :alt="'Representative ' + current.name" class="room-gallery-hero" />
    <p v-if="current?.url" class="subtle">Representative gallery image · not a photo of your actual room</p>
    <p v-else-if="state?.imageId" class="subtle">Selected gallery artwork unavailable.</p>
    <p v-else-if="state" class="subtle">No room image selected.</p>
    <p v-if="busy" role="status">Loading or saving room image…</p>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load">Refresh</button></p>
    <button v-if="state && (installed || state.imageId)" type="button" class="small-action" :disabled="busy" @click="open">Choose room image</button>
    <p v-if="state && !installed" class="subtle">Gallery artwork is not installed in this build.</p>
    <LocalModal v-if="picking" title="Choose a representative room image" @close="!busy && (picking = false)">
      <p class="subtle">Choose any image regardless of the location name. This is decorative, not inventory evidence.</p>
      <div class="room-gallery-grid">
        <label><input v-model="chosen" type="radio" :value="null" :disabled="busy" /> No image</label>
        <label v-for="row in roomGallery" :key="row.id">
          <img v-if="row.url" :src="row.url" alt="" loading="lazy" />
          <input v-model="chosen" type="radio" :value="row.id" :disabled="busy || !row.url" /> {{ row.name }}
        </label>
      </div>
      <button type="button" class="local-primary" :disabled="busy" @click="save">Save image</button>
    </LocalModal>
  </section>
</template>
