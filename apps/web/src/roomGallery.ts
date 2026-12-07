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
