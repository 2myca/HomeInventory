import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import LocalMediaPicker from './LocalMediaPicker.vue'
import { createLocalApi, type LocalInventory, type LocalSession } from '../localApi'

const id = (n: number) => '018f0000-0000-7000-8000-' + String(n).padStart(12, '0')
const session: LocalSession = { accountId: id(1), groupId: id(2), username: 'owner', idleExpiresAt: 100, absoluteExpiresAt: 200 }
const garage: LocalInventory['MediaEntry'] = { id: id(3), title: 'Garage photograph', category: 'location', visibility: 'household', systemKey: null, thumbnail: 'fixture' }
const kitchen: LocalInventory['MediaEntry'] = { ...garage, id: id(4), title: 'Kitchen photograph' }
const privatePhoto: LocalInventory['MediaEntry'] = { ...garage, id: id(5), title: 'Private photograph', visibility: 'private' }
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
const page = (data: LocalInventory['MediaEntry'][], number = 1, total = 25) => json({ data, meta: { requestId: 'fixture', page: number, pageSize: 24, totalCount: total } })

describe('searchable shared media library', () => {
  it('uses room context by default, ranks typed titles, clears draft choice and pages exact query', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(page([garage, kitchen]))
    const wrapper = mount(LocalMediaPicker, { props: { inventory: createLocalApi(fetcher).forSession(session), contextName: 'Garage' } })
    await flushPromises()
    const url = (i: number) => new URL((fetcher.mock.calls[i]![0] as Request).url)
    expect(url(0).searchParams.get('q')).toBe('Garage')
    await wrapper.get('.shared-media-grid button').trigger('click')
    expect(wrapper.emitted('selected')).toEqual([[garage]])
    fetcher.mockResolvedValueOnce(page([kitchen, garage]))
    await wrapper.get('input[type="search"]').setValue('Kitchen')
    await wrapper.get('.shared-media-search').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('clear')).toHaveLength(1)
    expect(url(1).searchParams.get('q')).toBe('Kitchen')
    expect(wrapper.findAll('.shared-media-grid button')[0]!.text()).toContain('Kitchen')
    expect(wrapper.findAll('.shared-media-grid button')).toHaveLength(2)
    expect(wrapper.text()).toContain('Other available photos remain')
    fetcher.mockResolvedValueOnce(page([privatePhoto], 2))
    await wrapper.get('[aria-label="Library photographs pages"]').findAll('button')[1]!.trigger('click')
    await flushPromises()
    expect(url(2).searchParams.get('q')).toBe('Kitchen')
    expect(url(2).searchParams.get('page')).toBe('2')
    fetcher.mockResolvedValueOnce(page([garage, kitchen]))
    await wrapper.findAll('button').find(button => button.text() === 'Clear')!.trigger('click')
    await flushPromises()
    expect(url(3).searchParams.get('q')).toBe('Garage')
    expect(url(3).searchParams.get('page')).toBe('1')
    expect(fetcher.mock.calls.every(([request]) => (request as Request).method === 'GET')).toBe(true)
    wrapper.unmount()
  })

  it('ignores stale search results and prevents private selection for shared room images', async () => {
    let resolveOld!: (response: Response) => void
    const fetcher = vi.fn<typeof fetch>().mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve }))
    const wrapper = mount(LocalMediaPicker, { props: { inventory: createLocalApi(fetcher).forSession(session), sharedOnly: true } })
    await flushPromises()
    fetcher.mockResolvedValueOnce(page([privatePhoto, kitchen], 1, 2))
    await wrapper.get('input[type="search"]').setValue('Kitchen')
    await wrapper.get('.shared-media-search').trigger('submit')
    await flushPromises()
    resolveOld(page([garage], 1, 1))
    await flushPromises()
    const buttons = wrapper.findAll('.shared-media-grid button')
    expect(buttons).toHaveLength(2)
    expect(buttons[0]!.text()).toContain('Private photograph')
    expect(buttons[0]!.attributes('disabled')).toBeDefined()
    await buttons[0]!.trigger('click')
    expect(wrapper.emitted('selected')).toBeUndefined()
    await buttons[1]!.trigger('click')
    expect(wrapper.emitted('selected')).toEqual([[kitchen]])
    wrapper.unmount()
  })

  it('clears old results after a failed search, retries the same query and expires on 401', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(page([garage]))
    const wrapper = mount(LocalMediaPicker, { props: { inventory: createLocalApi(fetcher).forSession(session) } })
    await flushPromises()
    fetcher.mockResolvedValueOnce(json({ code: 'SERVICE_UNAVAILABLE' }, 503))
    await wrapper.get('input[type="search"]').setValue('Bedroom')
    await wrapper.get('.shared-media-search').trigger('submit')
    await flushPromises()
    expect(wrapper.find('.shared-media-grid').exists()).toBe(false)
    expect(wrapper.get('[role="alert"]').text()).toContain('could not be loaded')
    fetcher.mockResolvedValueOnce(json({ code: 'UNAUTHORIZED' }, 401))
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(new URL((fetcher.mock.calls[2]![0] as Request).url).searchParams.get('q')).toBe('Bedroom')
    expect(wrapper.emitted('expired')).toHaveLength(1)
    expect(wrapper.emitted('selected')).toBeUndefined()
    wrapper.unmount()
  })
})
