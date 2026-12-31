import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import SearchField from './SearchField.vue'
import LocalRecordPicker from '../LocalRecordPicker.vue'

const options = [
  { id: 'one', label: 'First' },
  { id: 'two', label: 'Second', detail: 'Shelf' },
  { id: 'three', label: 'Third' },
]
const props = { id: 'test-search', label: 'Item', query: 'Test', options }

describe('SearchField', () => {
  it('keeps the compatibility export and the results out of normal flow', async () => {
    const wrapper = mount(LocalRecordPicker, {
      props: { ...props, scannable: true },
      slots: { results: '<button type="button">Load more</button>' },
    })
    try {
      const field = wrapper.get('input')
      const panel = wrapper.get('.local-record-options')
      expect(field.attributes('aria-expanded')).toBe('false')
      await field.trigger('focus')
      expect(field.attributes('aria-expanded')).toBe('true')
      expect((panel.element as HTMLElement).style.position).toBe('fixed')
      expect(panel.isVisible()).toBe(true)
      expect(panel.get('[role="listbox"]').attributes('id')).toBe(field.attributes('aria-controls'))
      expect(panel.text()).toContain('Load more')
      await wrapper.get('[aria-label="Scan barcode or box label"]').trigger('click')
      expect(wrapper.emitted('scan')).toHaveLength(1)
    } finally { wrapper.unmount() }
  })

  it('places barcode-miss actions in the normal flow and restores the overlay for ordinary search', async () => {
    const wrapper = mount(SearchField, {
      props: { ...props, query: '', options: [] },
      slots: { results: '<button type="button">Create item type</button>' },
    })
    try {
      const field = wrapper.get('input')
      const panel = wrapper.get('.local-record-options')
      await field.trigger('focus')
      expect((panel.element as HTMLElement).style.position).toBe('fixed')
      await wrapper.setProps({ inlineResults: true })
      expect(panel.classes()).toContain('comb-search-inline')
      expect((panel.element as HTMLElement).style.position).toBe('')
      expect(panel.get('button').isVisible()).toBe(true)
      expect(field.attributes('aria-expanded')).toBe('true')
      await wrapper.setProps({ inlineResults: false, options })
      expect(panel.classes()).toContain('comb-search-overlay')
      expect((panel.element as HTMLElement).style.position).toBe('fixed')
    } finally { wrapper.unmount() }
  })

  it('navigates with arrows and Home/End, announces the active option, and chooses its ID', async () => {
    const wrapper = mount(SearchField, { props })
    try {
      const field = wrapper.get('input')
      const press = (key: string) => field.trigger('keydown', { key })
      const active = () => field.attributes('aria-activedescendant')
      const rows = wrapper.findAll('[role="option"]')
      expect(field.attributes('role')).toBe('combobox')
      await press('ArrowDown')
      expect(active()).toBe(rows[0]!.attributes('id'))
      await press('ArrowDown')
      expect(active()).toBe(rows[1]!.attributes('id'))
      await press('End')
      expect(active()).toBe(rows[2]!.attributes('id'))
      await press('Home')
      expect(active()).toBe(rows[0]!.attributes('id'))
      await press('ArrowUp')
      expect(active()).toBe(rows[2]!.attributes('id'))
      await press('Enter')
      expect(wrapper.emitted('choose')).toEqual([['three']])
      expect(field.attributes('aria-expanded')).toBe('false')
      expect(active()).toBeUndefined()
    } finally { wrapper.unmount() }
  })

  it('closes on Escape without clearing, and drops stale active options', async () => {
    const wrapper = mount(SearchField, { props })
    try {
      const field = wrapper.get('input')
      await field.trigger('keydown', { key: 'ArrowDown' })
      await wrapper.setProps({ options: [...options].reverse() })
      expect(field.attributes('aria-activedescendant')).toBeUndefined()
      await field.trigger('keydown', { key: 'ArrowDown' })
      await field.trigger('keydown', { key: 'Escape' })
      expect(field.attributes('aria-expanded')).toBe('false')
      expect(field.attributes('aria-activedescendant')).toBeUndefined()
      await field.trigger('keydown', { key: 'Escape' })
      expect(wrapper.emitted('query')).toBeUndefined()
      expect((field.element as HTMLInputElement).value).toBe('Test')
      await field.trigger('keydown', { key: 'Enter' })
      expect(wrapper.emitted('search')).toHaveLength(1)
      await wrapper.setProps({ loading: true, options: [] })
      expect(wrapper.get('.local-record-options').text()).toContain('Finding matches')
      await wrapper.setProps({ loading: false })
      expect(wrapper.get('.local-record-options').text()).toContain('No matches. Try another word or scan.')
      await wrapper.setProps({ disabled: true })
      expect(field.attributes('aria-expanded')).toBe('false')
    } finally { wrapper.unmount() }
  })


  it('does not show a no-match message on initial focus with an empty query', async () => {
    const wrapper = mount(SearchField, { props: { ...props, query: '', options: [] } })
    try {
      await wrapper.get('input').trigger('focus')
      expect(wrapper.get('input').attributes('aria-expanded')).toBe('true')
      expect(wrapper.find('.comb-search-empty').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('suppresses the empty message during typing, debounce and explicit search', async () => {
    const wrapper = mount(SearchField, { props: { ...props, query: '', options: [] } })
    try {
      const field = wrapper.get('input')
      await field.setValue('missing')
      expect(wrapper.emitted('query')).toEqual([['missing']])
      await wrapper.setProps({ query: 'missing' })
      expect(wrapper.find('.comb-search-empty').exists()).toBe(false)
      await field.trigger('keydown', { key: 'Enter' })
      expect(wrapper.emitted('search')).toHaveLength(1)
      expect(wrapper.find('.comb-search-empty').exists()).toBe(false)
      await wrapper.setProps({ loading: true })
      expect(wrapper.find('.comb-search-empty').exists()).toBe(false)
      await wrapper.setProps({ loading: false })
      expect(wrapper.get('.comb-search-empty').text()).toBe('No matches. Try another word or scan.')
      await field.setValue('another')
      await wrapper.setProps({ query: 'another' })
      expect(wrapper.find('.comb-search-empty').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('shows the empty message after a non-empty search finishes with no options', async () => {
    const wrapper = mount(SearchField, { props: { ...props, query: 'missing', options: [], loading: true } })
    try {
      await wrapper.get('input').trigger('focus')
      expect(wrapper.find('.comb-search-empty').exists()).toBe(false)
      await wrapper.setProps({ loading: false })
      expect(wrapper.get('.comb-search-empty').text()).toBe('No matches. Try another word or scan.')
      await wrapper.setProps({ query: '   ' })
      expect(wrapper.find('.comb-search-empty').exists()).toBe(false)
    } finally { wrapper.unmount() }
  })

  it('clears pending when an option ID list changes without a loading transition', async () => {
    const wrapper = mount(SearchField, { props })
    try {
      await wrapper.get('input').setValue('missing')
      await wrapper.setProps({ query: 'missing' })
      await wrapper.setProps({ options: [] })
      expect(wrapper.get('.comb-search-empty').text()).toBe('No matches. Try another word or scan.')
    } finally { wrapper.unmount() }
  })

  it('flips on desktop and uses the phone visual viewport below the input', async () => {
    const width = Object.getOwnPropertyDescriptor(window, 'innerWidth')
    const viewport = Object.getOwnPropertyDescriptor(window, 'visualViewport')
    const visual = new EventTarget()
    Object.assign(visual, { offsetTop: 0, height: 600 })
    Object.defineProperty(window, 'visualViewport', { configurable: true, value: visual })
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1000 })
    const wrapper = mount(SearchField, { props })
    const bounds = vi.spyOn(wrapper.get('.local-record-input').element, 'getBoundingClientRect')
    try {
      bounds.mockReturnValue({ x: 20, y: 500, left: 20, right: 320, top: 500, bottom: 544, width: 300, height: 44, toJSON: () => ({}) })
      await wrapper.get('input').trigger('focus')
      const style = wrapper.get<HTMLElement>('.local-record-options').element.style
      expect(style.transform).toBe('translateY(-100%)')
      expect(style.width).toBe('300px')
      Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 })
      Object.assign(visual, { height: 580 })
      visual.dispatchEvent(new Event('resize'))
      await nextTick()
      expect(style.transform).toBe('none')
      expect(style.top).toBe('548px')
      expect(style.maxHeight).toBe('28px')
    } finally {
      wrapper.unmount()
      if (width) Object.defineProperty(window, 'innerWidth', width)
      if (viewport) Object.defineProperty(window, 'visualViewport', viewport)
      else Reflect.deleteProperty(window, 'visualViewport')
    }
  })
})
