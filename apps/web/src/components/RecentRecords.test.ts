import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import RecentRecords from './RecentRecords.vue'
import { createFindArtwork, findArtworkKey } from '../findArtwork'
import { roomGallery } from '../roomGallery'
import { LocalApiError, type LocalInventory, type LocalSession } from '../localApi'
import type { InventoryClient } from '../packingQuantity'

const session: LocalSession = {
  accountId: '018f0000-0000-7000-8000-000000000001',
  groupId: '018f0000-0000-7000-8000-000000000002',
  username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200,
}
const room: LocalInventory['Location'] = {
  id: '018f0000-0000-7000-8000-000000000003', groupId: session.groupId,
  version: 1, name: 'Garage shelf', parentId: null,
}
const box: LocalInventory['Container'] = {
  id: '018f0000-0000-7000-8000-000000000004', groupId: session.groupId,
  number: 42, version: 1, label: 'Camping tote', description: 'Unsorted supplies',
  locationId: room.id, moveStatus: null, containerType: 'Plastic tote', size: 'large',
  bodyColor: 'black', lidColor: 'yellow', storedFor: 'Family', qrStatus: 'unlabelled', contentsStatus: 'unknown',
}
const item: LocalInventory['CatalogueItem'] = {
  id: '018f0000-0000-7000-8000-000000000005', groupId: session.groupId,
  version: 1, name: 'Lantern', upc: null, category: null,
}
const placement: LocalInventory['Placement'] = {
  id: '018f0000-0000-7000-8000-000000000006', groupId: session.groupId,
  version: 1, itemId: item.id, containerId: box.id, locationId: null,
  locationNote: null, quantity: 2, notes: null,
}
const defaults = { heading: 'Recently viewed', boxes: [], locations: [], allLocations: [], items: [], loading: false, unavailable: false }

describe('RecentRecords', () => {
  it('shows a single mixed recent list in confirmed visit order, limited to five on either viewport', async () => {
    const width = Object.getOwnPropertyDescriptor(window, 'innerWidth')!
    try {
      for (const size of [390, 1440]) {
        Object.defineProperty(window, 'innerWidth', { configurable: true, value: size })
        const wrapper = mount(RecentRecords, { props: {
          heading: 'Pick up where you left off', limit: 5,
          boxes: [box, { ...box, id: 'other-box' }], locations: [room, { ...room, id: 'other-room' }],
          allLocations: [room], items: [item, { ...item, id: 'other-item' }], loading: false, unavailable: false,
          observedOrder: ['catalogue:' + item.id, 'location:' + room.id, 'container:' + box.id],
        } })
        try {
          const rows = () => wrapper.findAll('.comb-home-recents li button')
          expect(wrapper.findAll('ul[aria-label="Recent records"]')).toHaveLength(1)
          expect(wrapper.findAll('.comb-home-recents h3')).toHaveLength(0)
          expect(rows()).toHaveLength(5)
          expect(rows().slice(0, 3).map(row => row.attributes('data-recent-kind'))).toEqual(['catalogue', 'location', 'container'])
          expect(rows().every(row => row.find('.comb-recent-type').exists() && row.find('.comb-recent-chevron').exists())).toBe(true)
          await wrapper.get('.find-view-all').trigger('click')
          expect(rows()).toHaveLength(6)
          await rows()[0]!.trigger('click')
          expect(wrapper.emitted('item')).toEqual([[item]])
          await rows()[1]!.trigger('click')
          expect(wrapper.emitted('location')).toEqual([[room]])
          await rows()[2]!.trigger('click')
          expect(wrapper.emitted('box')).toEqual([[box.id]])
          await wrapper.get('.find-view-all').trigger('click')
          expect(rows()).toHaveLength(5)
          // On cold reload no global historical order is supplied; preserve
          // each server-ranked queue rather than fabricating timestamps.
          await wrapper.setProps({ observedOrder: [] })
          expect(rows().slice(0, 3).map(row => row.attributes('data-recent-kind'))).toEqual(['container', 'location', 'catalogue'])
        } finally { wrapper.unmount() }
      }
    } finally { Object.defineProperty(window, 'innerWidth', width) }
  })

  it('renders authorized custom photos before selected room art and decorative fallback', async () => {
    const artwork = createFindArtwork()
    const custom = 'data:image/jpeg;base64,YWJj'
    const gallery = roomGallery.find(entry => entry.id === 'garage')!.url!
    const meta = { requestId: 'fixture', page: 1, pageSize: 12, totalCount: 1 }
    const photo: LocalInventory['MediaEntry'] = {
      id: 'media-1', title: 'Photo', category: 'item', thumbnail: 'YWJj', visibility: 'household', systemKey: null,
    }
    artwork.rememberRoom(room.id, room.version, null, gallery)
    artwork.rememberItemPlace(item, {
      data: [{ item, placement, container: box, effectiveLocationId: room.id }], meta,
    })
    const wrapper = mount(RecentRecords, {
      props: {
        heading: 'Pick up where you left off', boxes: [box], locations: [room], allLocations: [room], items: [item],
        loading: false, unavailable: false,
      },
      global: { provide: { [findArtworkKey as symbol]: artwork } },
    })
    const image = (kind: string) => wrapper.get('.' + kind + '-art img').attributes('src')
    try {
      expect(wrapper.get('.box-art .comb-recent-number').text()).toBe('42')
      expect(wrapper.find('.box-art img').exists()).toBe(false)
      expect(image('item')).toBe(gallery)
      expect(image('location')).toBe(gallery)
      expect(wrapper.find('.find-recent-thumbnail').exists()).toBe(false)
      artwork.rememberMedia('item', item.id, { data: { version: item.version, photos: [photo] }, meta })
      artwork.rememberMedia('box', box.id, { data: { version: box.version, photos: [photo] }, meta })
      artwork.rememberRoom(room.id, room.version, custom, gallery)
      await flushPromises()
      expect(wrapper.find('.box-art img').exists()).toBe(false)
      expect(image('item')).toBe(custom)
      expect(image('location')).toBe(custom)
      expect(wrapper.get('.find-recent-thumbnail').attributes('src')).toBe(custom)
      // Stale data and revoked links must not masquerade as current photos.
      artwork.forgetMedia('item', item.id)
      artwork.forgetMedia('box', box.id)
      artwork.forgetRoom(room.id)
      artwork.clearItemPlaces()
      await flushPromises()
      expect(wrapper.find('.box-art img').exists()).toBe(false)
      expect(wrapper.find('.item-art img').exists()).toBe(false)
      expect(wrapper.find('.location-art img').exists()).toBe(false)
      expect(wrapper.find('.find-recent-thumbnail').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('honors a custom limit, shows separate packing/presence badges, and does not navigate when disabled', async () => {
    const state: LocalInventory['PackingState'] = {
      containerId: box.id, state: 'packing', packingBy: [{ accountId: session.accountId, displayName: 'Synthetic owner' }],
      closed: null, itemKinds: 0, countedUnits: 0,
    }
    const client = {
      findArtwork: vi.fn().mockResolvedValue({ data: [] }),
      containerPackingStates: vi.fn().mockResolvedValue({ data: [state] }),
    }
    const wrapper = mount(RecentRecords, { props: {
      ...defaults, boxes: [box], locations: [room], items: [item], limit: 1, inventory: client as unknown as InventoryClient,
    } })
    try {
      await flushPromises()
      expect(wrapper.get('h2').text()).toBe('Recently viewed')
      expect(wrapper.findAll('.comb-home-recents li')).toHaveLength(1)
      expect(wrapper.get('.comb-box-state').text()).toBe('Packing')
      expect(wrapper.get('.comb-box-person').text()).toBe('Synthetic owner')
      expect(client.containerPackingStates).toHaveBeenCalledWith([box.id])
      await wrapper.setProps({ disabled: true })
      const row = wrapper.get('.comb-home-recents button')
      expect(row.attributes('disabled')).toBeDefined()
      await row.trigger('click')
      expect(wrapper.emitted('box')).toBeUndefined()
      await wrapper.get('.find-view-all').trigger('click')
      expect(wrapper.findAll('.comb-home-recents li')).toHaveLength(3)
    } finally { wrapper.unmount() }
  })

  it('reports unavailable activity and forwards retries and expired artwork reads', async () => {
    const client = { findArtwork: vi.fn().mockRejectedValue(new LocalApiError(401, undefined, null)) }
    const wrapper = mount(RecentRecords, { props: { ...defaults, locations: [room], unavailable: true, inventory: client as unknown as InventoryClient } })
    try {
      await flushPromises()
      expect(wrapper.find('.comb-home-recents').exists()).toBe(false)
      expect(wrapper.emitted('expired')).toEqual([[]])
      await wrapper.get('[role="alert"] button').trigger('click')
      expect(wrapper.emitted('retry')).toEqual([[]])
    } finally { wrapper.unmount() }
  })
})
