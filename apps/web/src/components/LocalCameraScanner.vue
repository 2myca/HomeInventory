<script lang="ts">
// Module scope: explain a missing decoder once per page load, not per camera start.
let decoderFailureReported = false
</script>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import jsQR from 'jsqr'
import { createCameraScanner } from '../cameraScanner'
import { isLabelCode } from '../labelCode'
import { cameraRead, decodeProductBarcode, isStoredBarcode, nativeProductDetector, type CameraRead } from '../productBarcode'
import { centreCrop, createConfirmation, createPassPlanner, FRAME_INTERVAL_MS, onlyCode, OVERVIEW_EDGE, type Region, type ScanPass } from '../scanPasses'

const props = defineProps<{ autoStart?: boolean; productCodes?: boolean }>()
const emit = defineEmits<{ code: [string] }>()
const video = ref<HTMLVideoElement | null>(null)
const active = ref(false)
const error = ref('')
const productCameraAvailable = ref(false)
const hint = ref<'' | 'Move closer' | 'Short barcode: type it in instead.'>('')
let scanner: ReturnType<typeof createCameraScanner> | null = null
let generation = 0

function stop() {
  ++generation
  scanner?.stop()
  scanner = null
  active.value = false
  hint.value = ''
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
  let software: ((pixels: ImageData) => Promise<CameraRead>) | null = null
  if (props.productCodes) {
    try {
      const decoder = await import('../softwareBarcodeBrowser')
      await decoder.loadSoftwareBarcode()
      software = decoder.readSoftwareBarcodes
    } catch (cause) {
      // QR, the native detector and manual entry still work, but never hide why.
      if (!decoderFailureReported) {
        decoderFailureReported = true
        console.warn('The product barcode decoder failed to load. Using the remaining scan options.', cause)
      }
    }
  }
  if (current !== generation || !video.value) return
  const detector = props.productCodes && !software ? await nativeProductDetector() : null
  if (current !== generation || !video.value) return
  productCameraAvailable.value = software !== null || detector !== null
  const centreContext = software && document.createElement('canvas').getContext('2d', { willReadFrequently: true })
  const planner = createPassPlanner(FRAME_INTERVAL_MS)
  const confirm = createConfirmation()
  function capture(target: CanvasRenderingContext2D, element: HTMLVideoElement, from: Region, scale: number) {
    const width = target.canvas.width = Math.max(1, Math.round(from.width * scale))
    const height = target.canvas.height = Math.max(1, Math.round(from.height * scale))
    target.drawImage(element, from.x, from.y, from.width, from.height, 0, 0, width, height)
    return target.getImageData(0, 0, width, height)
  }
  async function readOverview(element: HTMLVideoElement, scale: number): Promise<CameraRead> {
    const pixels = capture(context!, element, { x: 0, y: 0, width: element.videoWidth, height: element.videoHeight }, scale)
    const qr = jsQR(pixels.data, pixels.width, pixels.height, { inversionAttempts: 'dontInvert' })?.data
    if (qr && isLabelCode(qr)) return { codes: [qr], tooSmall: null, shortSeen: false }
    if (software) return software(pixels)
    return detector ? decodeProductBarcode(detector, canvas) : cameraRead([])
  }
  function readCentre(element: HTMLVideoElement): Promise<CameraRead> {
    return software!(capture(centreContext!, element, centreCrop(element.videoWidth, element.videoHeight), 1))
  }
  scanner = createCameraScanner(video.value, {
    acceptCode: value => isLabelCode(value) || (!!props.productCodes && isStoredBarcode(value)),
    acquire: () => navigator.mediaDevices.getUserMedia({
      audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
    }),
    async decode(element) {
      if (element.readyState < 2 || !element.videoWidth || !element.videoHeight) return null
      const scale = Math.min(1, OVERVIEW_EDGE / Math.max(element.videoWidth, element.videoHeight))
      // The crop only adds detail when the overview had to be downsampled.
      const passes: ScanPass[] = centreContext && scale < 1 ? planner.next() : ['overview']
      for (const pass of passes) {
        const started = performance.now()
        const read = pass === 'overview' ? await readOverview(element, scale) : await readCentre(element)
        const finished = performance.now()
        if (current !== generation) return null
        planner.record(pass, finished - started)
        const code = onlyCode(read.codes)
        // A Comb label has its own strict format; one reading is enough.
        if (code && isLabelCode(code)) return code
        if (code) hint.value = ''
        else if (read.tooSmall) hint.value = 'Move closer'
        else if (read.shortSeen && !read.codes.length) hint.value = 'Short barcode: type it in instead.'
        const accepted = confirm(pass, read, started, finished)
        // Several codes in the overview are ambiguous; do not read this frame's crop.
        if (accepted || read.codes.length > 1) return accepted
      }
      return null
    },
    schedule: callback => window.setTimeout(callback, FRAME_INTERVAL_MS),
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
    <button v-if="!active" type="button" class="local-scan-action" @click="start">Scan with camera</button>
    <template v-else>
      <button type="button" class="small-action" @click="stop">Stop camera</button>
      <video ref="video" autoplay muted playsinline aria-label="Live code scanner camera preview" />
      <p role="status">{{ productCameraAvailable ? 'Point the camera at a Comb QR or product barcode.' : 'Point the camera at a Comb QR label.' }} The camera stops after one valid code.</p>
      <p v-if="hint" role="status">{{ hint }}</p>
      <p v-if="productCodes && !productCameraAvailable" class="subtle">Product barcode camera decoding is not available in this browser. Enter the barcode or use a keyboard scanner below.</p>
    </template>
    <p v-if="error" role="alert" class="alert">{{ error }}</p>
  </div>
</template>
