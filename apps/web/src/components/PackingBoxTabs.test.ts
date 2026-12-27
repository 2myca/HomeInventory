import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import PackingBoxTabs from './PackingBoxTabs.vue'
import type { SessionBox } from '../packingSession'

const box = (number: number, overrides: Partial<SessionBox> = {}): SessionBox => ({
  box: { id: 'box-' + number, number, label: 'Box label ' + number, groupId: 'group', version: 1, description: null,
    locationId: null, moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null,
    storedFor: null, qrStatus: null, contentsStatus: null },
  openedAt: null, state: 'packing', packingBy: [{ accountId: 'mine', displayName: 'Me' }],
  closed: null, itemKinds: 2, countedUnits: 5, ...overrides,
})
const originalWidth = Object.getOwnPropertyDescriptor(window, 'innerWidth')!
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); Object.defineProperty(window, 'innerWidth', originalWidth) })
function setup(boxes: SessionBox[], width = 1100, phone = false, activeId = boxes[0]!.box.id) {
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: phone ? 390 : 1440 })
  let resize = () => {}
  let available = width
  const disconnect = vi.fn()
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => available)
  vi.stubGlobal('ResizeObserver', class {
    constructor(callback: () => void) { resize = callback }
    observe() {}
    disconnect = disconnect
  })
  const wrapper = mount(PackingBoxTabs, { props: { boxes, activeId, disabled: false, currentAccountId: 'mine' }, attachTo: document.body })
  return { wrapper, disconnect, resize: (next: number) => { available = next; resize() } }
}

describe('open box tabs', () => {
  it('uses manual activation and roving focus with Left, Right, Home, End, Enter and Space', async () => {
    const f = setup([box(42), box(43), box(44)], 1100, false, 'box-43')
    const tabs = () => f.wrapper.get('[role="tablist"][aria-label="Open boxes"]').findAll('[role="tab"]')
    try {
      await flushPromises()
      expect(tabs().map(tab => tab.attributes('tabindex'))).toEqual(['-1', '0', '-1'])
      expect(tabs().map(tab => tab.attributes('aria-selected'))).toEqual(['false', 'true', 'false'])
      expect(tabs()[1]!.attributes('aria-controls')).toBe('packing-box-panel')
      expect(tabs()[1]!.attributes('id')).toBe('packing-box-tab-box-43')
      ;(tabs()[1]!.element as HTMLButtonElement).focus()
      await tabs()[1]!.trigger('keydown', { key: 'ArrowRight' })
      await flushPromises()
      expect(document.activeElement).toBe(tabs()[2]!.element)
      expect(f.wrapper.emitted('select')).toBeUndefined()
      await tabs()[2]!.trigger('keydown', { key: 'ArrowRight' })
      await flushPromises()
      expect(document.activeElement).toBe(tabs()[0]!.element)
      await tabs()[0]!.trigger('keydown', { key: 'ArrowLeft' })
      await flushPromises()
      expect(document.activeElement).toBe(tabs()[2]!.element)
      await tabs()[2]!.trigger('keydown', { key: 'Home' })
      await flushPromises()
      expect(document.activeElement).toBe(tabs()[0]!.element)
      await tabs()[0]!.trigger('keydown', { key: 'End' })
      await flushPromises()
      expect(document.activeElement).toBe(tabs()[2]!.element)
      expect(tabs().map(tab => tab.attributes('tabindex'))).toEqual(['-1', '-1', '0'])
      expect(tabs()[1]!.attributes('aria-selected')).toBe('true')
      await tabs()[2]!.trigger('keydown', { key: 'Enter' })
      await tabs()[2]!.trigger('keydown', { key: ' ' })
      await tabs()[0]!.trigger('click')
      expect(f.wrapper.emitted('select')).toEqual([['box-44'], ['box-44'], ['box-42']])
      await f.wrapper.setProps({ activeId: 'box-42' })
      expect(tabs()[0]!.attributes('aria-selected')).toBe('true')
    } finally { f.wrapper.unmount() }
    expect(f.disconnect).toHaveBeenCalledOnce()
  })

  it('shows only other-account initials, names only in accessible labels, and a closed lock', async () => {
    const f = setup([box(42), box(43, { state: 'closed', packingBy: [
      { accountId: 'mine', displayName: 'Me' }, { accountId: 'partner', displayName: 'Alex' }, { accountId: 'third', displayName: 'Pat' },
    ] })])
    try {
      await flushPromises()
      const [own, shared] = f.wrapper.findAll('[role="tab"]')
      expect(own!.find('.comb-pack-tab-presence').exists()).toBe(false)
      expect(own!.attributes('aria-label')).not.toContain('Me')
      expect(shared!.get('.comb-pack-tab-presence').text()).toBe('A')
      expect(shared!.text()).not.toContain('Alex')
      expect(shared!.attributes('aria-label')).toContain('Box 43, Box label 43, 2 kinds, Closed, Packing with Alex, Pat')
      expect(shared!.find('.comb-pack-tab-lock').exists()).toBe(true)
      expect(own!.find('.comb-pack-tab-lock').exists()).toBe(false)
      expect(shared!.get('.comb-pack-tab-count').text()).toBe('2')
    } finally { f.wrapper.unmount() }
  })

  it('measures phone overflow, reserves controls, and never hides a selected box', async () => {
    const f = setup([42, 43, 44, 45, 46, 47].map(n => box(n)), 358, true, 'box-47')
    try {
      await flushPromises()
      const tabs = () => f.wrapper.findAll('[role="tab"]')
      expect(tabs().map(tab => tab.get('.comb-pack-tab-number').text())).toEqual(['42', '43', '47'])
      expect(tabs().find(tab => tab.attributes('aria-selected') === 'true')!.attributes('id')).toBe('packing-box-tab-box-47')
      expect(f.wrapper.find('.comb-pack-tab-name').exists()).toBe(false)
      const more = f.wrapper.get('.comb-pack-tab-more')
      expect(more.text()).toBe('+3 more')
      await more.trigger('click')
      expect(f.wrapper.emitted('more')).toEqual([[]])
      await f.wrapper.get('[aria-label="Open a box"]').trigger('click')
      expect(f.wrapper.emitted('add')).toEqual([[]])
      f.resize(500)
      await flushPromises()
      expect(tabs()).toHaveLength(6)
      expect(f.wrapper.find('.comb-pack-tab-more').exists()).toBe(false)
      f.resize(230)
      await flushPromises()
      expect(tabs().map(tab => tab.get('.comb-pack-tab-number').text())).toEqual(['47'])
      expect(f.wrapper.get('.comb-pack-tab-more').text()).toBe('+5 more')
      expect(tabs()[0]!.attributes('tabindex')).toBe('0')
    } finally { f.wrapper.unmount() }
  })

  it('disables selection, overflow and add while locked', async () => {
    const f = setup([42, 43, 44].map(n => box(n)), 300)
    try {
      await f.wrapper.setProps({ disabled: true })
      expect(f.wrapper.findAll('button').every(button => button.attributes('disabled') !== undefined)).toBe(true)
      const tab = f.wrapper.get('[role="tab"]')
      expect(tab.attributes('tabindex')).toBe('-1')
      await tab.trigger('keydown', { key: 'Enter' })
      await tab.trigger('click')
      await f.wrapper.get('.comb-pack-tab-more').trigger('click')
      await f.wrapper.get('.comb-pack-tab-add').trigger('click')
      expect(f.wrapper.emitted('select')).toBeUndefined()
      expect(f.wrapper.emitted('add')).toBeUndefined()
      expect(f.wrapper.emitted('more')).toBeUndefined()
    } finally { f.wrapper.unmount() }
  })
})
