<script setup lang="ts">
import { computed, ref } from 'vue'
import LocalModal from './LocalModal.vue'
import LocalChoiceButtons from './LocalChoiceButtons.vue'
import { labelMedia, labelLayout, type LabelMedia, type LabelOrientation } from '../labelMedia'
import { labelCode, qrGeometry } from '../labelCode'
import type { LocalInventory } from '../localApi'

const props = defineProps<{
  kind: LocalInventory['LabelResolution']['kind']
  record: Pick<LocalInventory['Container'], 'groupId' | 'id'>
  heading: string
  description?: string | null
  routeControlled?: boolean
  routeOpen?: boolean
}>()
const emit = defineEmits<{ openChange: [boolean] }>()
const localExpanded = ref(false)
const expanded = computed({
  get: () => props.routeControlled ? !!props.routeOpen : localExpanded.value,
  set: (open: boolean) => {
    if (props.routeControlled) emit('openChange', open)
    else localExpanded.value = open
  },
})
const media = ref<LabelMedia>('50x30')
const orientation = ref<LabelOrientation>('landscape')
const mediaOptions = (Object.keys(labelMedia) as LabelMedia[]).map(value => ({
  value, label: value.replace('x', ' × ') + ' mm',
}))
const paper = ref<HTMLElement | null>(null)
const printError = ref('')
const layout = computed(() => labelLayout(media.value, orientation.value, geometry.value?.size ?? 49))
const paperStyle = computed(() => ({
  width: layout.value.width + 'mm', height: layout.value.height + 'mm',
  padding: layout.value.padding + 'mm', gap: layout.value.gap + 'mm',
  flexDirection: layout.value.horizontal ? 'row' as const : 'column' as const,
}))
function printLabel() {
  printError.value = ''
  if (!paper.value) return
  // A separate same-origin blank document prints only this label. No HTML
  // interpolation of inventory text and no remote printer or network calls.
  const target = window.open('', '_blank', 'popup,width=480,height=360')
  if (!target) {
    printError.value = 'Allow pop-ups to open the label print window, then try again.'
    return
  }
  try {
    const doc = target.document
    doc.title = 'BoxTrack label'
    const style = doc.createElement('style')
    style.textContent = `@page { size: ${layout.value.width}mm ${layout.value.height}mm; margin: 0; }
      html, body { margin: 0; padding: 0; background: white; color: black; }
      .local-label-paper { display: flex; box-sizing: border-box; align-items: center; overflow: hidden; }
      .local-label-paper svg { flex: none; display: block; }
      .label-text { flex: 1; min-width: 0; min-height: 0; overflow: hidden; overflow-wrap: anywhere; font-family: Arial, sans-serif; line-height: 1.15; }
      .label-text strong { display: block; font-size: 9pt; }
      .label-text p { font-size: 7pt; margin: 1mm 0 0; }
      @media screen { body { padding: 10px; } }`
    doc.head.append(style)
    doc.body.replaceChildren(doc.importNode(paper.value, true))
    target.opener = null
    target.focus()
    target.print()
  } catch {
    target.close()
    printError.value = 'Unable to open system printing. Try again.'
  }
}
const code = computed(() => labelCode(props.kind, props.record))
const geometry = computed(() => expanded.value ? qrGeometry(code.value) : null)
</script>
<template>
  <div class="local-label-preview">
    <button type="button" class="local-scan-action" :aria-expanded="expanded" @click="expanded = true">
      Print QR label
    </button>
    <LocalModal v-if="geometry" title="Print QR label" @close="expanded = false">
    <section aria-label="QR label preview">
      <div class="label-options">
        <div><label>Label size</label>
          <LocalChoiceButtons v-model="media" label="Label size" :options="mediaOptions" />
        </div>
        <div><label>Orientation</label>
          <LocalChoiceButtons v-model="orientation" label="Orientation" :options="[
            { value: 'landscape', label: 'Landscape' }, { value: 'portrait', label: 'Portrait' }]" />
        </div>
      </div>
      <div ref="paper" class="local-label-paper" :style="paperStyle">
        <svg :viewBox="'0 0 ' + geometry.size + ' ' + geometry.size" role="img" :style="{ width: layout.qr + 'mm', height: layout.qr + 'mm' }" aria-label="BoxTrack QR code" shape-rendering="crispEdges">
          <rect :width="geometry.size" :height="geometry.size" fill="white"/>
          <path :d="geometry.path" fill="black"/>
        </svg>
        <div class="label-text"><strong>{{ heading }}</strong><p v-if="description">{{ description }}</p></div>
      </div>
      <label class="subtle">Label code
        <input :value="code" readonly @focus="($event.target as HTMLInputElement).select()" />
      </label>
      <button type="button" class="local-scan-action" @click="printLabel">Print label</button>
      <p v-if="printError" role="alert">{{ printError }}</p>
      <p class="subtle">Generating a QR does not print, attach or confirm a physical label. In system printing, select matching media, actual size (100%), no margins or headers. Long text may be clipped; scan the QR for live details. Printer calibration is not verified.</p>
    </section>
    </LocalModal>
  </div>
</template>
