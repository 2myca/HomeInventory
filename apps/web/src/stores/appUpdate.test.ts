import { mount } from '@vue/test-utils'
import { nextTick, reactive } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ToastHost from '../components/ui/ToastHost.vue'
import { trackWrites } from '../localTransport'
import type { PackingRequest } from '../packingRequest'
import { useAppUpdateStore } from './appUpdate'
import { usePackingStore } from './packing'
import { useRouteStore } from './route'
import { useToastStore } from './toasts'

describe('reload prompt after an update', () => {
  const lock = reactive({ form: null as unknown, movement: null, scanPlacement: null, boxItemEditor: null,
    managerEditing: false, barcodeCreating: false, preferencesSaving: false })
  let wrapper: ReturnType<typeof mount>
  let update: ReturnType<typeof useAppUpdateStore>

  beforeEach(() => {
    lock.form = null
    wrapper = mount(ToastHost)
    update = useAppUpdateStore()
    useRouteStore().start(() => undefined, () => lock)
  })
  afterEach(() => { useRouteStore().stop(); wrapper.unmount(); vi.useRealTimers() })

  async function shown() {
    await nextTick()
    return wrapper.find('.comb-toast').exists() && wrapper.get('.comb-toast').text().includes('Comb was updated.')
  }

  it('offers Reload and stays until it is dismissed', async () => {
    vi.useFakeTimers()
    expect(await shown()).toBe(false)
    update.report()
    expect(await shown()).toBe(true)
    expect(wrapper.get('.comb-toast-action').text()).toBe('Reload')
    await vi.advanceTimersByTimeAsync(24 * 60 * 60 * 1000)
    expect(await shown()).toBe(true)
  })

  it('waits for the navigation lock to clear, then shows once', async () => {
    lock.form = {}
    update.report()
    update.report()
    expect(await shown()).toBe(false)
    lock.form = null
    expect(await shown()).toBe(true)
    // Out of reach again while another form is open, and back afterwards.
    lock.form = {}
    expect(await shown()).toBe(false)
    lock.form = null
    expect(await shown()).toBe(true)
    // One prompt per page load: later failures add nothing after it is dismissed.
    await wrapper.get('[aria-label="Dismiss notification"]').trigger('click')
    update.report()
    expect(await shown()).toBe(false)
    expect(useToastStore().current).toBeUndefined()
  })

  it('waits for a write in flight, whether it succeeds or fails', async () => {
    update.report()
    for (const outcome of ['answered', 'failed'] as const) {
      let settle!: () => void
      const send = trackWrites(() => new Promise((resolve, reject) => {
        settle = () => outcome === 'answered' ? resolve(new Response()) : reject(new TypeError('offline'))
      }))
      const write = send(new Request('https://comb.example.com/api/x', { method: 'PATCH' })).catch(() => undefined)
      expect(await shown(), outcome).toBe(false)
      settle()
      await write
      expect(await shown(), outcome).toBe(true)
    }
  })

  it('does not wait for reads or for recording a recent view', async () => {
    update.report()
    const send = trackWrites(() => new Promise(() => undefined))
    void send(new Request('https://comb.example.com/api/x'))
    void send(new Request('https://comb.example.com/api/groups/g/recent-views', { method: 'POST' }))
    expect(await shown()).toBe(true)
  })

  it('waits while packing is busy or a packing change is unconfirmed', async () => {
    const packing = usePackingStore()
    update.report()
    packing.busy = true
    expect(await shown()).toBe(false)
    packing.busy = false
    expect(await shown()).toBe(true)
    packing.setPending({ kind: 'create' } as PackingRequest)
    expect(await shown()).toBe(false)
    packing.setPending(null)
    expect(await shown()).toBe(true)
  })

  it('gives way to a timed toast such as Undo, then returns', async () => {
    vi.useFakeTimers()
    update.report()
    expect(await shown()).toBe(true)
    useToastStore().show({ message: 'Box moved.', action: { label: 'Undo', handler: () => undefined } })
    expect(await shown()).toBe(false)
    expect(wrapper.get('.comb-toast-action').text()).toBe('Undo')
    await vi.advanceTimersByTimeAsync(5000)
    expect(await shown()).toBe(true)
  })
})
