import { describe, expect, it } from 'vitest'
import { createFindArtwork } from './findArtwork'
import type { LocalInventory } from './localApi'

const record = { id: 'item-1', version: 3 }
const photo = { id: 'media-1', title: 'Photo', category: 'item', thumbnail: 'YWJj', visibility: 'household', systemKey: null } as const
function page(photos: LocalInventory['MediaEntry'][], version = 3) {
  return { data: { version, photos }, meta: { page: 1, pageSize: 12, totalCount: photos.length, requestId: 'test' } }
}

describe('Find artwork (presentation only)', () => {
  it('uses only already-authorized custom thumbnails at the current record revision', () => {
    const store = createFindArtwork()
    store.rememberMedia('item', record.id, page([{ ...photo, systemKey: 'garage', visibility: 'system' }, photo]))
    expect(store.photo('item', record)).toBe('data:image/jpeg;base64,YWJj')
    expect(store.photo('item', { ...record, version: 4 })).toBeNull()
    expect(store.photo('box', record)).toBeNull()
    expect(createFindArtwork().photo('item', record)).toBeNull()
    store.forgetMedia('item', record.id)
    expect(store.photo('item', record)).toBeNull()
  })
  it('removes a thumbnail when a refreshed gallery contains no custom photographs', () => {
    const store = createFindArtwork()
    store.rememberMedia('item', record.id, page([photo]))
    store.rememberMedia('item', record.id, page([]))
    expect(store.photo('item', record)).toBeNull()
  })
  it('only uses a room selection associated with the exact current location version', () => {
    const store = createFindArtwork()
    store.rememberRoom('room', 2, null, '/assets/garage.webp')
    expect(store.room({ id: 'room', version: 2 })?.gallery).toBe('/assets/garage.webp')
    expect(store.room({ id: 'room', version: 3 })).toBeNull()
    store.forgetRoom('room')
    expect(store.room({ id: 'room', version: 2 })).toBeNull()
  })
})
