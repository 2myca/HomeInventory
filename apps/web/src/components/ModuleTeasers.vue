<script setup lang="ts">
import { computed, inject, ref } from 'vue'
import { moduleRoleKey, moduleTeasers, useModuleStates, type TeaserPlace } from '../workspaces'
import ModuleUpsell from './ModuleUpsell.vue'

const props = defineProps<{ place: TeaserPlace; disabled?: boolean; buttonClass?: string }>()
const modules = useModuleStates()
// M2 will supply the verified household role. The M1 session contains no
// role/permissions; never assume ownership from the account or preferences.
const role = inject(moduleRoleKey, computed(() => 'member' as const))
const teasers = computed(() => moduleTeasers(modules.value, props.place))
const selectedId = ref('')
const selected = computed(() => teasers.value.find(state => state.module.id === selectedId.value))
function open(id: string, event: MouseEvent) {
  if (props.disabled) return
  if (event.currentTarget instanceof HTMLButtonElement) event.currentTarget.focus()
  selectedId.value = id
}
</script>
<template>
  <button v-for="state in teasers" :key="state.module.id" type="button"
    class="module-teaser" :class="buttonClass" :disabled="disabled" aria-haspopup="dialog"
    :aria-label="state.module.name + ' is off. Learn how to enable it'" @click="open(state.module.id, $event)">
    {{ state.module.name }} <small>Off</small>
  </button>
  <ModuleUpsell v-if="selected" :state="selected" :role="role" @close="selectedId = ''" />
</template>
<style scoped>
.module-teaser { display: flex; align-items: center; gap: 8px; min-height: 44px; padding: 8px 12px; border: 1px solid var(--color-border); border-radius: var(--radius-md); background: var(--color-card); color: var(--color-ink); font: inherit; text-align: left; }
.module-teaser small { margin-left: auto; color: var(--color-ink); }
.module-teaser:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 2px; }
.module-teaser:disabled { opacity: .55; }
</style>
