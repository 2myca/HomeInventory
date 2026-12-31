import { describe, expect, it } from 'vitest'
import { dateLabels } from './dateText'

const now = new Date(2027, 11, 29, 0, 15)
const local = (day: number, hour = 14, minute = 5) => new Date(2027, 11, day, hour, minute).toISOString()

describe('dateLabels', () => {
  it('preserves UTC calendar dates in the viewer timezone, including the last day of the month', () => {
    expect(dateLabels('2027-12-26', now)).toEqual({ absolute: '26 Dec 2027', relative: '3 days ago' })
    expect(dateLabels('2027-12-29', now)).toEqual({ absolute: '29 Dec 2027', relative: 'Today' })
    expect(dateLabels('2028-01-01', now)).toEqual({ absolute: '1 Jan 2028', relative: null })
  })

  it('formats timestamps in local time, with fixed English and 24-hour time', () => {
    expect(dateLabels(local(28), now)).toEqual({ absolute: '28 Dec 2027, 14:05', relative: 'Yesterday' })
    expect(dateLabels(local(29, 0, 5), now)).toEqual({ absolute: '29 Dec 2027, 00:05', relative: 'Today, 00:05' })
    expect(dateLabels(local(26), now)).toEqual({ absolute: '26 Dec 2027, 14:05', relative: '3 days ago' })
    // 20 minutes apart but different local calendar days.
    expect(dateLabels(local(28, 23, 55), now).relative).toBe('Yesterday')
  })

  it('limits relatives to today through six days ago, never future timestamps', () => {
    expect(dateLabels(local(23), now).relative).toBe('6 days ago')
    expect(dateLabels(local(22, 23, 59), now)).toEqual({ absolute: '22 Dec 2027, 23:59', relative: null })
    expect(dateLabels('2027-12-22', now).relative).toBeNull()
    expect(dateLabels(local(29, 1), now).relative).toBeNull()
  })

  it('uses calendar differences across daylight saving and year boundaries', () => {
    const spring = new Date(2027, 2, 15, 0, 5)
    expect(dateLabels(new Date(2027, 2, 14, 0, 10).toISOString(), spring).relative).toBe('Yesterday')
    expect(dateLabels('2026-12-31', new Date(2027, 0, 1)).relative).toBe('Yesterday')
  })
})
