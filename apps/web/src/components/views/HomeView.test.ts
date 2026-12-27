import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import HomeView from './HomeView.vue'
import helloBee from '../../assets/brand/characters/comb-bee-hello.webp'
import { createFindArtwork, findArtworkKey } from '../../findArtwork'
import { roomGallery } from '../../roomGallery'
import type { LocalInventory } from '../../localApi'
import { usePackingStore } from '../../stores/packing'

const groupId = 'synthetic-household'
const location = (id: string, name: string, parentId: string | null = null): LocalInventory['Location'] =>
  ({ id, name, groupId, parentId, version: 1 })
const garage = location('garage', 'Garage')
const shelf = location('shelf', 'Shelf', garage.id)
const bin = location('bin', 'Bin', shelf.id)
const kitchen = location('kitchen', 'Kitchen')
const box: LocalInventory['Container'] = {
  id: 'box', groupId, number: 43, version: 1, label: 'Tools', description: null, locationId: garage.id,
  moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null, storedFor: null, qrStatus: null, contentsStatus: null,
}
const item: LocalInventory['CatalogueItem'] = { id: 'item', groupId, version: 1, name: 'Lantern', upc: null, category: null }
const defaults = { packingBusy: false, packingError: '', preferences: null, boxes: [], locations: [], allLocations: [], items: [], loading: false, unavailable: false }
const sessionBox = { box, openedAt: null, state: 'packing' as const, packingBy: [], closed: null, itemKinds: 0, countedUnits: 0 }

afterEach(() => vi.useRealTimers())

describe('Home visual uplift', () => {
  it.each([[0, 'Good morning'], [11, 'Good morning'], [12, 'Good afternoon'], [17, 'Good afternoon'], [18, 'Good evening'], [23, 'Good evening']] as const)('greets the local hour %i', (hour, expected) => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date(2026, 11, 26, hour))
    const wrapper = mount(HomeView, { props: { ...defaults, allLocations: [garage] } })
    try {
      expect(wrapper.get('.comb-greeting-time').text()).toBe(expected)
      expect(wrapper.get('.comb-home-greeting h2').text()).toBe("Let's find a home for everything.")
      expect(wrapper.get('.comb-home-bee').attributes()).toMatchObject({ src: helloBee, alt: '' })
    } finally { wrapper.unmount() }
  })

  it('shows only available chips and emits the existing navigation actions', async () => {
    const wrapper = mount(HomeView, { props: defaults })
    try {
      const store = usePackingStore()
      expect(wrapper.find('.comb-greeting-chips').exists()).toBe(false)
      await wrapper.setProps({ allLocations: [garage, shelf, kitchen] })
      const buttons = () => wrapper.get('.comb-greeting-chips').findAll('button')
      expect(buttons().map(button => button.text())).toEqual(['2 places'])
      await buttons()[0]!.trigger('click')
      expect(wrapper.emitted('locations')).toEqual([[]])
      store.session = { sessionId: 'session', area: null, activeBoxId: box.id, boxes: [sessionBox] }
      await wrapper.vm.$nextTick()
      expect(buttons().map(button => button.text())).toEqual(['1 box packing', '2 places'])
      await buttons()[0]!.trigger('click')
      expect(wrapper.emitted('resumePacking')).toEqual([[]])
      await wrapper.setProps({ disabled: true })
      expect(buttons().every(button => button.attributes('disabled') !== undefined)).toBe(true)
      await wrapper.setProps({ disabled: false, allLocations: [] })
      expect(buttons().map(button => button.text())).toEqual(['1 box packing'])
      store.session = null
      await wrapper.vm.$nextTick()
      expect(wrapper.find('.comb-greeting-chips').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('shows at most five top-level places, counts nested spots, uses authorized artwork and emits navigation', async () => {
    const artwork = createFindArtwork()
    const custom = 'data:image/jpeg;base64,YWJj'
    const gallery = roomGallery.find(row => row.id === 'garage')!.url!
    artwork.rememberRoom(garage.id, garage.version, custom, gallery)
    const allLocations = [garage, shelf, bin, kitchen, ...['Storage room', 'Office', 'Living room', 'Bathroom'].map(name => location(name, name))]
    const wrapper = mount(HomeView, {
      props: { ...defaults, allLocations },
      global: { provide: { [findArtworkKey as symbol]: artwork } },
    })
    try {
      const section = wrapper.get('[aria-label="Your places"]')
      const cards = section.findAll('.comb-place-card')
      expect(cards.map(card => card.get('strong').text())).toEqual(['Garage', 'Kitchen', 'Storage room', 'Office', 'Living room'])
      expect(cards[0]!.text()).toContain('2 spots')
      expect(cards[1]!.text()).not.toContain('spots')
      expect(cards[0]!.get('img').attributes()).toMatchObject({ src: custom, alt: '' })
      await cards[0]!.trigger('click')
      expect(wrapper.emitted('location')).toEqual([[garage]])
      expect(section.get('.comb-places-all').text()).toBe('All 6 places →')
      await section.get('.comb-places-all').trigger('click')
      expect(wrapper.emitted('locations')).toEqual([[]])
      await wrapper.setProps({ allLocations: [] })
      expect(wrapper.find('[aria-label="Your places"]').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('keeps confirmed recent order, puts the box number in its tile and retains workspace shortcuts', async () => {
    const wrapper = mount(HomeView, { props: {
      ...defaults, boxes: [box], locations: [garage], items: [item], allLocations: [garage],
      observedOrder: ['catalogue:' + item.id, 'container:' + box.id, 'location:' + garage.id],
      preferences: { showUpcoming: true, disabledWorkspaces: [] },
    } })
    try {
      const rows = wrapper.findAll('.comb-home-recents button')
      expect(rows.map(row => row.attributes('data-recent-kind'))).toEqual(['catalogue', 'container', 'location'])
      expect(rows[1]!.get('.comb-recent-number').text()).toBe('43')
      expect(rows[1]!.find('img').exists()).toBe(false)
      expect(wrapper.findAll('.comb-workspace-shortcut').map(button => button.attributes('aria-label'))).toEqual(['Pantry', 'Make & Sell'])
      await wrapper.get('.comb-workspace-shortcut.pantry').trigger('click')
      await wrapper.get('.comb-workspace-shortcut.make-sell').trigger('click')
      expect(wrapper.emitted('workspace')).toEqual([['pantry'], ['make-sell']])
      await wrapper.setProps({ preferences: { showUpcoming: true, disabledWorkspaces: ['pantry', 'make-sell'] } })
      expect(wrapper.find('[aria-label="Workspaces"]').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('shows the welcome state and both actions only when confirmed empty', async () => {
    const wrapper = mount(HomeView, { props: { ...defaults, loading: true } })
    try {
      expect(wrapper.find('.comb-welcome-actions').exists()).toBe(false)
      await wrapper.setProps({ loading: false, lookupLoading: true })
      expect(wrapper.find('.comb-welcome-actions').exists()).toBe(false)
      expect(wrapper.get('h2').text()).not.toBe('Welcome to Comb')
      await wrapper.setProps({ lookupLoading: false, lookupError: 'Some names could not be loaded.' })
      expect(wrapper.find('.comb-welcome-actions').exists()).toBe(false)
      expect(wrapper.get('h2').text()).not.toBe('Welcome to Comb')
      await wrapper.setProps({ lookupError: '' })
      expect(wrapper.get('h2').text()).toBe('Welcome to Comb')
      expect(wrapper.text()).toContain('Add your rooms and shelves, then start packing.')
      expect(wrapper.get('.comb-home-bee').attributes('alt')).toBe('')
      expect(wrapper.find('.comb-home-recents').exists()).toBe(false)
      const buttons = wrapper.get('.comb-welcome-actions').findAll('button')
      expect(buttons.map(button => button.text())).toEqual(['Set up places', 'Start packing'])
      await buttons[0]!.trigger('click')
      await buttons[1]!.trigger('click')
      expect(wrapper.emitted('locations')).toEqual([[]])
      expect(wrapper.emitted('pack')).toEqual([[]])
      await wrapper.setProps({ unavailable: true })
      expect(wrapper.find('.comb-welcome-actions').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })
})
