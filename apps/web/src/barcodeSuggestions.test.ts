import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { lookupMatches, suggestions, suggestionName, useBarcodeSuggestions, type LookupAnswer } from './barcodeSuggestions'
import type { LocalInventory } from './localApi'
import BarcodeSuggestionCard from './components/BarcodeSuggestionCard.vue'

const answer: LocalInventory['BarcodeLookup'] = {
  code: '0036000291452', source: 'openfoodfacts', cached: false,
  household: { types: [], typeCount: 0, stock: [], stockCount: 0 }, global: [],
  suggestion: { name: ' <img src=x onerror=alert(1)> ', brand: ' Sample ', quantity: '400 g ' },
  attribution: { text: 'Open Food Facts', url: 'https://world.openfoodfacts.org/product/0036000291452', licenseUrl: 'https://opendatacommons.org/licenses/odbl/' },
  attempts: [{ provider: 'openfoodfacts', outcome: 'hit' }],
}
describe('barcode suggestions', () => {
  it('renders untrusted text literally, offers a safe attribution link and a real button', async () => {
    const card = suggestions(answer)[0]!
    const wrapper = mount(BarcodeSuggestionCard, { props: { suggestion: card } })
    expect(wrapper.text()).toContain('<img src=x onerror=alert(1)> · Sample · 400 g')
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.get('a').attributes('href')).toBe(answer.attribution?.url)
    expect(wrapper.get('a').attributes('rel')).toContain('noopener')
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('create')).toHaveLength(1)
    expect(suggestionName(card)).toContain('400 g')
    expect(suggestions({ ...answer, attribution: { ...answer.attribution!, url: 'javascript:alert(1)' } })[0]?.attribution?.url).toBeNull()
    wrapper.unmount()
  })
  it('prefers household matches, including equivalent UPC-A/EAN-13, and treats global matches as suggestions', () => {
    expect(lookupMatches({ barcodes: ['0036000291452'] }, '036000291452')).toBe(true)
    expect(lookupMatches({ barcodes: ['036000291452'] }, '0036000291452')).toBe(true)
    expect(suggestions({ ...answer, household: { ...answer.household, typeCount: 2 } })).toEqual([])
    expect(suggestions({ ...answer, source: 'global', suggestion: null, global: [{ globalTypeId: 'test', name: 'Global', brand: null, quantity: null }] })[0]?.name).toBe('Global')
    expect(suggestions({ ...answer, source: 'none' })).toEqual([])
  })
  it('cancels a pending lookup on typing, ignores late results, and never looks up labels', async () => {
    let state!: ReturnType<typeof useBarcodeSuggestions>
    const wrapper = mount(defineComponent({ setup() { state = useBarcodeSuggestions(); return () => h('div') } }))
    let resolve!: (value: { data: LookupAnswer }) => void
    const lookUpBarcode = vi.fn((_code: string, _signal?: AbortSignal) => new Promise<{ data: LookupAnswer }>(r => { resolve = r }))
    const pending = state.lookup({ lookUpBarcode }, '036000291452')
    expect(state.loading.value).toBe(true)
    state.cancel()
    expect(lookUpBarcode.mock.calls[0]?.[1]?.aborted).toBe(true)
    resolve({ data: answer })
    expect(await pending).toBeNull()
    expect(state.cards.value).toEqual([])
    expect(state.loading.value).toBe(false)
    expect(await state.lookup({ lookUpBarcode }, 'boxtrack:v1:label')).toBeNull()
    expect(lookUpBarcode).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
  it('falls back on error, disabled and timeout', async () => {
    let state!: ReturnType<typeof useBarcodeSuggestions>
    const wrapper = mount(defineComponent({ setup() { state = useBarcodeSuggestions(); return () => h('div') } }))
    const code = '036000291452'
    expect(await state.lookup({ lookUpBarcode: async () => { throw new Error('offline') } }, code)).toBeNull()
    expect(state.cards.value).toEqual([])
    await state.lookup({ lookUpBarcode: async () => ({ data: { ...answer, source: 'none', suggestion: null } }) }, code)
    expect(state.cards.value).toEqual([])
    vi.useFakeTimers()
    try {
      const pending = state.lookup({ lookUpBarcode: () => new Promise(() => {}) }, code)
      await vi.advanceTimersByTimeAsync(4200)
      expect(await pending).toBeNull()
      expect(state.loading.value).toBe(false)
      await flushPromises()
    } finally { vi.useRealTimers(); wrapper.unmount() }
  })
})
