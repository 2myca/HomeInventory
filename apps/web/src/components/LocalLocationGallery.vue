<script setup lang="ts">
import { computed, inject, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import LocalModal from './LocalModal.vue'
import LocalMediaPicker from './LocalMediaPicker.vue'
import { roomGallery } from '../roomGallery'
import { findArtworkKey } from '../findArtwork'
import { validPhoto, encodePhoto, photoInputError, photoPreparationError } from '../imageUpload'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

const props = defineProps<{ locationId: string; locationName: string; inventory: Pick<ReturnType<ReturnType<typeof createLocalApi>['forSession']>, 'locationGallery' | 'customLocationImage' | 'setLocationGallery' | 'setCustomLocationImage' | 'changeMedia' | 'mediaLibrary'> }>()
const artwork = inject(findArtworkKey, null)
const emit = defineEmits<{ expired: []; changed: [] }>()
const state = shallowRef<LocalInventory['LocationGalleryState'] | null>(null)
const choice = shallowRef<LocalInventory['MediaEntry'] | null>(null)
const choiceMade = ref(false)
const custom = ref<string | null>(null)
const upload = ref<File | null>(null)
const uploadError = ref('')
const customUrl = computed(() => custom.value ? 'data:image/jpeg;base64,' + custom.value : null)
const picking = ref(false)
const busy = ref(false)
const error = ref('')
const current = computed(() => roomGallery.find(row => row.id === state.value?.imageId))
const installed = computed(() => roomGallery.some(row => row.url))
let active = true
function rememberRoom() {
  if (state.value) artwork?.rememberRoom(props.locationId, state.value.version, customUrl.value, current.value?.url ?? null)
}
async function load() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const [result, photo] = await Promise.all([props.inventory.locationGallery(props.locationId), props.inventory.customLocationImage(props.locationId)])
    if (active) {
      if (result.data.version !== photo.data.version) throw new Error('Location changed while loading')
      state.value = result.data
      custom.value = photo.data.image
      rememberRoom()
    }
  } catch (cause) {
    if (!active) return
    state.value = null
    custom.value = null
    artwork?.forgetRoom(props.locationId)
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = 'Room image could not be loaded.'
  } finally { if (active) busy.value = false }
}
function open() {
  if (!state.value || busy.value) return
  choice.value = null
  choiceMade.value = false
  upload.value = null
  uploadError.value = ''
  picking.value = true
}
async function save() {
  if (!state.value || busy.value) return
  if (!choiceMade.value) return
  if (choice.value) { await selectExisting(choice.value); return }
  busy.value = true
  error.value = ''
  try {
    artwork?.forgetRoom(props.locationId)
    const result = await props.inventory.setLocationGallery(props.locationId, { imageId: null }, state.value.version)
    if (!active) return
    state.value = result.data
    custom.value = null
    rememberRoom()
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
function choosePhoto(entry: LocalInventory['MediaEntry']) {
  if (entry.visibility === 'private') return
  choice.value = entry
  choiceMade.value = true
}
function clearPhotoChoice() {
  choice.value = null
  choiceMade.value = false
}
function chooseNone() {
  choice.value = null
  choiceMade.value = true
}
function chooseFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  upload.value = null
  uploadError.value = ''
  if (!validPhoto(file)) {
    uploadError.value = photoInputError
    return
  }
  upload.value = file
}
async function saveCustom() {
  if (!state.value || !upload.value || busy.value) return
  busy.value = true
  uploadError.value = ''
  let image: string
  try {
    image = await encodePhoto(upload.value)
  } catch {
    // No request was made. Keep the current version and allow a new file
    // or retry instead of treating preparation as an uncertain write.
    if (active) {
      uploadError.value = photoPreparationError
      busy.value = false
    }
    return
  }
  if (!active) return
  try {
    artwork?.forgetRoom(props.locationId)
    const result = await props.inventory.setCustomLocationImage(props.locationId, { image }, state.value.version)
    if (!active) return
    custom.value = result.data.image
    state.value = { imageId: null, version: result.data.version }
    rememberRoom()
    picking.value = false
    emit('changed')
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else if (cause instanceof LocalApiError && [400, 413].includes(cause.status)) {
      uploadError.value = 'This image could not be accepted. Choose a valid JPEG or PNG within the size and dimension limits.'
    } else {
      picking.value = false
      state.value = null
      custom.value = null
      error.value = 'Image change could not be confirmed. Refresh before editing again.'
    }
  } finally { if (active) busy.value = false }
}
async function selectExisting(entry: LocalInventory['MediaEntry']) {
  if (!state.value || busy.value) return
  busy.value = true
  uploadError.value = ''
  try {
    artwork?.forgetRoom(props.locationId)
    await props.inventory.changeMedia('location', props.locationId, { action: 'select', mediaId: entry.id }, state.value.version)
    if (!active) return
    picking.value = false
    busy.value = false
    await load()
    if (active) emit('changed')
  } catch (cause) {
    if (!active) return
    picking.value = false
    state.value = null
    custom.value = null
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = 'Photo choice could not be confirmed. Refresh before editing again.'
  } finally { if (active) busy.value = false }
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false })
</script>
<template>
  <section class="location-gallery" aria-label="Room image">
    <img v-if="customUrl" :src="customUrl" alt="Custom location photograph" class="room-gallery-hero" />
    <img v-else-if="current?.url" :src="current.url" :alt="'Representative ' + current.name" class="room-gallery-hero" />
    <p v-if="customUrl" class="subtle">Custom location photograph</p>
    <p v-else-if="current?.url" class="subtle">Representative gallery image · not a photo of your actual room</p>
    <p v-else-if="state?.imageId" class="subtle">Selected gallery artwork unavailable.</p>
    <p v-else-if="state" class="subtle">No room image selected.</p>
    <p v-if="busy" role="status">Loading or saving room image…</p>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load">Refresh</button></p>
    <button v-if="state" type="button" class="small-action" :disabled="busy" @click="open">Choose room image</button>
    <p v-if="state && !installed" class="subtle">Gallery artwork is not installed in this build.</p>
    <LocalModal v-if="picking" title="Choose room image" :close-blocked="busy" @close="!busy && (picking = false)">
      <p class="subtle">Matching names appear first. Choose a system or household photo as the shared room image, or upload a new one.</p>
      <button type="button" class="small-action" :aria-pressed="choiceMade && !choice" :disabled="busy" @click="chooseNone">No image</button>
      <LocalMediaPicker :inventory="inventory" :context-name="locationName" :selected-id="choice?.id" shared-only :disabled="busy" @selected="choosePhoto" @clear="clearPhotoChoice" @expired="emit('expired')" />
      <p v-if="choiceMade" class="subtle">Selected: {{ choice?.title || 'No image' }}</p>
      <button type="button" class="local-primary" :disabled="busy || !choiceMade" @click="save">Save image</button>
      <div class="room-upload">
        <h3>Upload a new shared room image</h3>
        <label for="location-photo-upload">Upload your own photograph</label>
        <input id="location-photo-upload" type="file" accept="image/jpeg,image/png" :disabled="busy" @change="chooseFile" />
        <label for="location-photo-capture">Take a photograph (camera)</label>
        <input id="location-photo-capture" type="file" accept="image/jpeg,image/png" capture="environment" :disabled="busy" @change="chooseFile" />
        <p v-if="upload" class="subtle">Selected: {{ upload.name }}</p>
        <p class="subtle">JPEG or PNG up to 25 MiB. Photos are resized on this device before upload. HEIC is not supported.</p>
        <p v-if="uploadError" role="alert">{{ uploadError }}</p>
        <button type="button" class="small-action" :disabled="busy || !upload" @click="saveCustom">Upload photo</button>
      </div>

    </LocalModal>
  </section>
</template>
