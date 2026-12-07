<script setup lang="ts">
import { computed, ref } from 'vue'
import { labelCode, qrGeometry } from '../labelCode'
import type { LocalInventory } from '../localApi'

const props = defineProps<{
  kind: LocalInventory['LabelResolution']['kind']
  record: Pick<LocalInventory['Container'], 'groupId' | 'id'>
  heading: string
  description?: string | null
}>()
const expanded = ref(false)
const code = computed(() => labelCode(props.kind, props.record))
const geometry = computed(() => expanded.value ? qrGeometry(code.value) : null)
</script>
<template>
  <div class="local-label-preview">
    <button type="button" class="small-action" :aria-expanded="expanded" @click="expanded = !expanded">
      {{ expanded ? 'Hide label preview' : 'Preview QR label' }}
    </button>
    <section v-if="geometry" aria-label="QR label preview">
      <div class="local-label-paper">
        <svg :viewBox="'0 0 ' + geometry.size + ' ' + geometry.size" role="img" aria-label="BoxTrack QR code" shape-rendering="crispEdges">
          <rect :width="geometry.size" :height="geometry.size" fill="white"/>
          <path :d="geometry.path" fill="black"/>
        </svg>
        <div><strong>{{ heading }}</strong><p v-if="description">{{ description }}</p></div>
      </div>
      <label class="subtle">Label code
        <input :value="code" readonly @focus="($event.target as HTMLInputElement).select()" />
      </label>
      <p class="subtle">Preview only. Generating a QR does not print, attach or confirm a physical label.</p>
    </section>
  </div>
</template>
