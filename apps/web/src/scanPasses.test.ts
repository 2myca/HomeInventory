import { describe, expect, it } from 'vitest'
import { centreCrop, createPassPlanner } from './scanPasses'

describe('full-resolution centre crop', () => {
  it.each([
    ['landscape 720p', 1280, 720, { x: 256, y: 234, width: 768, height: 252 }],
    ['portrait phone', 720, 1280, { x: 144, y: 416, width: 432, height: 448 }],
    ['1080p', 1920, 1080, { x: 384, y: 351, width: 1152, height: 378 }],
  ])('takes the middle 60%% × 35%% of a %s frame', (_name, width, height, expected) => {
    expect(centreCrop(width, height)).toEqual(expected)
  })
  it('returns whole, centred, in-bounds pixels for every frame size', () => {
    for (let width = 1; width <= 90; width++) for (let height = 1; height <= 90; height++) {
      const crop = centreCrop(width, height)
      expect(Object.values(crop).every(Number.isInteger)).toBe(true)
      expect(Math.min(crop.x, crop.y)).toBeGreaterThanOrEqual(0)
      expect(Math.min(crop.width, crop.height)).toBeGreaterThanOrEqual(1)
      const right = width - crop.x - crop.width, below = height - crop.y - crop.height
      expect([0, 1]).toContain(right - crop.x)
      expect([0, 1]).toContain(below - crop.y)
    }
  })
})

describe('scan pass planning', () => {
  it('runs both passes on every frame while they fit the budget', () => {
    const planner = createPassPlanner(150)
    for (let frame = 0; frame < 3; frame++) {
      expect(planner.next()).toEqual(['overview', 'centre'])
      planner.record('overview', 100)
      planner.record('centre', 50)
    }
  })
  it('alternates single passes over budget and recovers when they are fast again', () => {
    const planner = createPassPlanner(150)
    planner.next()
    planner.record('overview', 120)
    planner.record('centre', 60)
    expect([planner.next(), planner.next(), planner.next()]).toEqual([['overview'], ['centre'], ['overview']])
    planner.record('overview', 40)
    expect(planner.next()).toEqual(['overview', 'centre'])
  })
  it('counts a slow overview even before the crop has run', () => {
    const planner = createPassPlanner(150)
    planner.next()
    planner.record('overview', 200)
    expect([planner.next(), planner.next()]).toEqual([['overview'], ['centre']])
  })
})
