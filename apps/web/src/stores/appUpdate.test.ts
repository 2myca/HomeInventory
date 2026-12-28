import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, reactive } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ToastHost from '../components/ui/ToastHost.vue'
import { createLocalApi } from '../localApi'
import type { PackingRequest } from '../packingRequest'
import { useAppUpdateStore } from './appUpdate'
import { usePackingStore } from './packing'
import { useRouteStore } from './route'
import { useToastStore } from './toasts'
import { useWorkStore } from './workInProgress'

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

  const client = (send: typeof fetch) => createLocalApi(send).forSession({
    accountId: 'a', groupId: 'g', username: 'owner', idleExpiresAt: 1, absoluteExpiresAt: 2 })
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

  it.each([200, 503])('waits for a write until its response body has been read (HTTP %i)', async status => {
    let finish!: () => void
    const body = new ReadableStream({ start(controller) {
      finish = () => { controller.enqueue(new TextEncoder().encode('{"data":{}}')); controller.close() }
    } })
    const inventory = client(async () => new Response(body, { status, headers: { 'Content-Type': 'application/json' } }))
    update.report()
    const write = inventory.setPackingContinuation({ containerId: null } as never).catch(() => undefined)
    await flushPromises() // The headers have arrived by now, the body has not.
    expect(await shown()).toBe(false)
    finish()
    await write
    expect(await shown()).toBe(true)
  })

  it('stops waiting when the connection is lost', async () => {
    let lose!: () => void
    const inventory = client(() => new Promise((_resolve, reject) => { lose = () => reject(new TypeError('offline')) }))
    update.report()
    const write = inventory.setPackingContinuation({ containerId: null } as never)
    expect(await shown()).toBe(false)
    lose()
    await expect(write).rejects.toThrow('offline')
    expect(await shown()).toBe(true)
  })

  it('does not wait for reads or for recording a recent view', async () => {
    const inventory = client(() => new Promise(() => undefined))
    update.report()
    void inventory.locations()
    void inventory.recordRecentView({} as never)
    expect(await shown()).toBe(true)
  })

  it('waits for a save that is between requests', async () => {
    const work = useWorkStore()
    update.report()
    const token = work.begin()
    expect(await shown()).toBe(false)
    work.end(token)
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
