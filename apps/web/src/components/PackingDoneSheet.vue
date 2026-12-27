<script lang="ts">
import type { LocalInventory } from '../localApi'

export type PackingDoneSummary = {
  box: LocalInventory['Container']; items: number; packedItems: number; newItems: number; truncated: boolean; names: string[]
}
export type PackingDoneAction = 'print' | 'place' | 'another' | 'done' | 'home' | 'keep' | 'switch' | 'close' | 'reopen'
</script>

<script setup lang="ts">
import { computed, useId } from 'vue'
import { locationPath } from '../locationPath'
import type { SessionBox } from '../packingSession'
import BottomSheet from './ui/BottomSheet.vue'
import CombBee from './CombBee.vue'

const props = defineProps<{
  summary: PackingDoneSummary; boxes: SessionBox[]; activeBox: LocalInventory['Container'] | null
  locations: LocalInventory['Location'][]; busy: boolean; error: string
}>()
const emit = defineEmits<{ action: [action: PackingDoneAction, target?: string] }>()
const titleId = useId()
const empty = computed(() => props.summary.items === 0 && !props.summary.truncated)
const others = computed(() => props.boxes.filter(row => row.box.id !== props.summary.box.id))
const switchBox = computed(() => (others.value.find(row => row.state !== 'closed') ?? others.value[0])?.box)
const nextBox = computed(() => props.activeBox?.id !== props.summary.box.id ? props.activeBox : null)
const place = computed(() => props.summary.box.locationId ? locationPath(props.summary.box.locationId, props.locations) : 'No location')
const extra = computed(() => props.summary.items - props.summary.names.length)
</script>

<template>
  <BottomSheet class="comb-done-dialog" :open="true" :labelledby="titleId" :close-blocked="busy" @close="emit('action', empty ? 'keep' : 'done')">
    <div class="comb-done-sheet">
      <div v-if="empty" class="comb-done-art comb-done-empty-art" aria-hidden="true">
        <CombBee :size="64" />
        <svg width="104" height="76" viewBox="0 0 104 76" fill="none" stroke="var(--color-primary)" stroke-width="2.6" stroke-linejoin="round" focusable="false" aria-hidden="true">
          <path d="M20 30 52 14 84 30 52 46Z" fill="#FBF5E6"/>
          <path d="M20 30 52 46 84 30 84 64 52 74 20 64Z" fill="#F5EACD"/>
          <path d="M52 46V74M20 30 3 17 35 1 52 14M52 14 69 1 101 17 84 30" fill="#FBF5E6"/>
        </svg>
      </div>
      <div v-else class="comb-done-art comb-done-packed-art" aria-hidden="true">
        <CombBee :size="120" />
        <svg class="comb-done-confetti" viewBox="0 0 300 100" width="300" height="100" focusable="false" aria-hidden="true">
          <path d="M22 15 31 10 40 15 40 25 31 30 22 25Z" fill="var(--color-scan)"/>
          <circle cx="78" cy="17" r="4" fill="var(--color-pack)"/>
          <circle cx="13" cy="62" r="3" fill="var(--color-primary)"/>
          <path d="M54 78 60 74 66 78 66 86 60 90 54 86Z" fill="var(--color-celebrate)"/>
          <path d="M250 11 258 6 266 11 266 21 258 26 250 21Z" fill="var(--color-pack)"/>
          <path d="M224 66 232 61 240 66 240 76 232 81 224 76Z" fill="var(--color-scan)"/>
          <circle cx="209" cy="36" r="4" fill="var(--color-primary)"/>
          <circle cx="282" cy="50" r="3" fill="var(--color-celebrate)"/>
        </svg>
      </div>
      <h2 :id="titleId">Box {{ summary.box.number }} is {{ empty ? 'still empty' : 'packed!' }}</h2>
      <p v-if="error" role="alert">{{ error }}</p>
      <template v-if="empty">
        <p>Nothing has been packed in it yet. Keep it open and come back, or switch boxes.</p>
        <button type="button" class="comb-pack-action" :disabled="busy" @click="emit('action', 'keep')">Keep packing Box {{ summary.box.number }}</button>
        <button v-if="switchBox" type="button" class="comb-done-outline" :disabled="busy" @click="emit('action', 'switch', switchBox.id)">Switch to Box {{ switchBox.number }}</button>
        <button type="button" class="comb-done-link" :disabled="busy" @click="emit('action', 'close')">Close it anyway</button>
      </template>
      <template v-else>
        <p class="comb-done-subtitle">Closed · {{ summary.box.label || 'Untitled box' }} · {{ place }}
          <button type="button" class="comb-done-link" :disabled="busy" @click="emit('action', 'reopen')">Reopen</button>
        </p>
        <dl class="comb-done-stats">
          <div><dt>kinds</dt><dd>{{ summary.items }}{{ summary.truncated ? '+' : '' }}</dd></div>
          <div><dt>packed</dt><dd>{{ summary.packedItems }}</dd></div>
          <div><dt>new today</dt><dd>{{ summary.newItems }}</dd></div>
        </dl>
        <p v-if="summary.names.length" class="comb-done-names">{{ summary.names.join(', ') }}<strong v-if="extra > 0"> +{{ extra }} more</strong></p>
        <button type="button" class="local-primary" :disabled="busy" @click="emit('action', 'print')">Print label</button>
        <div class="comb-done-actions">
          <button type="button" class="local-scan-action" :disabled="busy" @click="emit('action', 'place')">Place it</button>
          <button type="button" class="comb-pack-action" :disabled="busy" @click="emit('action', nextBox ? 'done' : 'another')">{{ nextBox ? 'Next: Box ' + nextBox.number : 'Pack another box' }}</button>
        </div>
        <button type="button" class="comb-done-link" :disabled="busy" @click="emit('action', 'home')">Back to Home</button>
      </template>
    </div>
  </BottomSheet>
</template>

<style scoped>
.comb-sheet.comb-done-dialog { background: var(--color-surface); }
.comb-done-sheet { display: grid; gap: 10px; text-align: center; color: var(--color-ink); overflow-wrap: anywhere; padding: 2px 2px 4px; }
.comb-done-sheet h2 { font: 600 1.75rem/1.15 var(--font-display); margin: 0; color: var(--color-ink); }
.comb-done-sheet p { margin: 0; color: var(--color-ink); font-size: .94rem; line-height: 1.45; }
.comb-done-art { display: grid; place-items: center; position: relative; justify-self: center; width: min(100%, 300px); }
.comb-done-confetti { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
.comb-done-empty-art > svg:first-child { margin-bottom: -14px; z-index: 1; }
.comb-done-sheet .comb-done-subtitle { line-height: 1.3; }
.comb-done-sheet button { font: 700 .94rem/1.2 Inter, sans-serif; min-height: 44px; min-width: 44px; border-radius: var(--radius-md); padding: 12px; }
.comb-done-sheet button:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 2px; }
.comb-done-sheet button:disabled { opacity: .55; cursor: default; }
.comb-done-outline { background: transparent; border: 2px solid var(--color-primary); color: var(--color-primary); }
.comb-done-link { border: 0; background: transparent; color: var(--color-primary); text-decoration: underline; text-underline-offset: 2px; }
.comb-done-subtitle .comb-done-link { padding: 0 4px; margin-block: -4px; }
.comb-done-stats { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin: 0; }
.comb-done-stats div { display: flex; flex-direction: column-reverse; align-items: center; background: var(--color-card); padding: 10px 4px; border-radius: var(--radius-md); }
.comb-done-stats dd { font: 700 1.55rem/1.2 var(--font-display); margin: 0; }
.comb-done-stats dt { font-size: .85rem; color: var(--color-ink); }
.comb-done-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
</style>
