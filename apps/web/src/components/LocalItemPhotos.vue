<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue'
import LocalIcon from './LocalIcon.vue'
import LocalModal from './LocalModal.vue'
import { validPhoto, encodePhoto } from '../imageUpload'
import { LocalApiError, type LocalInventory, type createLocalApi } from '../localApi'

const props = defineProps<{ itemId: string; inventory: ReturnType<ReturnType<typeof createLocalApi>['forSession']> }>()
const emit = defineEmits<{ expired: []; changed: [number, number] }>()
const gallery = shallowRef<LocalInventory['ItemPhotoGallery'] | null>(null)
const slots = [1, 2, 3, 4]
const selected = ref(1)
const editing = ref(false)
const file = ref<File | null>(null)
const busy = ref(false)
const error = ref('')
const inputError = ref('')
const photo = (slot: number) => gallery.value?.photos.find(row => row.slot === slot)
const current = computed(() => photo(selected.value))
const imageUrl = (image: string) => 'data:image/jpeg;base64,' + image
let active = true

async function load() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await props.inventory.itemPhotos(props.itemId)
    if (!active) return
    gallery.value = result.data
    if (!current.value) selected.value = result.data.photos[0]?.slot ?? 1
  } catch (cause) {
    if (!active) return
    gallery.value = null
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else error.value = 'Item photographs could not be loaded.'
  } finally { if (active) busy.value = false }
}
function open(slot: number) {
  if (busy.value || !gallery.value) return
  selected.value = slot
  file.value = null
  inputError.value = ''
  editing.value = true
}
function choose(event: Event) {
  const next = (event.target as HTMLInputElement).files?.[0]
  file.value = null
  inputError.value = ''
  if (!next) return
  if (!validPhoto(next)) { inputError.value = 'Choose a JPEG or PNG no larger than 1 MB.'; return }
  file.value = next
}
async function save(remove = false) {
  const before = gallery.value
  const target = selected.value
  const chosen = file.value
  if (!before || busy.value || (remove ? !photo(target) : !chosen)) return
  busy.value = true
  inputError.value = ''
  try {
    const image = remove ? null : await encodePhoto(chosen!)
    if (!active) return
    const result = await props.inventory.setItemPhoto(props.itemId, target, { image }, before.version)
    if (!active) return
    gallery.value = result.data
    if (!current.value) selected.value = result.data.photos[0]?.slot ?? 1
    editing.value = false
    file.value = null
    emit('changed', before.version, result.data.version)
  } catch (cause) {
    if (!active) return
    if (cause instanceof LocalApiError && cause.status === 401) emit('expired')
    else if (cause instanceof LocalApiError && [400, 413].includes(cause.status)) inputError.value = 'Photo could not be accepted. Check format, file size and dimensions.'
    else {
      editing.value = false
      gallery.value = null
      error.value = 'Photo change could not be confirmed. Refresh before editing again.'
    }
  } finally { if (active) busy.value = false }
}
onMounted(() => void load())
onBeforeUnmount(() => { active = false })
</script>

<template>
  <section class="item-photo-gallery" aria-label="Item photos">
    <div v-if="current" class="item-photo-main">
      <img :src="imageUrl(current.image)" alt="Item photograph" />
      <span class="item-photo-count">{{ gallery?.photos.length }} / 4 photos</span>
    </div>
    <div v-else class="item-media-empty"><LocalIcon name="items" /><span>{{ busy ? 'Loading item photos…' : gallery ? 'No item photo available' : 'Item photos unavailable' }}</span></div>
    <p v-if="error" role="alert">{{ error }} <button type="button" class="small-action" @click="load">Refresh</button></p>
    <template v-if="gallery">
      <div class="item-photo-thumbnails" aria-label="Photo slots">
        <button v-for="slot in slots" :key="slot" type="button" :disabled="busy" :aria-pressed="selected === slot"
          :aria-label="photo(slot) ? 'View photo ' + slot : 'Add photo ' + slot"
          @click="photo(slot) ? selected = slot : open(slot)">
          <img v-if="photo(slot)" :src="imageUrl(photo(slot)!.image)" alt="" />
          <span v-else aria-hidden="true">+</span>
        </button>
      </div>
      <button v-if="current" type="button" class="small-action" :disabled="busy" @click="open(selected)">Manage selected photo</button>
      <button v-else type="button" class="small-action" :disabled="busy" @click="open(selected)">Add item photo</button>
    </template>
    <LocalModal v-if="editing" :title="'Item photo ' + selected" @close="!busy && (editing = false)">
      <p class="subtle">JPEG or PNG, up to 1 MB and 12 megapixels. Photos are resized and original metadata is removed.</p>
      <label for="item-photo-file">Choose photograph</label>
      <input id="item-photo-file" type="file" accept="image/jpeg,image/png" :disabled="busy" @change="choose" />
      <p v-if="inputError" role="alert">{{ inputError }}</p>
      <div class="local-form-actions">
        <button type="button" class="local-primary" :disabled="busy || !file" @click="save()">{{ current ? 'Replace photo' : 'Upload photo' }}</button>
        <button v-if="current" type="button" class="small-action" :disabled="busy" @click="save(true)">Remove photo</button>
      </div>
    </LocalModal>
  </section>
</template>
