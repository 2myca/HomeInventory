import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, ref } from 'vue'
import SuggestField from './SuggestField.vue'

function field(suggest = vi.fn<(q: string, signal: AbortSignal) => Promise<readonly string[]>>().mockResolvedValue(['Fictional Market', 'Sample Goods']), initial = '') {
  const host = defineComponent({
    components: { SuggestField },
    setup() { return { value: ref(initial), suggest, submit: vi.fn() } },
    template: '<form @submit.prevent="submit"><label for="store">Store</label><SuggestField id="store" v-model="value" :suggest="suggest" maxlength="200" /><button>Save</button></form>',
  })
  const wrapper = mount(host, { attachTo: document.body })
  return { wrapper, input: wrapper.get<HTMLInputElement>('#store'), suggest }
}

afterEach(() => { vi.useRealTimers() })

describe('SuggestField', () => {
  it('opens on focus, announces the list and active option, picks with Enter without submitting, and leaves focus on the input', async () => {
    const { wrapper, input, suggest } = field()
    try {
      input.element.focus()
      await flushPromises()
      expect(suggest).toHaveBeenCalledWith('', expect.any(AbortSignal))
      expect(input.attributes()).toMatchObject({ role: 'combobox', 'aria-autocomplete': 'list', 'aria-expanded': 'true' })
      const list = wrapper.get('[role="listbox"]')
      expect(input.attributes('aria-controls')).toBe(list.attributes('id'))
      const options = list.findAll('[role="option"]')
      expect(options.map(option => option.text())).toEqual(['Fictional Market', 'Sample Goods'])
      expect(input.attributes('aria-activedescendant')).toBeUndefined()
      await input.trigger('keydown', { key: 'ArrowDown' })
      expect(input.attributes('aria-activedescendant')).toBe(options[0]!.attributes('id'))
      expect(options[0]!.attributes('aria-selected')).toBe('true')
      await input.trigger('keydown', { key: 'ArrowUp' })
      expect(input.attributes('aria-activedescendant')).toBe(options[1]!.attributes('id'))
      const enter = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })
      input.element.dispatchEvent(enter)
      await flushPromises()
      expect(enter.defaultPrevented).toBe(true)
      expect(input.element.value).toBe('Sample Goods')
      expect(input.attributes('aria-expanded')).toBe('false')
      expect(input.attributes('aria-activedescendant')).toBeUndefined()
      expect(document.activeElement).toBe(input.element)
      expect(wrapper.vm.submit).not.toHaveBeenCalled()
      await input.trigger('click')
      await flushPromises()
      const escape = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })
      input.element.dispatchEvent(escape)
      await flushPromises()
      expect(escape.defaultPrevented).toBe(true)
      expect(input.element.value).toBe('Sample Goods')
      expect(input.attributes('aria-expanded')).toBe('false')
      await input.trigger('click')
      await flushPromises()
      await input.trigger('keydown', { key: 'Tab' })
      expect(input.attributes('aria-expanded')).toBe('false')
    } finally { wrapper.unmount() }
  })

  it('debounces typing, aborts the previous read immediately, and ignores a late result even if the provider ignores abort', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    let late!: (names: string[]) => void
    const provider = vi.fn<(q: string, signal: AbortSignal) => Promise<readonly string[]>>()
      .mockImplementationOnce(() => new Promise(resolve => { late = resolve }))
      .mockResolvedValue(['Sample Goods'])
    const { wrapper, input } = field(provider)
    try {
      input.element.focus()
      const earlier = provider.mock.calls[0]![1]
      await input.setValue('S')
      expect(earlier.aborted).toBe(true)
      await vi.advanceTimersByTimeAsync(150)
      await input.setValue('Sa')
      await vi.advanceTimersByTimeAsync(199)
      expect(provider).toHaveBeenCalledTimes(1)
      await vi.advanceTimersByTimeAsync(1)
      expect(provider).toHaveBeenLastCalledWith('Sa', expect.any(AbortSignal))
      expect(wrapper.findAll('[role="option"]').map(option => option.text())).toEqual(['Sample Goods', 'Use "Sa"'])
      late(['Stale result'])
      await flushPromises()
      expect(wrapper.text()).not.toContain('Stale result')
    } finally { wrapper.unmount() }
  })

  it('offers the typed name last only if no match equals it ignoring case and outer spaces', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const provider = vi.fn<(q: string, signal: AbortSignal) => Promise<readonly string[]>>().mockResolvedValue(['Sample Goods', 'Other Market'])
    const { wrapper, input } = field(provider)
    try {
      input.element.focus()
      await flushPromises()
      await input.setValue('  SAMPLE goods  ')
      await vi.advanceTimersByTimeAsync(200)
      expect(provider).toHaveBeenLastCalledWith('SAMPLE goods', expect.any(AbortSignal))
      expect(wrapper.findAll('[role="option"]').map(option => option.text())).toEqual(['Sample Goods', 'Other Market'])
      await input.setValue('  New Market  ')
      await vi.advanceTimersByTimeAsync(200)
      const options = wrapper.findAll('[role="option"]')
      expect(options.map(option => option.text())).toEqual(['Sample Goods', 'Other Market', 'Use "New Market"'])
      await options[2]!.trigger('click')
      expect(input.element.value).toBe('New Market')
      expect(input.attributes('aria-expanded')).toBe('false')
      expect(wrapper.vm.submit).not.toHaveBeenCalled()
    } finally { wrapper.unmount() }
  })

  it('allows a new value even when an otherwise successful search finds nothing', async () => {
    const provider = vi.fn<(q: string, signal: AbortSignal) => Promise<readonly string[]>>().mockResolvedValue([])
    const { wrapper, input } = field(provider, 'Unlisted Market')
    try {
      input.element.focus()
      await flushPromises()
      expect(wrapper.get('[role="option"]').text()).toBe('Use "Unlisted Market"')
    } finally { wrapper.unmount() }
  })

  it('invalidates an in-flight read on blur or unmount', async () => {
    const provider = vi.fn<(q: string, signal: AbortSignal) => Promise<readonly string[]>>().mockImplementation(() => new Promise(() => {}))
    const { wrapper, input } = field(provider)
    input.element.focus()
    input.element.blur()
    expect(provider.mock.calls[0]![1].aborted).toBe(true)
    input.element.focus()
    wrapper.unmount()
    expect(provider.mock.calls[1]![1].aborted).toBe(true)
  })

  it('silently falls back to text on failure or timeout, keeping the draft', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const provider = vi.fn<(q: string, signal: AbortSignal) => Promise<readonly string[]>>()
      .mockRejectedValueOnce(new Error('Offline')).mockImplementationOnce(() => new Promise(() => {}))
    const { wrapper, input } = field(provider, 'My Market')
    try {
      input.element.focus()
      await flushPromises()
      expect(input.attributes('aria-expanded')).toBe('false')
      expect(wrapper.find('[role="alert"]').exists()).toBe(false)
      await input.setValue('New Market')
      await vi.advanceTimersByTimeAsync(200)
      const signal = provider.mock.calls[1]![1]
      await vi.advanceTimersByTimeAsync(5000)
      expect(signal.aborted).toBe(true)
      expect(input.element.value).toBe('New Market')
      expect(input.attributes('aria-expanded')).toBe('false')
      expect(wrapper.findAll('[role="option"]')).toHaveLength(0)
      expect(wrapper.text()).toBe('StoreSave')
    } finally { wrapper.unmount() }
  })
})
