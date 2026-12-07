import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalApp from './LocalApp.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from './localApi'

const session: LocalSession = {
  accountId: '018f0000-0000-7000-8000-000000000001',
  groupId: '018f0000-0000-7000-8000-000000000002',
  username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200,
}
const room: LocalInventory['Location'] = {
  id: '018f0000-0000-7000-8000-000000000003', groupId: session.groupId,
  version: 1, name: 'Garage shelf', parentId: null,
}
const box: LocalInventory['Container'] = {
  id: '018f0000-0000-7000-8000-000000000004', groupId: session.groupId,
  number: 42, version: 1, label: 'Camping tote', description: 'Unsorted supplies',
  locationId: room.id, moveStatus: null, containerType: 'Plastic tote', size: 'large',
  bodyColor: 'black', lidColor: 'yellow', storedFor: 'Family', qrStatus: 'unlabelled', contentsStatus: 'unknown',
}
const item: LocalInventory['CatalogueItem'] = {
  id: '018f0000-0000-7000-8000-000000000005', groupId: session.groupId,
  version: 1, name: 'Lantern', upc: null, category: null,
}
const placement: LocalInventory['Placement'] = {
  id: '018f0000-0000-7000-8000-000000000006', groupId: session.groupId,
  version: 1, itemId: item.id, containerId: box.id, locationId: null,
  locationNote: null, quantity: 2, notes: null,
}
const base = '/api/boxtrack/v1/groups/' + session.groupId
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), {
  status, headers: { 'Content-Type': 'application/json' },
})
function page<T>(data: T[], url: URL, totalCount = data.length) {
  return { data, meta: { requestId: 'fixture', page: Number(url.searchParams.get('page') ?? 1),
    pageSize: Number(url.searchParams.get('pageSize') ?? 50), totalCount } }
}
function fixture() {
  let signedIn = false
  let logoutFails = false
  let sessionFails = false
  let expireSearch = false
  let delayed: Promise<Response> | null = null
  const fetcher = vi.fn<typeof fetch>(async input => {
    const request = input as Request
    const url = new URL(request.url)
    const path = url.pathname
    if (path === '/api/local-auth/v1/session') {
      if (sessionFails) return json({ code: 'SERVICE_UNAVAILABLE', message: 'Unavailable' }, 503)
      return signedIn ? json(session) : json({ code: 'UNAUTHORIZED', message: 'Sign in' }, 401)
    }
    if (path === '/api/local-auth/v1/login') {
      signedIn = true
      return json(session)
    }
    if (path === '/api/local-auth/v1/logout') {
      if (logoutFails) return json({ code: 'SERVICE_UNAVAILABLE', message: 'Unavailable' }, 503)
      signedIn = false
      return new Response(null, { status: 204 })
    }
    if (!signedIn) return json({ code: 'UNAUTHORIZED', message: 'Sign in' }, 401)
    if (path === base + '/locations') return json(page([room], url))
    if (path === base + '/catalogue-items') return json(page([item], url))
    if (path === base + '/containers') {
      if (url.searchParams.has('q')) {
        if (delayed) return delayed
        return json(page([box], url))
      }
      return json(page([box], url, 25))
    }
    if (path === base + '/search') {
      if (expireSearch) { signedIn = false; return json({ code: 'UNAUTHORIZED', message: 'Sign in' }, 401) }
      const result: LocalInventory['SearchMatch'] = { item, placement, container: box, effectiveLocationId: room.id }
      return json(page(url.searchParams.get('q') === 'yellow' ? [] : [result], url))
    }
    if (path === base + '/containers/' + box.id) return json({ data: box, meta: { requestId: 'fixture' } })
    if (path === base + '/containers/' + box.id + '/placements') return json(page([], url))
    throw new Error('Unexpected request ' + path)
  })
  return {
    fetcher, api: createLocalApi(fetcher), signIn: () => { signedIn = true },
    failLogout: () => { logoutFails = true }, failSession: () => { sessionFails = true },
    expireSearch: () => { expireSearch = true }, delayBoxes: (promise: Promise<Response>) => { delayed = promise },
  }
}

describe('modern authenticated Vue entry', () => {
  it('requires a session before loading inventory; signs in and shows real page metadata', async () => {
    const f = fixture()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    expect(f.fetcher).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('Welcome to BoxTrack.')
    await wrapper.get('#local-username').setValue('owner')
    await wrapper.get('#local-password').setValue('fixture password')
    await wrapper.get('form.local-login').trigger('submit')
    await flushPromises()
    expect(wrapper.find('#local-password').exists()).toBe(false)
    expect(wrapper.text()).toContain('Camping tote')
    expect(wrapper.text()).toContain('25 boxes')
    expect(wrapper.text()).toContain('Unlabelled')
    await wrapper.get('nav[aria-label="All boxes pages"] button:last-child').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Page 2 of 2')
    expect(f.fetcher.mock.calls.some(([request]) => new URL((request as Request).url).searchParams.get('page') === '2')).toBe(true)
    wrapper.unmount()
  })

  it('restores session and finds descriptive boxes without any recorded item matches', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('#modern-search').setValue('yellow')
    await wrapper.get('form[role="search"]').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('No recorded item placements matched.')
    expect(wrapper.text()).toContain('Matching boxes')
    await wrapper.get('.box-card').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('yellow lid')
    expect(wrapper.text()).toContain('Contents unknown')
    expect(wrapper.text()).toContain('Garage shelf')
    expect(wrapper.text()).toContain('does not establish that the box is empty')
    await wrapper.get('.back').trigger('click')
    await wrapper.get('#modern-search').setValue('Lantern')
    await wrapper.get('form[role="search"]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('.results-list').text()).toContain('Box 42 · Garage shelf')
    wrapper.unmount()
  })

  it('clears inventory on expiry even when a concurrent response returns later', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    let resolve!: (value: Response) => void
    f.delayBoxes(new Promise<Response>(done => { resolve = done }))
    f.expireSearch()
    await wrapper.get('#modern-search').setValue('Lantern')
    await wrapper.get('form[role="search"]').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('Your session ended')
    expect(wrapper.text()).not.toContain('Camping tote')
    resolve(json({ data: [box], meta: { requestId: 'late', page: 1, pageSize: 24, totalCount: 1 } }))
    await flushPromises()
    expect(wrapper.text()).not.toContain('Camping tote')
    expect(wrapper.find('#local-password').exists()).toBe(true)
    wrapper.unmount()
  })

  it('does not claim failed sign-out succeeded, and rechecks the session', async () => {
    const f = fixture()
    f.signIn()
    f.failLogout()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('.local-signout').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Sign-out could not be confirmed')
    expect(wrapper.text()).not.toContain('Camping tote')
    expect(wrapper.find('#local-password').exists()).toBe(false)
    await wrapper.get('button.local-primary').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Camping tote')
    wrapper.unmount()
  })

  it('clears the workspace after successful sign-out and does not read inventory when session check fails', async () => {
    const f = fixture()
    f.signIn()
    const wrapper = mount(LocalApp, { props: { api: f.api } })
    await flushPromises()
    await wrapper.get('.local-signout').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('Camping tote')
    expect(wrapper.find('#local-password').exists()).toBe(true)
    wrapper.unmount()
    const unavailable = fixture()
    unavailable.failSession()
    const next = mount(LocalApp, { props: { api: unavailable.api } })
    await flushPromises()
    expect(next.text()).toContain('Unable to check your session')
    expect(unavailable.fetcher).toHaveBeenCalledTimes(1)
    expect(next.find('#local-password').exists()).toBe(false)
    next.unmount()
  })
})
