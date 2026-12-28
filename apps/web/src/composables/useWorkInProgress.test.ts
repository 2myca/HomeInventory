import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { useWorkStore } from '../stores/workInProgress'
import { useWorkInProgress } from './useWorkInProgress'

function screen() {
  let wholeSave!: ReturnType<typeof useWorkInProgress>
  const wrapper = mount({ setup() { wholeSave = useWorkInProgress(); return () => null } })
  return { wrapper, wholeSave, work: useWorkStore() }
}
const never = () => new Promise<never>(() => undefined)

describe('work in progress', () => {
  it('stays active until every token has ended, and ignores a repeated end', () => {
    const { work } = screen()
    const [first, second] = [work.begin(), work.begin()]
    work.end(first)
    work.end(first)
    expect(work.active).toBe(true)
    work.end(second)
    expect(work.active).toBe(false)
  })

  it('starts at once, passes the result or error through, and ends either way', async () => {
    const { wholeSave, work } = screen()
    const saved = wholeSave(async () => 'saved')
    expect(work.active).toBe(true)
    expect(await saved).toBe('saved')
    expect(work.active).toBe(false)
    const reason = new Error('refused')
    await expect(wholeSave(() => Promise.reject(reason))).rejects.toBe(reason)
    expect(work.active).toBe(false)
  })

  it('ends only its own work on unmount, and starts none afterwards', () => {
    const { wrapper, wholeSave, work } = screen()
    const other = work.begin()
    void wholeSave(never)
    wrapper.unmount()
    expect(work.active).toBe(true)
    work.end(other)
    expect(work.active).toBe(false)
    void wholeSave(never) // For example "Retry photo", pressed after leaving the screen.
    expect(work.active).toBe(false)
  })
})
