<script setup lang="ts">
import { computed, inject, onMounted, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import LocalIcon from './LocalIcon.vue'
import LocalModal from './LocalModal.vue'
import LocalPageNav from './LocalPageNav.vue'
import LocalMediaPicker from './LocalMediaPicker.vue'
import { mediaPreview } from '../mediaPreview'
import { findArtworkKey } from '../findArtwork'
import { validPhoto, encodePhoto, photoInputError, photoPreparationError } from '../imageUpload'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

type Entry = LocalInventory['MediaEntry']
const props = defineProps<{
  kind: Entry['category']; resourceId: string; resourceTitle: string
  inventory: Pick<ReturnType<ReturnType<typeof createLocalApi>['forSession']>, 'mediaImage' | 'mediaGallery' | 'changeMedia' | 'mediaLibrary'>
}>()
const artwork = inject(findArtworkKey, null)
const emit = defineEmits<{ expired: []; changed: [number, number]; editing: [boolean] }>()
const gallery = shallowRef<LocalInventory['MediaGalleryEnvelope'] | null>(null)
const selectedId = ref('')
const full = ref<string | null>(null)
const busy = ref(false)
const imageLoading = ref(false)
const editing = ref<'add' | 'manage' | null>(null)
const showLibrary = ref(false)
const libraryChoice = shallowRef<Entry | null>(null)
const file = ref<File | null>(null)
const title = ref('')
const privatePhoto = ref(false)
const error = ref('')
const imageError = ref('')
const inputError = ref('')
const current = computed(() => gallery.value?.data.photos.find(row => row.id === selectedId.value))
const photoPosition = computed(() => {
  const value = gallery.value
  if (!value) return 0
  const index = value.data.photos.findIndex(row => row.id === selectedId.value)
  return index < 0 ? 0 : (value.meta.page - 1) * value.meta.pageSize + index + 1
})
const pageSize = 12
let active = true
let generation = 0
const label = computed(() => props.kind === 'item' ? 'Item photos' : props.kind === 'box' ? 'Box photos' : 'Location photos')

function expired(cause: unknown) {
  if (cause instanceof LocalApiError && cause.status === 401) {
    active = false
    gallery.value = null
    full.value = null
    emit('expired')
    return true
  }
  return false
}
async function select(entry: Entry) {
  const request = ++generation
  selectedId.value = entry.id
  full.value = null
  imageError.value = ''
  if (entry.systemKey) { imageLoading.value = false; return }
  imageLoading.value = true
  try {
    const result = await props.inventory.mediaImage(entry.id)
    if (active && request === generation && result.data.id === entry.id) full.value = result.data.image
  } catch (cause) {
    if (active && request === generation && !expired(cause)) imageError.value = 'Full photograph unavailable.'
  } finally { if (active && request === generation) imageLoading.value = false }
}
async function load(page = 1, preferred = selectedId.value, edge: 'first' | 'last' = 'first') {
  busy.value = true
  error.value = ''
  ++generation
  full.value = null
  imageLoading.value = false
  try {
    let result = await props.inventory.mediaGallery(props.kind, props.resourceId, { page, pageSize })
    if (result.data.photos.length === 0 && page > 1) {
      const last = Math.max(1, Math.ceil(result.meta.totalCount / pageSize))
      result = await props.inventory.mediaGallery(props.kind, props.resourceId, { page: last, pageSize })
    }
    if (!active) return
    gallery.value = result
    artwork?.rememberMedia(props.kind, props.resourceId, result)
    const target = result.data.photos.find(row => row.id === preferred) ?? (edge === 'last' ? result.data.photos.at(-1) : result.data.photos[0])
    selectedId.value = target?.id ?? ''
    if (target) void select(target)
  } catch (cause) {
    if (!active) return
    gallery.value = null
    artwork?.forgetMedia(props.kind, props.resourceId)
    selectedId.value = ''
    if (!expired(cause)) error.value = 'Photographs could not be loaded.'
  } finally { if (active) busy.value = false }
}
function stepPhoto(direction: -1 | 1) {
  const value = gallery.value
  if (!value || busy.value || editing.value || !current.value) return
  const index = value.data.photos.findIndex(row => row.id === selectedId.value)
  const target = value.data.photos[index + direction]
  if (target) void select(target)
  else if (direction === -1 && photoPosition.value > 1) void load(value.meta.page - 1, '', 'last')
  else if (direction === 1 && photoPosition.value < value.meta.totalCount) void load(value.meta.page + 1, '')
}
function open(mode: 'add' | 'manage') {
  if (busy.value || !gallery.value || mode === 'manage' && !current.value) return
  editing.value = mode
  showLibrary.value = false
  libraryChoice.value = null
  file.value = null
  privatePhoto.value = mode === 'manage' && current.value?.visibility === 'private'
  title.value = (mode === 'manage' ? current.value?.title : props.resourceTitle)?.slice(0, 200) || 'Photograph'
  inputError.value = ''
}
function choose(event: Event) {
  const input = event.target as HTMLInputElement
  const next = input.files?.[0]
  input.value = ''
  if (!next) return
  file.value = null
  inputError.value = ''
  if (!validPhoto(next)) { inputError.value = photoInputError; return }
  file.value = next
}
async function change(payload: LocalInventory['MediaChange']) {
  const before = gallery.value
  if (!before || busy.value) return
  busy.value = true
  inputError.value = ''
  artwork?.forgetMedia(props.kind, props.resourceId)
  try {
    const result = await props.inventory.changeMedia(props.kind, props.resourceId, payload, before.data.version)
    if (!active) return
    editing.value = null
    showLibrary.value = false
    libraryChoice.value = null
    file.value = null
    const added = payload.action === 'upload' || payload.action === 'attach'
    const page = added
      ? Math.ceil((before.meta.totalCount + 1) / pageSize) : before.meta.page
    // Read current state, never treat a receipt as the complete gallery.
    await load(page, result.data.mediaId)
    if (active) emit('changed', before.data.version, result.data.version)
  } catch (cause) {
    if (!active || expired(cause)) return
    if (cause instanceof LocalApiError && [400, 413].includes(cause.status)) {
      inputError.value = 'Photograph could not be accepted. Check format, title and size.'
    } else {
      editing.value = null
      gallery.value = null
      full.value = null
      selectedId.value = ''
      error.value = 'Photo change could not be confirmed. Refresh before editing again.'
    }
  } finally { if (active) busy.value = false }
}
async function upload() {
  const chosen = file.value
  const mode = editing.value
  const mediaId = selectedId.value
  const name = title.value.trim()
  if (!chosen || !name || busy.value || !mode) return
  busy.value = true
  let image: string
  try { image = await encodePhoto(chosen) }
  catch { if (active) inputError.value = photoPreparationError; return }
  finally { if (active) busy.value = false }
  if (!active) return
  if (mode === 'manage') await change({ action: 'replace', mediaId, title: name, image })
  else await change({ action: 'upload', title: name, image, visibility: privatePhoto.value ? 'private' : 'household' })
}
function chooseLibrary(entry: Entry) {
  if (!busy.value && editing.value === 'add' && showLibrary.value) libraryChoice.value = entry
}
function attach() {
  const entry = libraryChoice.value
  if (!entry || busy.value || editing.value !== 'add' || !showLibrary.value) return
  void change({ action: 'attach', mediaId: entry.id })
}
function remove() {
  if (current.value) void change({ action: 'detach', mediaId: current.value.id })
}
// A hosting flow can keep its target fixed until photo editing and writes end.
watch(() => busy.value || editing.value !== null, value => emit('editing', value), { flush: 'sync' })
onMounted(() => void load())
onBeforeUnmount(() => { active = false; ++generation })
</script>
<template>
  <section class="item-photo-gallery" :aria-label="label">
    <div v-if="current" class="item-photo-main">
      <img v-if="mediaPreview(current, full)" :src="mediaPreview(current, full)" :alt="current.title" /><p v-else>Artwork unavailable</p>
      <button type="button" class="photo-overlay-control photo-edit" aria-label="Edit selected photo" title="Edit selected photo" :disabled="busy || !!editing" @click="open('manage')"><LocalIcon name="edit" /></button>
      <button v-if="photoPosition > 1" type="button" class="photo-overlay-control photo-prev" aria-label="Previous photo" title="Previous photo" :disabled="busy || !!editing" @click="stepPhoto(-1)"><LocalIcon name="chevron-left" /></button>
      <button v-if="gallery && photoPosition < gallery.meta.totalCount" type="button" class="photo-overlay-control photo-next" aria-label="Next photo" title="Next photo" :disabled="busy || !!editing" @click="stepPhoto(1)"><LocalIcon name="chevron-right" /></button>
      <span v-if="current.visibility === 'private'" class="item-photo-visibility">Private</span>
      <span class="item-photo-count" :aria-label="'Photo ' + photoPosition + ' of ' + gallery?.meta.totalCount + ' photos'">{{ photoPosition }} / {{ gallery?.meta.totalCount }}</span>
    </div>
    <div v-else class="item-media-empty"><LocalIcon name="items" /><span>{{ busy ? 'Loading photos…' : gallery ? (kind === 'item' ? 'No item photo available' : kind === 'box' ? 'No box photo available' : 'No location photo available') : 'Photos unavailable' }}</span></div>
    <p v-if="imageLoading" class="subtle" role="status">Loading full photograph…</p>
    <p v-if="imageError" role="alert">{{ imageError }} <button v-if="current" type="button" class="small-action" @click="select(current)">Retry</button></p>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load()">Refresh</button></p>
    <template v-if="gallery">
      <div class="item-photo-thumbnails media-thumbnail-strip" aria-label="Photo thumbnails">
        <button v-for="entry in gallery.data.photos" :key="entry.id" type="button" :disabled="busy"
          :aria-pressed="selectedId === entry.id" :aria-label="'View photo: ' + entry.title" @click="select(entry)">
          <img v-if="mediaPreview(entry)" :src="mediaPreview(entry)" alt="" loading="lazy" /><span v-else>Unavailable</span>
        </button>
        <button type="button" :disabled="busy" aria-label="Add photo" @click="open('add')">+</button>
      </div>
      <LocalPageNav :meta="gallery.meta" label="Attached photographs" :busy="busy" @page="load" />
    </template>
    <LocalModal v-if="editing" :title="editing === 'add' ? 'Add photograph' : 'Manage photograph'" :close-blocked="busy" @close="!busy && (editing = null)">
      <p class="subtle">Take a photo or choose a JPEG or PNG up to 25 MiB. Photos are resized on this device before upload. HEIC is not supported. New uploads appear in your library; household sharing is the default.</p>
      <template v-if="!showLibrary">
        <label for="media-title">Photo title</label>
        <input id="media-title" v-model="title" maxlength="200" :disabled="busy" />
        <label v-if="editing === 'add'" class="local-privacy-setting">
          <span><strong>Private photograph</strong><small>Only I can view this photograph when enabled.</small></span>
          <input v-model="privatePhoto" type="checkbox" role="switch" class="local-switch" :disabled="busy" />
        </label>
        <p v-else-if="privatePhoto" class="subtle">Replacement remains private.</p>
        <label for="media-file">Choose photograph</label>
        <input id="media-file" type="file" accept="image/jpeg,image/png" :disabled="busy" @change="choose" />
        <label for="media-capture">Take a photograph (camera)</label>
        <input id="media-capture" type="file" accept="image/jpeg,image/png" capture="environment" :disabled="busy" @change="choose" />
        <p v-if="file" class="subtle">Selected: {{ file.name }}</p>
        <p v-if="busy" role="status">Preparing or saving photo…</p>
        <div class="local-form-actions">
          <button type="button" class="local-primary" :disabled="busy || !file || !title.trim()" @click="upload">{{ editing === 'manage' ? 'Replace photo' : 'Upload photo' }}</button>
          <button v-if="editing === 'add'" type="button" class="small-action" :disabled="busy" @click="libraryChoice = null; showLibrary = true">Choose from library</button>
          <button v-if="editing === 'manage'" type="button" class="small-action" :disabled="busy" @click="remove">Remove photo</button>
        </div>
        <p v-if="editing === 'manage'" class="subtle">Replacing or removing affects this resource only. The original stays in the library.</p>
      </template>
      <template v-else>
        <button type="button" class="small-action" :disabled="busy" @click="libraryChoice = null; showLibrary = false">Back to upload</button>
        <LocalMediaPicker :inventory="inventory" :context-name="resourceTitle" :selected-id="libraryChoice?.id" :disabled="busy"
          @selected="chooseLibrary" @clear="libraryChoice = null" @expired="emit('expired')" />
        <p v-if="libraryChoice" class="subtle">Selected: {{ libraryChoice.title }} · {{ libraryChoice.visibility === 'private' ? 'Private — only you' : libraryChoice.visibility === 'system' ? 'System' : 'Household' }}</p>
        <button type="button" class="local-primary" :disabled="busy || !libraryChoice" @click="attach">Attach selected photo</button>
      </template>
      <p v-if="inputError" role="alert">{{ inputError }}</p>
    </LocalModal>
  </section>
</template>
