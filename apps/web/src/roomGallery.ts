import type { LocalInventory } from './localApi'
type ImageId = LocalInventory['RoomGalleryImageId']
const entries: [ImageId, string][] = [
  ['living-room', 'Living room'], ['primary-bedroom', 'Primary bedroom'],
  ['bathroom', 'Bathroom'], ['kitchen', 'Kitchen'],
  ['storage-room', 'Storage room'], ['basement', 'Basement'],
  ['kids-room-1', 'Kids’ room 1'], ['kids-room-2', 'Kids’ room 2'],
  ['kids-room-3', 'Kids’ room 3'], ['bedroom-1', 'Bedroom 1'],
  ['bedroom-2', 'Bedroom 2'], ['bedroom-3', 'Bedroom 3'],
  ['ensuite', 'Ensuite'], ['garage', 'Garage'],
  ['office', 'Office'], ['laundry-room', 'Laundry room'],
]
const assets = import.meta.glob<string>('./assets/rooms/*.webp', { eager: true, query: '?url', import: 'default' })
export const roomGallery = entries.map(([id, name]) => ({
  id, name, url: assets['./assets/rooms/' + id + '.webp'] ?? null,
}))


function words(value: string) {
  return value.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()
}

function score(name: string, title: string) {
  const query = words(name)
  const label = words(title)
  if (!query) return 0
  if (query === label) return 100
  if ((' ' + query + ' ').includes(' ' + label + ' ')) return 80
  if ((' ' + label + ' ').includes(' ' + query + ' ')) return 70
  const aliases: Record<string, string[]> = {
    bedroom: ['bedroom', 'kids room', 'child room', 'guest room', 'master bedroom'],
    bathroom: ['bathroom', 'ensuite', 'washroom', 'restroom'],
    garage: ['garage', 'carport'],
    kitchen: ['kitchen', 'pantry'],
    storage: ['storage', 'closet', 'utility'],
    office: ['office', 'study'],
    laundry: ['laundry', 'utility'],
    living: ['living room', 'family room', 'lounge'],
  }
  for (const [key, terms] of Object.entries(aliases)) {
    if (terms.some(term => (' ' + query + ' ').includes(' ' + term + ' ')) &&
        ((' ' + label + ' ').includes(' ' + key + ' ') || terms.some(term => (' ' + label + ' ').includes(' ' + term + ' ')))) return 50
  }
  return 0
}

// Relevance changes order only. Every image remains available and no
// choice is automatically persisted from a location's name.
export function rankedRoomGallery(name: string) {
  return [...roomGallery].sort((left, right) => score(name, right.name) - score(name, left.name))
}
