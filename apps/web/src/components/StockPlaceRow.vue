<script setup lang="ts">
import ActionMenu from './ui/ActionMenu.vue'
import LocalIcon from './LocalIcon.vue'

type Action = { label: string; onSelect: () => void | Promise<void>; disabled?: boolean }
defineProps<{
  name: string; quantity: string; boxName?: string; boxHref?: string; placeName: string; placeHref?: string
  pills: { key: string; label: string }[]; actions: Action[]; detail?: string
  expandable?: boolean; expanded?: boolean; controls?: string; disabled?: boolean
}>()
const emit = defineEmits<{ view: []; toggle: [] }>()
</script>

<template>
  <div class="stock-place-line">
    <button v-if="expandable" type="button" class="stock-chevron" :aria-label="(expanded ? 'Collapse ' : 'Expand ') + name + ' ' + quantity"
      :aria-expanded="expanded" :aria-controls="controls" :disabled="disabled" @click="emit('toggle')">
      <LocalIcon name="chevron-right" :class="{ 'is-expanded': expanded }" />
    </button>
    <span v-else class="stock-chevron-spacer" aria-hidden="true" />
    <button type="button" class="stock-primary" :aria-label="'View ' + name + ' ' + quantity" :disabled="disabled" @click="emit('view')">
      <span class="item-stock-icon"><LocalIcon :name="boxName ? 'box' : 'location'" /></span>
      <span class="stock-title"><strong>{{ name }} <span class="item-stock-row-quantity">{{ quantity }}</span></strong>
        <small v-if="detail">{{ detail }}</small>
      </span>
    </button>
    <div class="stock-place-context">
      <a v-if="boxHref" :href="boxHref" class="stock-place-link stock-box-link">{{ boxName }}</a>
      <a v-if="placeHref" :href="placeHref" class="stock-place-link">{{ placeName }}</a>
      <span v-else class="stock-place-unknown">{{ placeName }}</span>
    </div>
    <div v-if="pills.length" class="stock-pills">
      <span v-for="pill in pills" :key="pill.key" class="item-use-pill" :class="'item-use-' + pill.key">{{ pill.label }}</span>
    </div>
    <ActionMenu class="stock-more" :label="'More actions for ' + name + ' ' + quantity + (detail ? ', ' + detail : '')" :items="actions" />
  </div>
</template>

<style scoped>
.stock-place-line { display: grid; grid-template-columns: 44px minmax(0, 1fr) minmax(0, 1fr) auto 44px; align-items: center; gap: 8px; min-width: 0; }
.stock-chevron, .stock-primary { background: transparent; border: 0; color: var(--color-ink); min-height: 44px; cursor: pointer; }
.stock-chevron { min-width: 44px; padding: 0; display: grid; place-items: center; }
.stock-chevron .local-icon { transition: transform .15s; }
.stock-chevron .is-expanded { transform: rotate(90deg); }
.stock-primary { display: flex; align-items: center; gap: 10px; text-align: left; padding: 4px 0; min-width: 0; }
.stock-title { display: flex; flex-direction: column; min-width: 0; gap: 4px; overflow-wrap: anywhere; }
.stock-title small, .stock-place-unknown { color: var(--color-secondary); }
.stock-place-context { display: flex; flex-wrap: wrap; align-items: center; column-gap: 8px; min-width: 0; overflow-wrap: anywhere; }
.stock-place-link { display: inline-flex; align-items: center; min-height: 44px; min-width: 44px; color: var(--color-primary); text-decoration: underline; }
.stock-box-link { font-weight: 700; }
.stock-pills { display: flex; flex-wrap: wrap; gap: 4px; }
.item-use-pill { border-radius: 999px; padding: 4px 10px; font-size: .85rem; font-weight: 600; color: var(--color-ink); white-space: nowrap; }
.item-use-sale { background: var(--color-pack); }
.item-use-household { background: var(--color-scan); }
.item-use-unassigned { background: var(--color-border); }
.stock-more { justify-self: end; grid-column: -2; grid-row: 1; }
.stock-primary:focus-visible, .stock-chevron:focus-visible, .stock-place-link:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 2px; border-radius: 4px; }
@container (max-width: 780px) {
  .stock-place-line { grid-template-columns: 44px minmax(0, 1fr) 44px; gap: 2px 6px; }
  .stock-primary { grid-column: 2; }
  .stock-place-context, .stock-pills { grid-column: 2; }
  .stock-place-context { gap: 0 8px; }
  .stock-pills { margin-bottom: 4px; }
}
@container (max-width: 340px) {
  .stock-place-line { column-gap: 2px; }
  .stock-primary { gap: 5px; }
  .stock-primary .item-stock-icon { width: 28px; height: 28px; }
}
</style>
