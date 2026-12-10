import { shallowReactive, type InjectionKey } from 'vue'
import { mediaPreview } from './mediaPreview'
import type { LocalInventory } from './localApi'
import type { LocalInventory as CandidateInventory } from './generated/candidate-local-api'

type RecordIdentity = { id: string; version: number }
type MediaKind = LocalInventory['MediaEntry']['category']
type MediaPage = LocalInventory['MediaGalleryEnvelope']
type RoomArt = { version: number; custom: string | null; gallery: string | null }
type PhotoArt = { version: number; url: string | null }
type ItemPlace = { version: number; locationId: string }

// Display-only, bounded, in-memory state provided by the authenticated shell.
// Never fetch here; never persist data or share it across account/household
// component instances. A record revision mismatch always means fallback.
export function createFindArtwork() {
  const photos = shallowReactive(new Map<string, PhotoArt>())
  const rooms = shallowReactive(new Map<string, RoomArt>())
  const itemPlaces = shallowReactive(new Map<string, ItemPlace>())
  const key = (kind: MediaKind, id: string) => kind + ':' + id

  function remember<T>(map: Map<string, T>, id: string, value: T) {
    map.delete(id)
    map.set(id, value)
    while (map.size > 12) {
      const oldest = map.keys().next().value
      if (oldest === undefined) break
      map.delete(oldest)
    }
  }

  return {
    rememberMedia(kind: MediaKind, id: string, page: MediaPage) {
      const idKey = key(kind, id)
      const previous = photos.get(idKey)
      // Prefer the first available authorized custom thumbnail in gallery
      // order; system artwork is not an attached custom photograph.
      const entry = page.data.photos.find(row => !row.systemKey && row.visibility !== 'system' && !!row.thumbnail)
      if (page.meta.page !== 1 && previous?.version === page.data.version && previous.url) return
      remember(photos, idKey, { version: page.data.version, url: entry ? mediaPreview(entry) ?? null : null })
    },
    forgetMedia(kind: MediaKind, id: string) {
      photos.delete(key(kind, id))
    },
    photo(kind: MediaKind, record?: RecordIdentity | null) {
      const row = record ? photos.get(key(kind, record.id)) : undefined
      return row && row.version === record?.version ? row.url : null
    },
    rememberRoom(id: string, version: number, custom: string | null, gallery: string | null) {
      remember(rooms, id, { version, custom, gallery })
    },
    forgetRoom(id: string) { rooms.delete(id) },
    room(record?: RecordIdentity | null) {
      const row = record ? rooms.get(record.id) : undefined
      return row && row.version === record?.version ? row : null
    },
    rememberItemPlace(record: RecordIdentity, page: LocalInventory['SearchMatchPage'] | CandidateInventory['SearchMatchPage']) {
      itemPlaces.delete(record.id)
      // Never infer a single room from an incomplete or multi-room stock list.
      const locationId = page.data[0]?.effectiveLocationId
      if (!locationId || page.meta.totalCount !== page.data.length ||
          !page.data.every(row => row.item.id === record.id && row.item.version === record.version && row.effectiveLocationId === locationId)) return
      remember(itemPlaces, record.id, { version: record.version, locationId })
    },
    forgetItemPlace(id: string) { itemPlaces.delete(id) },
    clearItemPlaces() { itemPlaces.clear() },
    itemPlace(record?: RecordIdentity | null) {
      const row = record ? itemPlaces.get(record.id) : undefined
      return row && row.version === record?.version ? row.locationId : null
    },
  }
}
export const findArtworkKey: InjectionKey<ReturnType<typeof createFindArtwork>> = Symbol('Find artwork')
