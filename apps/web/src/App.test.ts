import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.vue'
import * as api from './api'
import type { Container, Location, CatalogueItem, Placement, SearchMatch } from './api'

// Fixtures conform to the generated OpenAPI response types; no duplicate API models.
const box: Container = {
  id: '15f6b063-888e-4d04-b137-45f5d5163f37',
  householdId: 'test-household',
  number: 42,
  label: 'Camping gear',
  description: 'Tent and lantern',
  locationId: 'e2ea7ce1-171a-4f8d-9260-017b76c4692d',
  moveStatus: 'packing',
}
const room: Location = {
  id: box.locationId!,
  householdId: 'test-household',
  name: 'Garage',
  parentId: null,
}
const item: CatalogueItem = {
  id: '16e0ba31-d254-43db-9aa3-a2f89e40700f',
  householdId: 'test-household',
  name: 'Lantern',
  upc: '12345',
  category: 'Camping',
}
const placement: Placement = {
  id: '7ddc927f-88f7-4b21-bab3-1b52f20ea216',
  householdId: 'test-household',
  itemId: item.id,
  containerId: box.id,
  locationId: null,
  locationNote: null,
  quantity: 2,
  notes: 'Batteries included',
}
const searchMatch: SearchMatch = { item, placement, container: box }

vi.mock('./api', () => ({
  listContainers: vi.fn(),
  listLocations: vi.fn(),
  listCatalogue: vi.fn(),
  getContainer: vi.fn(),
  listPlacements: vi.fn(),
  searchInventory: vi.fn(),
}))

beforeEach(() => {
  vi.mocked(api.listContainers).mockReset().mockResolvedValue([box])
  vi.mocked(api.listLocations).mockReset().mockResolvedValue([room])
  vi.mocked(api.listCatalogue).mockReset().mockResolvedValue([item])
  vi.mocked(api.getContainer).mockReset().mockResolvedValue(box)
  vi.mocked(api.listPlacements).mockReset().mockResolvedValue([placement])
  vi.mocked(api.searchInventory).mockReset().mockResolvedValue([searchMatch])
})

describe('BoxTrack first Vue slice', () => {
  it('shows box numbers and physical locations on initial load', async () => {
    const wrapper = mount(App)
    await flushPromises()
    expect(wrapper.text()).toContain('Find what you own.')
    expect(wrapper.text()).toContain('BOX 042')
    expect(wrapper.text()).toContain('Camping gear')
    expect(wrapper.text()).toContain('Garage')
  })

  it('opens a selected box and reads item quantities from the API', async () => {
    const wrapper = mount(App)
    await flushPromises()
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    expect(api.getContainer).toHaveBeenCalledWith(box.id)
    expect(api.listPlacements).toHaveBeenCalledWith(box.id)
    expect(wrapper.text()).toContain('What’s inside')
    expect(wrapper.text()).toContain('Lantern')
    expect(wrapper.text()).toContain('× 2')
    await wrapper.get('.back').trigger('click')
    expect(wrapper.find('.detail').exists()).toBe(false)
    expect(wrapper.find('.box-card').exists()).toBe(true)
  })

  it('searches typed inventory and opens a containing box', async () => {
    const wrapper = mount(App)
    await flushPromises()
    await wrapper.get('#inventory-search').setValue('Lantern')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(api.searchInventory).toHaveBeenCalledWith('Lantern')
    expect(wrapper.text()).toContain('Found for “Lantern”')
    await wrapper.get('.small-action').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('What’s inside')
  })

  it('shows a useful unavailable-API message rather than a blank page', async () => {
    vi.mocked(api.listContainers).mockRejectedValue(new Error('Local API unavailable'))
    const wrapper = mount(App)
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('Local API unavailable')
  })

  it('does not send empty searches or permit long queries', async () => {
    const wrapper = mount(App)
    await flushPromises()
    await wrapper.get('form').trigger('submit')
    expect(api.searchInventory).not.toHaveBeenCalled()
    await wrapper.get('#inventory-search').setValue('x'.repeat(200))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(api.searchInventory).toHaveBeenCalledWith('x'.repeat(200))
  })

  it('separates boxes navigation from search results', async () => {
    const wrapper = mount(App)
    await flushPromises()
    await wrapper.get('#inventory-search').setValue('Lantern')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('.results-list').exists()).toBe(true)
    await wrapper.findAll('.nav-link')[1].trigger('click')
    expect(wrapper.find('.results-list').exists()).toBe(false)
    expect(wrapper.text()).toContain('All boxes')
  })
})
