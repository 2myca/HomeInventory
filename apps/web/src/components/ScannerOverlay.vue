<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { mapFramePoint, mapFrameRect, type OutlineState, type VideoFit } from '../scanOverlay'
import { centreCrop } from '../scanPasses'
import type { ScanSymbol } from '../productBarcode'

const props = defineProps<{ video: HTMLVideoElement | null; guide: boolean; state: OutlineState; symbols: ScanSymbol[] }>()
const dimensions = ref({ vw: 0, vh: 0, w: 0, h: 0, fit: 'contain' as VideoFit })
const reduced = ref(false)
const motion = window.matchMedia?.('(prefers-reduced-motion: reduce)')
function motionChanged() { reduced.value = motion?.matches ?? false }
motionChanged()
motion?.addEventListener?.('change', motionChanged)
onBeforeUnmount(() => motion?.removeEventListener?.('change', motionChanged))

watch(() => props.video, (video, _, cleanup) => {
  if (!video) return
  const measure = () => {
    const { width: w, height: h } = video.getBoundingClientRect()
    dimensions.value = { vw: video.videoWidth, vh: video.videoHeight, w, h, fit: getComputedStyle(video).objectFit === 'cover' ? 'cover' : 'contain' }
  }
  const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(measure) : null
  observer?.observe(video)
  video.addEventListener('loadedmetadata', measure)
  video.addEventListener('resize', measure)
  window.addEventListener('resize', measure)
  measure()
  cleanup(() => {
    observer?.disconnect()
    video.removeEventListener('loadedmetadata', measure)
    video.removeEventListener('resize', measure)
    window.removeEventListener('resize', measure)
  })
}, { immediate: true, flush: 'post' })

const guideRect = computed(() => {
  const { vw, vh, w, h, fit } = dimensions.value
  return vw && vh && w && h ? mapFrameRect(centreCrop(vw, vh), vw, vh, w, h, fit) : null
})
const polygons = computed(() => {
  const { vw, vh, w, h, fit } = dimensions.value
  if (!guideRect.value) return []
  return props.symbols.map(symbol => symbol.corners.map(point => {
    const { x, y } = mapFramePoint(point, vw, vh, w, h, fit)
    return x + ',' + y
  }).join(' '))
})
const dim = computed(() => {
  const { w, h } = dimensions.value, r = guideRect.value!
  return `M0 0H${w}V${h}H0Z M${r.x} ${r.y}h${r.width}v${r.height}h-${r.width}Z`
})
const brackets = computed(() => {
  const { x, y, width, height } = guideRect.value!
  const right = x + width, bottom = y + height, n = Math.min(18, width / 5, height / 4), r = n / 3
  return `M${x} ${y+n}V${y+r}Q${x} ${y} ${x+r} ${y}H${x+n}
    M${right-n} ${y}H${right-r}Q${right} ${y} ${right} ${y+r}V${y+n}
    M${right} ${bottom-n}V${bottom-r}Q${right} ${bottom} ${right-r} ${bottom}H${right-n}
    M${x+n} ${bottom}H${x+r}Q${x} ${bottom} ${x} ${bottom-r}V${bottom-n}`
})
</script>

<template>
  <svg v-if="guideRect" class="scanner-overlay" :viewBox="`0 0 ${dimensions.w} ${dimensions.h}`" aria-hidden="true" :data-state="state">
    <g v-if="guide">
      <path :d="dim" fill="#1b2a1f" fill-opacity=".35" fill-rule="evenodd" />
      <path class="scanner-brackets" :d="brackets" />
      <svg :x="guideRect.x" :y="guideRect.y" :width="guideRect.width" :height="guideRect.height" overflow="hidden">
        <line class="scanner-centre" x1="0" x2="100%" y1="50%" y2="50%" />
        <line class="scanner-laser" :class="{ 'scanner-laser-moving': !reduced }" x1="0" x2="100%" y1="50%" y2="50%" />
      </svg>
    </g>
    <g v-for="(points, i) in polygons" :key="i" class="scanner-detection" :class="{ 'scanner-detection-accepted': state === 'accepted' }">
      <polygon :points="points" class="scanner-outline-edge" />
      <polygon :points="points" class="scanner-outline-colour" />
    </g>
  </svg>
</template>

<style scoped>
.scanner-overlay { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: hidden; }
.scanner-brackets { fill: none; stroke: var(--color-scan); stroke-width: 3; stroke-linecap: round; }
.scanner-centre { stroke: var(--color-scan); stroke-opacity: .5; stroke-width: 1; }
.scanner-laser { stroke: var(--color-scan); stroke-width: 2; }
@media (prefers-reduced-motion: no-preference) {
  .scanner-laser-moving { animation: scanner-sweep 1.6s ease-in-out infinite; transform-box: view-box; }
  @keyframes scanner-sweep { 0%, 100% { transform: translateY(-44%); } 50% { transform: translateY(44%); } }
}
.scanner-detection polygon { fill: none; stroke-linejoin: round; stroke-dasharray: 6 4; }
.scanner-outline-edge { stroke: #fff; stroke-width: 5; }
.scanner-outline-colour { stroke: #a85b00; stroke-width: 3; }
/* Pending uses the steady amber dashed outline, even with reduced motion. */
.scanner-detection-accepted polygon { stroke-dasharray: none; }
.scanner-detection-accepted .scanner-outline-colour { stroke: #087b3d; }
</style>
