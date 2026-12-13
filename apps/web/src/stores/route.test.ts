import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia } from 'pinia'
import { localRouteHash, parseLocalRoute } from '../localRoutes'
import { useRouteStore } from './route'

const groupId = '01912345-6789-7abc-8def-0123456789ab'
const id = '01912345-6789-7abc-8def-0123456789ac'
const box = { kind: 'resource', resource: 'boxes', groupId, id } as const
const emptyLock = () => ({
  form: null, movement: null, scanPlacement: null, boxItemEditor: null,
  managerEditing: false, barcodeCreating: false, preferencesSaving: false,
  packingSwitch: null, packingBusy: false, packing: null,
})

describe('local route store', () => {
  let store: ReturnType<typeof useRouteStore>
  beforeEach(() => {
    window.history.replaceState(null, '', '#/find')
    store = useRouteStore(createPinia())
  })
  afterEach(() => {
    store.stop()
    window.history.replaceState(null, '', '#/find')
  })

  function navigate(hash: string, event = 'hashchange') {
    window.history.pushState(null, '', hash)
    window.dispatchEvent(new Event(event))
  }

  it('parses hash changes using the existing grammar, retaining exact household identity and hashes', () => {
    const render = vi.fn()
    store.start(render, emptyLock)
    const hash = '#/groups/' + groupId + '/boxes/' + id
    navigate(hash)
    expect(store.currentRoute).toEqual(box)
    expect(store.currentRoute).toEqual(parseLocalRoute(hash))
    expect(store.acceptedHash).toBe(hash)
    expect(render).toHaveBeenLastCalledWith(box, store.routeGeneration, hash)
    store.setRoute({ kind: 'workspace', page: 'pack' })
    expect(window.location.hash).toBe('#/pack')
    store.setRoute(box)
    expect(window.location.hash).toBe(hash)
    expect(localRouteHash(box)).toBe(hash)
  })

  it('passes invalid URLs through as null without silently rewriting the URL', () => {
    const render = vi.fn()
    store.start(render, emptyLock)
    const hash = '#/groups/not-a-household/boxes/' + id
    navigate(hash)
    expect(store.currentRoute).toBeNull()
    expect(store.acceptedHash).toBe(hash)
    expect(window.location.hash).toBe(hash)
    expect(render).toHaveBeenLastCalledWith(null, store.routeGeneration, hash)
  })

  it('invalidates stale responses after history navigation and explicit invalidation', async () => {
    let resolve!: () => void
    const response = new Promise<void>(done => { resolve = done })
    const displayed = vi.fn()
    store.start(async (route, request) => {
      if (route?.kind === 'resource') {
        await response
        if (store.isCurrent(request)) displayed(route)
      }
    }, emptyLock)
    navigate(localRouteHash(box))
    const previous = store.routeGeneration
    navigate('#/pack', 'popstate')
    expect(store.isCurrent(previous)).toBe(false)
    resolve()
    await response
    expect(displayed).not.toHaveBeenCalled()
    const current = store.routeGeneration
    store.invalidate()
    expect(store.isCurrent(current)).toBe(false)
  })

  it('blocks user-initiated Home navigation while a write is active', () => {
    const lock = { ...emptyLock(), preferencesSaving: true }
    const render = vi.fn()
    store.start(render, () => lock)
    const generation = store.routeGeneration
    const home = { kind: 'workspace', page: 'home' } as const
    store.requestNavigation(home)
    expect(window.location.hash).toBe('#/find')
    expect(store.routeGeneration).toBe(generation)
    expect(store.routeNotice).toBe('Finish or cancel the current action before navigating.')
    expect(render).toHaveBeenCalledTimes(1)
    lock.preferencesSaving = false
    store.requestNavigation(home)
    expect(window.location.hash).toBe('#/home')
    expect(store.currentRoute).toEqual(home)
    expect(store.routeNotice).toBe('')
    expect(render).toHaveBeenCalledTimes(2)
  })

  it('blocks hash and browser history navigation while an existing write lock is active', () => {
    const lock = { ...emptyLock(), preferencesSaving: true }
    const render = vi.fn()
    store.start(render, () => lock)
    const previous = store.routeGeneration
    for (const event of ['hashchange', 'popstate']) {
      navigate('#/pack', event)
      expect(window.location.hash).toBe('#/find')
      expect(store.currentRoute).toEqual({ kind: 'workspace', page: 'find' })
      expect(store.routeGeneration).toBe(previous)
      expect(store.routeNotice).toBe('Finish or cancel the current action before navigating.')
    }
    expect(render).toHaveBeenCalledTimes(1)
    lock.preferencesSaving = false
    navigate('#/pack')
    expect(store.currentRoute).toEqual({ kind: 'workspace', page: 'pack' })
    expect(store.routeNotice).toBe('')
  })
})
