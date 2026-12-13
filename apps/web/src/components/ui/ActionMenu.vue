<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import BottomSheet from './BottomSheet.vue'

type Action = { label: string; onSelect: () => void | Promise<void>; danger?: boolean; disabled?: boolean }
const props = defineProps<{ label: string; items: Action[] }>()
const open = ref(false)
const phone = ref(false)
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const menu = ref<HTMLElement | null>(null)
const menuId = useId()
let media: MediaQueryList | undefined

function enabledItems() {
  return Array.from(menu.value?.querySelectorAll<HTMLButtonElement>('button[role="menuitem"]:not(:disabled)') ?? [])
}

async function show(last = false) {
  open.value = true
  await nextTick()
  const items = enabledItems()
  const target = last ? items.at(-1) : items[0]
  ;(target ?? menu.value)?.focus()
}

function close(returnFocus = true) {
  if (!open.value) return
  open.value = false
  if (returnFocus) void nextTick(() => trigger.value?.focus())
}

function toggle() {
  if (open.value) close()
  else void show()
}

function triggerKey(event: KeyboardEvent) {
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    void show(event.key === 'ArrowUp')
  }
  if (event.key === 'Escape') close()
}

function menuKey(event: KeyboardEvent) {
  const items = enabledItems()
  const index = items.findIndex(item => item === document.activeElement)
  let target: HTMLButtonElement | undefined
  switch (event.key) {
    case 'ArrowDown': target = items[(index + 1) % items.length]; break
    case 'ArrowUp': target = items[index <= 0 ? items.length - 1 : index - 1]; break
    case 'Home': target = items[0]; break
    case 'End': target = items.at(-1); break
    case 'Escape': event.stopPropagation(); event.preventDefault(); close(); return
    default: return
  }
  event.preventDefault()
  target?.focus()
}

async function select(item: Action) {
  if (item.disabled) return
  close()
  // Restore the trigger before a selected action opens its own dialog.
  await nextTick()
  await item.onSelect()
}

function outside(event: PointerEvent) {
  if (!phone.value && open.value && event.target instanceof Node && !root.value?.contains(event.target)) close(false)
}

function focusOut(event: FocusEvent) {
  if (!phone.value && open.value && event.relatedTarget instanceof Node && !root.value?.contains(event.relatedTarget)) close(false)
}

function resize() {
  const next = media?.matches ?? false
  if (phone.value !== next) close()
  phone.value = next
}

onMounted(() => {
  if (typeof window.matchMedia === 'function') {
    media = window.matchMedia('(max-width: 700px)')
    resize()
    media.addEventListener('change', resize)
  }
  document.addEventListener('pointerdown', outside)
})
onBeforeUnmount(() => {
  media?.removeEventListener('change', resize)
  document.removeEventListener('pointerdown', outside)
})
</script>

<template>
  <div ref="root" class="comb-action-menu" @focusout="focusOut">
    <button ref="trigger" type="button" class="comb-menu-trigger" :aria-label="label"
      aria-haspopup="menu" :aria-expanded="open" :aria-controls="open ? menuId : undefined"
      @click="toggle" @keydown="triggerKey">⋯</button>
    <BottomSheet v-if="phone && open" :open="open" :title="label" @close="close()">
      <div :id="menuId" ref="menu" class="comb-menu-items" role="menu" :aria-label="label"
        tabindex="-1" @keydown="menuKey">
        <button v-for="(item, index) in props.items" :key="index" type="button" role="menuitem"
          tabindex="-1" :disabled="item.disabled" :class="{ 'comb-menu-danger': item.danger }"
          @click="select(item)">{{ item.label }}</button>
      </div>
    </BottomSheet>
    <div v-else-if="open" :id="menuId" ref="menu" class="comb-menu-items comb-menu-popover"
      role="menu" :aria-label="label" tabindex="-1" @keydown="menuKey">
      <button v-for="(item, index) in props.items" :key="index" type="button" role="menuitem"
        tabindex="-1" :disabled="item.disabled" :class="{ 'comb-menu-danger': item.danger }"
        @click="select(item)">{{ item.label }}</button>
    </div>
  </div>
</template>

<style scoped>
.comb-action-menu { position: relative; display: inline-flex; }
.comb-menu-trigger { min-width: 44px; min-height: 44px; border: 1px solid var(--color-border); border-radius: var(--radius-sm); background: var(--color-card); color: var(--color-ink); font-size: 1.5rem; }
.comb-menu-items { display: flex; flex-direction: column; gap: 2px; }
.comb-menu-popover { position: absolute; top: 100%; right: 0; z-index: 20; min-width: 180px; max-width: calc(100vw - 32px); padding: 4px; border: 1px solid var(--color-border); border-radius: var(--radius-sm); background: var(--color-card); box-shadow: var(--shadow-card); }
.comb-menu-items button { min-height: 44px; min-width: 44px; padding: 8px 12px; text-align: left; border: 0; border-radius: var(--radius-sm); background: var(--color-card); color: var(--color-ink); }
.comb-menu-items button:hover:not(:disabled) { background: var(--color-surface-muted); }
.comb-menu-items button.comb-menu-danger { color: var(--color-danger); }
.comb-menu-items button:disabled { opacity: .6; }
.comb-menu-trigger:focus-visible, .comb-menu-items:focus-visible, .comb-menu-items button:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 2px; }
</style>
