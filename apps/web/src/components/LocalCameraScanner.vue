<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import jsQR from 'jsqr'
import { createCameraScanner } from '../cameraScanner'

const props = defineProps<{ autoStart?: boolean }>()
const emit = defineEmits<{ code: [string] }>()
const video = ref<HTMLVideoElement | null>(null)
const active = ref(false)
const error = ref('')
let scanner: ReturnType<typeof createCameraScanner> | null = null
let generation = 0

function stop() {
  ++generation
  scanner?.stop()
  scanner = null
  active.value = false
}

async function start() {
  stop()
  error.value = ''
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    error.value = 'Camera access requires a supported browser and HTTPS. Enter the label code manually instead.'
    return
  }
  const current = generation
  active.value = true
  await nextTick()
  if (current !== generation || !video.value) return
  const canvas = document.createElement('canvas')
  const context = canvas.getContext('2d', { willReadFrequently: true })
  if (!context) {
    stop()
    error.value = 'Camera decoding is unavailable. Enter the label code manually instead.'
    return
  }
  scanner = createCameraScanner(video.value, {
    acquire: () => navigator.mediaDevices.getUserMedia({
      audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
    }),
    async decode(element) {
      if (element.readyState < 2 || !element.videoWidth || !element.videoHeight) return null
      const scale = Math.min(1, 960 / Math.max(element.videoWidth, element.videoHeight))
      canvas.width = Math.max(1, Math.round(element.videoWidth * scale))
      canvas.height = Math.max(1, Math.round(element.videoHeight * scale))
      context.drawImage(element, 0, 0, canvas.width, canvas.height)
      const pixels = context.getImageData(0, 0, canvas.width, canvas.height)
      return jsQR(pixels.data, pixels.width, pixels.height, { inversionAttempts: 'dontInvert' })?.data ?? null
    },
    schedule: callback => window.setTimeout(callback, 150),
    cancel: id => window.clearTimeout(id),
  }, code => {
    stop()
    emit('code', code)
  }, () => {
    stop()
    error.value = 'Unable to use the camera. Check camera permissions or enter the label code manually.'
  })
  await scanner.start()
}

function visibilityChanged() {
  if (document.hidden) stop()
}
onMounted(() => {
  document.addEventListener('visibilitychange', visibilityChanged)
  window.addEventListener('pagehide', stop)
  if (props.autoStart) void start()
})
onBeforeUnmount(() => {
  stop()
  document.removeEventListener('visibilitychange', visibilityChanged)
  window.removeEventListener('pagehide', stop)
})
</script>

<template>
  <div class="local-camera-scanner">
    <button v-if="!active" type="button" class="small-action" @click="start">Scan with camera</button>
    <template v-else>
      <button type="button" class="small-action" @click="stop">Stop camera</button>
      <video ref="video" autoplay muted playsinline aria-label="Live QR camera preview" />
      <p role="status">Point the camera at a BoxTrack QR label. The camera stops after one valid code.</p>
    </template>
    <p v-if="error" role="alert" class="alert">{{ error }}</p>
  </div>
</template>
