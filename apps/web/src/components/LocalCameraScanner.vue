<script lang="ts">
// Module scope: explain a missing decoder once per page load, not per camera start.
let decoderFailureReported = false
</script>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import jsQR from 'jsqr'
import ScannerOverlay from './ScannerOverlay.vue'
import { toFrameRead, useScanOutline } from '../scanOverlay'
import { createScannerFeedback, readScannerPrefs } from '../scannerPrefs'
import { createCameraScanner } from '../cameraScanner'
import { isLabelCode } from '../labelCode'
import { cameraRead, decodeProductBarcode, isStoredBarcode, nativeProductDetector, type CameraRead } from '../productBarcode'
import { useAppUpdateStore } from '../stores/appUpdate'
import { cameraResolution, centreCrop, createConfirmation, createPassPlanner, createResolutionFallback, FRAME_INTERVAL_MS, onlyCode, OVERVIEW_EDGE, type Region, type ScanPass } from '../scanPasses'

const props = defineProps<{ autoStart?: boolean; productCodes?: boolean; phoneLayout?: boolean }>()
const emit = defineEmits<{ code: [string] }>()
const appUpdate = useAppUpdateStore()
const video = ref<HTMLVideoElement | null>(null)
const action = ref<HTMLButtonElement | null>(null)
function focusAction() { action.value?.focus() }
defineExpose({ focusAction })
const active = ref(false)
watch(() => props.phoneLayout, async () => {
  // Stop is replaced at the breakpoint. Preserve focus if it was on that control.
  if (!active.value || document.activeElement !== action.value) return
  await nextTick()
  if (active.value && document.activeElement === document.body) focusAction()
})
const error = ref('')
const productCameraAvailable = ref(false)
const outline = useScanOutline()
const { state, symbols, message } = outline
let feedback: ReturnType<typeof createScannerFeedback> | null = null
let scanner: ReturnType<typeof createCameraScanner> | null = null
let generation = 0

function stop() {
  ++generation
  scanner?.stop()
  scanner = null
  active.value = false
  productCameraAvailable.value = false
  outline.clear()
  feedback?.close()
  feedback = null
}

async function start(gesture = false) {
  stop()
  error.value = ''
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    error.value = props.productCodes ? 'Camera unavailable. Enter a label code or barcode instead.' : 'Camera unavailable. Enter the label code instead.'
    return
  }
  const current = generation
  feedback = createScannerFeedback(readScannerPrefs())
  // Auto-start normally follows the parent Scan tap; never arm from a background mount.
  if (gesture || navigator.userActivation?.isActive) feedback.arm()
  active.value = true
  await nextTick()
  if (current !== generation || !video.value) return
  const canvas = document.createElement('canvas')
  const context = canvas.getContext('2d', { willReadFrequently: true })
  if (!context) {
    stop()
    error.value = props.productCodes ? 'Camera unavailable. Enter a label code or barcode instead.' : 'Camera unavailable. Enter the label code instead.'
    return
  }
  let software: ((pixels: ImageData) => Promise<CameraRead>) | null = null
  if (props.productCodes) {
    let decoder: typeof import('../softwareBarcodeBrowser') | null = null
    try {
      decoder = await import('../softwareBarcodeBrowser')
      await decoder.loadSoftwareBarcode()
      software = decoder.readSoftwareBarcodes
    } catch (cause) {
      // QR, the native detector and manual entry still work, but never hide why.
      if (!decoderFailureReported) {
        decoderFailureReported = true
        console.warn('The product barcode decoder failed to load. Using the remaining scan options.', cause)
      }
      // Without the module its chunk is gone. With it, the file that it needs
      // may be. Ask in the background: the fallback below must not wait.
      if (!decoder) appUpdate.report()
      else void decoder.decoderFileMissing().then(missing => { if (missing) appUpdate.report() })
    }
  }
  if (current !== generation || !video.value) return
  const detector = props.productCodes && !software ? await nativeProductDetector() : null
  if (current !== generation || !video.value) return
  productCameraAvailable.value = software !== null || detector !== null
  const centreContext = software && document.createElement('canvas').getContext('2d', { willReadFrequently: true })
  const planner = createPassPlanner(FRAME_INTERVAL_MS)
  let confirm = createConfirmation()
  const shouldFallback = createResolutionFallback()
  function capture(target: CanvasRenderingContext2D, element: HTMLVideoElement, from: Region, scale: number) {
    const width = target.canvas.width = Math.max(1, Math.round(from.width * scale))
    const height = target.canvas.height = Math.max(1, Math.round(from.height * scale))
    target.drawImage(element, from.x, from.y, from.width, from.height, 0, 0, width, height)
    return target.getImageData(0, 0, width, height)
  }
  async function readOverview(element: HTMLVideoElement, scale: number): Promise<CameraRead> {
    const region = { x: 0, y: 0, width: element.videoWidth, height: element.videoHeight }
    const pixels = capture(context!, element, region, scale)
    const qr = jsQR(pixels.data, pixels.width, pixels.height, { inversionAttempts: 'dontInvert' })
    const location = qr?.location
    const read = qr && isLabelCode(qr.data)
      ? { codes: [qr.data], tooSmall: null, shortSeen: false, symbols: location ? [{
        code: qr.data, corners: [location.topLeftCorner, location.topRightCorner, location.bottomRightCorner, location.bottomLeftCorner],
      }] : [] }
      : software ? await software(pixels) : detector ? await decodeProductBarcode(detector, canvas) : cameraRead([])
    return toFrameRead(read, region, pixels.width, pixels.height)
  }
  async function readCentre(element: HTMLVideoElement): Promise<CameraRead> {
    const region = centreCrop(element.videoWidth, element.videoHeight)
    const pixels = capture(centreContext!, element, region, 1)
    return toFrameRead(await software!(pixels), region, pixels.width, pixels.height)
  }
  async function accept(read: CameraRead, code: string) {
    outline.observe(read, code)
    feedback?.play()
    await outline.holdAccepted()
    return current === generation ? code : null
  }
  scanner = createCameraScanner(video.value, {
    acceptCode: value => isLabelCode(value) || (!!props.productCodes && isStoredBarcode(value)),
    acquire: () => navigator.mediaDevices.getUserMedia({
      audio: false, video: { facingMode: { ideal: 'environment' }, ...cameraResolution(true) },
    }),
    async decode(element) {
      if (element.readyState < 2 || !element.videoWidth || !element.videoHeight) return null
      const scale = Math.min(1, OVERVIEW_EDGE / Math.max(element.videoWidth, element.videoHeight))
      // The crop only adds detail when the overview had to be downsampled.
      const passes: ScanPass[] = centreContext && scale < 1 ? planner.next() : ['overview']
      const frameStarted = performance.now()
      let observed: CameraRead | null = null
      for (const pass of passes) {
        const started = performance.now()
        const read = pass === 'overview' ? await readOverview(element, scale) : await readCentre(element)
        const finished = performance.now()
        if (current !== generation) return null
        planner.record(pass, finished - started)
        const code = onlyCode(read.codes)
        // A Comb label has its own strict format; one reading is enough.
        if (code && isLabelCode(code)) return accept(read, code)
        const accepted = confirm(pass, read, started, finished)
        if (accepted) return accept(read, accepted)
        // Several codes in the overview are ambiguous; do not read this frame's crop.
        if (read.codes.length || read.tooSmall || read.shortSeen) observed = read
        if (read.codes.length > 1) break
        // Publish the first read before another pass can confirm it.
        if (read.codes.length === 1) outline.observe(read, null)
      }
      // Publish at most one state per frame. Blank passes do not overwrite a
      // detection immediately (the slow-device planner alternates passes).
      if (observed) outline.observe(observed, null)
      const frameEnded = performance.now()
      // Local PerformanceObserver measurements (no barcode, network or
      // retained buffer). Used by the served-build decode benchmark.
      if (typeof performance.measure === 'function') {
        const name = 'comb-scanner-decode'
        performance.measure(name, { start: frameStarted, end: frameEnded,
          detail: { width: element.videoWidth, height: element.videoHeight } })
        performance.clearMeasures(name)
      }
      if (shouldFallback(element.videoWidth, element.videoHeight, frameEnded - frameStarted)) {
        const track = (element.srcObject as MediaStream | null)?.getVideoTracks?.()[0]
        try {
          // Preserve the stream, permissions and preview. Some cameras cannot
          // renegotiate; in that case retain the existing alternating planner.
          await track?.applyConstraints(cameraResolution(false))
          if (current === generation) { confirm = createConfirmation(); outline.clear() }
        } catch { /* Camera refused the ideal resolution; keep scanning. */ }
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
    error.value = props.productCodes ? "Couldn't use camera. Check permissions or enter a label code or barcode." : "Couldn't use camera. Check permissions or enter the label code."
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
    <p v-if="phoneLayout && error" role="alert" class="alert">{{ error }}</p>
    <button v-if="!active" ref="action" type="button" class="local-scan-action" @click="start(true)">Scan with camera</button>
    <template v-else>
      <!-- Only the Stop control changes position; keep the video and status mounted on resize. -->
      <button v-if="!phoneLayout" ref="action" type="button" class="small-action" aria-label="Stop camera" @click="stop">Stop</button>
      <div class="scanner-preview">
        <video ref="video" autoplay muted playsinline aria-label="Camera preview" />
        <ScannerOverlay :video="video" :guide="productCameraAvailable" :state="state" :symbols="symbols" />
      </div>
      <p>{{ productCameraAvailable ? 'Aim at a barcode or Comb label.' : 'Aim at a Comb label.' }}</p>
      <p role="status" aria-live="polite" aria-atomic="true">{{ message }}</p>
      <p v-if="productCodes && !productCameraAvailable" class="subtle">Barcode scanning unavailable. Enter a barcode or use a keyboard scanner.</p>
      <button v-if="phoneLayout" ref="action" type="button" class="small-action" aria-label="Stop camera" @click="stop">Stop</button>
    </template>
    <p v-if="!phoneLayout && error" role="alert" class="alert">{{ error }}</p>
  </div>
</template>
