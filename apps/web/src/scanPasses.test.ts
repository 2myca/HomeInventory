import { describe, expect, it } from 'vitest'
import { centreCrop, createConfirmation, createPassPlanner, type ScanPass } from './scanPasses'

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

describe('two matching readings', () => {
  const upc = '036000291452', ean = '5901234123457'
  type Step = [ScanPass, string[], { small?: string; at?: number }?]
  /** Feed readings 150 ms apart (or at a given time) and return what each accepts. */
  function run(steps: Step[]) {
    const confirm = createConfirmation()
    return steps.map(([pass, codes, { small = null, at } = {}], index) => {
      const started = at ?? index * 150
      return confirm(pass, { codes, tooSmall: small, shortSeen: false }, started, started + 20)
    })
  }
  const lastOf = (...steps: Step[]) => run(steps).at(-1)

  it.each<[string, Step[]]>([
    ['the overview twice', [['overview', [upc]], ['overview', [upc]]]],
    ['both passes of one frame', [['overview', [upc]], ['centre', [upc]]]],
    ['the crop twice, with an overview between that sees nothing', [['centre', [upc]], ['overview', []], ['centre', [upc]]]],
    ['the crop twice, with an overview between that sees it too small', [['centre', [upc]], ['overview', [], { small: upc }], ['centre', [upc]]]],
  ])('accept a code read by %s', (_name, steps) => {
    const results = run(steps)
    expect(results.at(-1)).toBe(upc)
    expect(results.slice(0, -1).every(result => result === null)).toBe(true)
  })
  it.each<[string, Step[]]>([
    ['a different code', [['centre', [ean]]]],
    ['a different code that is too small', [['overview', [], { small: ean }]]],
    ['several codes', [['overview', [upc, ean]]]],
    ['nothing from the same pass', [['overview', []], ['centre', []], ['overview', []]]],
  ])('start again after %s', (_name, between) => {
    expect(lastOf(['centre', [upc]], ...between, ['centre', [upc]])).toBeNull()
    expect(lastOf(['centre', [upc]], ...between, ['centre', [upc]], ['overview', []], ['centre', [upc]])).toBe(upc)
  })
  it('must arrive within about a second', () => {
    expect(lastOf(['overview', [upc], { at: 0 }], ['overview', [upc], { at: 1020 }])).toBe(upc)
    expect(lastOf(['overview', [upc], { at: 0 }], ['overview', [upc], { at: 1021 }])).toBeNull()
  })
  it('never count a reading that was refused as too small', () => {
    expect(lastOf(['overview', [], { small: upc }], ['overview', [], { small: upc }])).toBeNull()
    expect(lastOf(['overview', [], { small: upc }], ['overview', [upc]])).toBeNull()
  })
})

describe('high-resolution decode budget', () => {
  it('requests 1080p first, falls back once above the frame budget, and keeps 720p', async () => {
    const { cameraResolution, createResolutionFallback } = await import('./scanPasses')
    expect(cameraResolution(true)).toEqual({ width: { ideal: 1920 }, height: { ideal: 1080 } })
    expect(cameraResolution(false)).toEqual({ width: { ideal: 1280 }, height: { ideal: 720 } })
    const fallback = createResolutionFallback()
    expect(fallback(1920, 1080, 150)).toBe(false)
    expect(fallback(1280, 720, 200)).toBe(false)
    expect(fallback(1080, 1920, 151)).toBe(true)
    expect(fallback(1920, 1080, 200)).toBe(false)
  })
})
