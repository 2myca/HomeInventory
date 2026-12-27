<script setup lang="ts">
import { computed } from 'vue'
import type { LocalInventory } from '../../localApi'
import { roomGallery } from '../../roomGallery'
import LocalIcon from '../LocalIcon.vue'

type Location = LocalInventory['Location']
const props = withDefaults(defineProps<{ places: Location[]; allLocations: Location[]; imageFor: (record: Location) => string | null | undefined; disabled?: boolean; heading?: string }>(), { heading: 'Your places' })
const emit = defineEmits<{ location: [Location]; locations: [] }>()

const cards = computed(() => {
  const children = new Map<string, string[]>()
  for (const location of props.allLocations) {
    if (location.parentId == null) continue
    const ids = children.get(location.parentId) ?? []
    ids.push(location.id)
    children.set(location.parentId, ids)
  }
  return props.places.slice(0, 5).map(place => {
    const seen = new Set([place.id])
    const pending = [...(children.get(place.id) ?? [])]
    while (pending.length) {
      const id = pending.pop()!
      if (seen.has(id)) continue
      seen.add(id)
      for (const child of children.get(id) ?? []) pending.push(child)
    }
    return { place, spots: seen.size - 1 }
  })
})
function cardImage(place: Location) {
  // An exact name match is decorative system art, not a record photograph
  // or a persisted room-gallery selection. Never reuse stale custom photos.
  return props.imageFor(place) ?? roomGallery.find(row => row.name.toLowerCase() === place.name.trim().toLowerCase())?.url
}
</script>

<template>
  <section :aria-label="heading" class="comb-home-places">
    <div class="comb-places-heading">
      <h2>{{ heading }}</h2>
      <button type="button" :disabled="disabled" class="comb-places-all" @click="emit('locations')">All {{ places.length }} {{ places.length === 1 ? 'place' : 'places' }} →</button>
    </div>
    <ul class="comb-places-row">
      <li v-for="{ place, spots } in cards" :key="place.id">
        <button type="button" class="comb-place-card" :disabled="disabled" @click="emit('location', place)">
          <span class="comb-place-art">
            <img v-if="cardImage(place)" :src="cardImage(place) || undefined" alt="" />
            <LocalIcon v-else name="location" />
          </span>
          <span class="comb-place-copy"><strong>{{ place.name }}</strong><span v-if="spots">{{ spots }} {{ spots === 1 ? 'spot' : 'spots' }}</span></span>
        </button>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.comb-home-places { min-width: 0; }
.comb-places-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.comb-places-heading h2 { font: 600 1.25rem/1.2 var(--font-display); margin: 0; color: var(--color-ink); }
.comb-places-all { min-height: 44px; border: 0; background: transparent; color: var(--color-primary); font: inherit; font-weight: 600; font-size: .85rem; }
.comb-places-row { list-style: none; display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; padding: 4px; margin: 0 -4px; }
.comb-place-card { display: flex; flex-direction: column; width: 100%; height: 100%; border: 0; border-radius: var(--radius-md); padding: 0; overflow: hidden; background: var(--color-card); color: var(--color-ink); box-shadow: var(--shadow-card); text-align: left; font: inherit; }
.comb-place-art { height: 120px; width: 100%; display: grid; place-items: center; overflow: hidden; background: var(--color-nav-active); color: var(--color-primary); }
.comb-place-art img { width: 100%; height: 100%; object-fit: cover; }
.comb-place-art svg { width: 36px; height: 36px; }
.comb-place-copy { display: grid; gap: 4px; padding: 10px; overflow-wrap: anywhere; }
.comb-place-copy > span { color: var(--color-secondary); font-size: .85rem; }
.comb-home-places button:focus-visible { outline: 3px solid var(--color-primary); outline-offset: 1px; }
.comb-home-places button:disabled { opacity: .55; cursor: default; }
@media (max-width: 700px) {
  .comb-places-row { grid-template-columns: none; grid-auto-flow: column; grid-auto-columns: min(156px, 72%); overflow-x: auto; scroll-snap-type: x mandatory; scrollbar-width: none; }
  .comb-places-row::-webkit-scrollbar { display: none; }
  .comb-places-row li { scroll-snap-align: start; scroll-margin-inline: 4px; }
}
</style>
