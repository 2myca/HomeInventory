import { roomGallery } from './roomGallery'
import type { LocalInventory } from './localApi'

export function mediaPreview(entry: LocalInventory['MediaEntry'], full?: string | null) {
  if (entry.systemKey) return roomGallery.find(row => row.id === entry.systemKey)?.url ?? undefined
  const bytes = full ?? entry.thumbnail
  return bytes ? 'data:image/jpeg;base64,' + bytes : undefined
}
