import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import FindLanding from './FindLanding.vue'
import findBee from '../../assets/brand/characters/comb-bee-find.webp'
import type { LocalInventory } from '../../localApi'

const place: LocalInventory['Location'] = { id: 'garage', groupId: 'synthetic-household', version: 1, name: 'Garage', parentId: null }
const shelf: LocalInventory['Location'] = { ...place, id: 'shelf', name: 'Upper shelf', parentId: place.id }
const defaults = { boxes: [], locations: [], allLocations: [], items: [], loading: false, unavailable: false }

describe('FindLanding', () => {
  it('renders the decorative find bee, hint and scan action without fabricated sections', async () => {
    const wrapper = mount(FindLanding, { props: defaults })
    try {
      expect(wrapper.get('img').attributes()).toMatchObject({ src: findBee, alt: '' })
      expect(wrapper.get('h2').text()).toBe('Find anything')
      expect(wrapper.text()).toContain('Type a name, scan a label, or paste a barcode.')
      expect(wrapper.find('h1').exists()).toBe(false)
      expect(wrapper.find('[aria-label="Recent activity"]').exists()).toBe(false)
      expect(wrapper.find('[aria-label="Browse by place"]').exists()).toBe(false)
      await wrapper.get('.local-scan-action').trigger('click')
      expect(wrapper.emitted('scan')).toEqual([[]])
    } finally { wrapper.unmount() }
  })

  it('shows observed recents and root places with spot counts, and forwards place clicks', async () => {
    const wrapper = mount(FindLanding, { props: { ...defaults, locations: [shelf], allLocations: [place, shelf] } })
    try {
      expect(wrapper.get('[aria-label="Recent activity"] h2').text()).toBe('Recently viewed')
      expect(wrapper.get('.comb-home-recents button').text()).toContain(shelf.name)
      const browse = wrapper.get('[aria-label="Browse by place"]')
      expect(browse.findAll('.comb-place-card')).toHaveLength(1)
      expect(browse.get('.comb-place-card').text()).toContain('1 spot')
      await browse.get('.comb-place-card').trigger('click')
      expect(wrapper.emitted('location')).toEqual([[place]])
      await browse.get('.comb-places-all').trigger('click')
      expect(wrapper.emitted('locations')).toEqual([[]])
      await wrapper.setProps({ allLocations: [shelf], locations: [] })
      expect(wrapper.find('[aria-label="Browse by place"]').exists()).toBe(false)
      expect(wrapper.find('[aria-label="Recent activity"]').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })
})
