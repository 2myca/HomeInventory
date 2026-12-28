// The photo of a packed item is sent last, after several reads. Until then it
// exists only in this page, so the reload prompt must wait (#248, second review).
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { watch } from 'vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'
import { useAppUpdateStore } from '../stores/appUpdate'
import { usePackingStore } from '../stores/packing'
import { useToastStore, type ToastOptions } from '../stores/toasts'
import LocalQuickPack from './LocalQuickPack.vue'

vi.mock('../imageUpload', async original => ({ ...await original<object>(), encodePhoto: async () => '/9j/2Q==' }))
enableAutoUnmount(afterEach)
beforeEach(() => localStorage.clear())

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const box: LocalInventory['Container'] = {
  id: id(3), groupId: session.groupId, number: 43, version: 1, label: 'Linen', description: null,
  locationId: null, moveStatus: null, containerType: null, size: null, bodyColor: null, lidColor: null,
  storedFor: null, qrStatus: null, contentsStatus: null,
}
const blanket: LocalInventory['CatalogueItem'] = { id: id(5), groupId: session.groupId, version: 1, name: 'Wool blanket', upc: null, category: null }
const placement: LocalInventory['Placement'] = { id: id(40), groupId: session.groupId, version: 1, itemId: blanket.id,
  containerId: box.id, locationId: null, locationNote: null, quantity: 1, notes: null }
const state = { state: 'packing' as const, packingBy: [], closed: null, itemKinds: 1, countedUnits: 1 }
const meta = { requestId: 'fixture', page: 1, pageSize: 200, totalCount: 0 }
const headers = { 'Content-Type': 'application/json' }
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers })
const page = (data: unknown[]) => json({ data, meta: { ...meta, totalCount: data.length } })

type Step = 'stock' | 'history' | 'gallery' | 'upload'
function gate() {
  let open!: () => void
  return { wait: new Promise<void>(resolve => { open = resolve }), open: () => open() }
}
/** Send the headers now and the body only after `wait`. */
function slowBody(value: unknown, wait: Promise<void>) {
  return new Response(new ReadableStream({ async start(controller) {
    await wait
    controller.enqueue(new TextEncoder().encode(JSON.stringify(value)))
    controller.close()
  } }), { headers })
}

async function fixture() {
  const gates: Partial<Record<Step, ReturnType<typeof gate>>> = {}
  const status: Partial<Record<Step, number>> = {}
  const reached: Step[] = []
  let saved = false
  async function step(name: Step, answer: () => Response) {
    reached.push(name)
    await gates[name]?.wait
    return status[name] ? json({ code: 'UNAVAILABLE', message: 'Down' }, status[name]) : answer()
  }
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async input => {
    const request = input as Request
    const { pathname } = new URL(request.url)
    if (pathname.endsWith('/placements')) return step('stock', () => { saved = true; return json({ data: placement, meta }, 201) })
    if (pathname.includes('/media-links/item/')) {
      if (request.method === 'GET') return step('gallery', () => json({ data: { version: 1, photos: [] }, meta }))
      // Answer with headers first: the receipt is read later.
      reached.push('upload')
      return status.upload ? json({ code: 'UNAVAILABLE', message: 'Down' }, status.upload)
        : slowBody({ data: { version: 2, mediaId: id(80) }, meta }, gates.upload?.wait ?? Promise.resolve())
    }
    if (pathname.endsWith('/additions')) return saved ? step('history', () => page([])) : page([])
    if (pathname.endsWith('/packing-states')) return json({ data: [{ ...state, containerId: box.id }], meta })
    if (pathname.endsWith('/catalogue-items')) return page([blanket])
    return page([])
  })
  const wrapper = mount(LocalQuickPack, { props: { box, sessionId: id(9), locations: [], finishing: false, packingError: '',
    accountId: session.accountId, inventory: createLocalApi(fetcher).forSession(session) }, global: { stubs: { LocalCameraScanner: true } } })
  usePackingStore().session = { sessionId: id(9), activeBoxId: box.id, area: null, boxes: [{ box, openedAt: null, ...state }] }
  await flushPromises()

  // Watch synchronously, so that even a gap between two promises is noticed.
  // Timed toasts always go first; take them away at once to see behind them.
  const toasts = useToastStore()
  const timed: ToastOptions[] = []
  const prompt = { offered: 0, visible: () => toasts.current?.message === 'Comb was updated.' }
  watch(() => toasts.current, entry => {
    if (!entry) return
    if (entry.persistent) prompt.offered++
    else { timed.push(entry); toasts.dismiss(entry.id) }
  }, { flush: 'sync' })
  useAppUpdateStore().report()
  expect(prompt.visible()).toBe(true)

  /** The real capture sheet: take a photo, choose the item, save. */
  async function pack() {
    await wrapper.findAll('button').find(button => button.text().includes('Add item'))!.trigger('click')
    const camera = wrapper.get('#capture-camera')
    Object.defineProperty(camera.element, 'files', { configurable: true, value: [new File(['jpeg'], 'camera.jpg', { type: 'image/jpeg' })] })
    await camera.trigger('change')
    await flushPromises()
    await wrapper.get('#capture-what').setValue('blanket')
    await wrapper.get('#capture-what').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    await wrapper.findAll('[role="option"]').find(option => option.text().includes('add another'))!.trigger('click')
    prompt.offered = 0
    await wrapper.get('.comb-capture-form').trigger('submit')
    await flushPromises()
  }
  async function expectHeldAt(name: Step) {
    await vi.waitFor(() => { expect(reached.at(-1)).toBe(name) })
    await flushPromises()
    expect(prompt.visible(), 'visible at ' + name).toBe(false)
    expect(prompt.offered, 'offered before ' + name).toBe(0)
  }
  const retry = () => timed.find(entry => entry.action?.label === 'Retry photo')!.action!.handler()
  return { wrapper, gates, status, reached, prompt, timed, pack, retry, expectHeldAt }
}

describe('reload prompt during a packing photo save', () => {
  it('waits from the stock save until the photo receipt has been read', async () => {
    const f = await fixture()
    const steps = ['stock', 'history', 'gallery', 'upload'] as const
    for (const name of steps) f.gates[name] = gate()
    await f.pack()
    for (const name of steps) {
      await f.expectHeldAt(name)
      f.gates[name]!.open()
    }
    await vi.waitFor(() => { expect(f.prompt.visible()).toBe(true) })
    expect(f.prompt.offered).toBe(1)
    expect(f.reached).toEqual(steps)
  })

  it('waits for Retry photo as well', async () => {
    const f = await fixture()
    f.status.upload = 503
    await f.pack()
    await vi.waitFor(() => { expect(f.prompt.visible()).toBe(true) })
    f.status.upload = undefined
    f.gates.gallery = gate()
    f.gates.upload = gate()
    f.prompt.offered = 0
    const retrying = f.retry()
    await f.expectHeldAt('gallery')
    f.gates.gallery.open()
    await f.expectHeldAt('upload')
    f.gates.upload.open()
    await retrying
    expect(f.prompt.visible()).toBe(true)
    expect(f.prompt.offered).toBe(1)
  })

  it.each(['stock', 'gallery', 'upload'] as const)('is released when the %s request is refused', async name => {
    const f = await fixture()
    f.status[name] = 400
    await f.pack()
    await vi.waitFor(() => { expect(f.reached.at(-1)).toBe(name) })
    await vi.waitFor(() => { expect(f.prompt.visible()).toBe(true) })
  })

  it('is released when the screen is left while the gallery is still loading', async () => {
    const f = await fixture()
    f.gates.gallery = gate()
    await f.pack()
    await f.expectHeldAt('gallery')
    f.wrapper.unmount()
    expect(f.prompt.visible()).toBe(true)
  })
})
