import { describe, expect, it } from 'vitest'
import { create } from 'qrcode'
import { labelCode, isLabelCode, qrGeometry } from './labelCode'

const record = { groupId: '018f0000-0000-7000-8000-000000000001', id: '018f0000-0000-7000-8000-000000000002' }
describe('stable BoxTrack label payload and geometry', () => {
  it('uses immutable scoped identifiers and distinct resource kinds', () => {
    const code = labelCode('container', record)
    expect(code).toBe(`boxtrack:v1:${record.groupId}:container:${record.id}`)
    const renamed = { ...record, name: 'New name', locationId: 'new location' }
    expect(labelCode('container', renamed)).toBe(code)
    expect(labelCode('location', record)).not.toBe(code)
    expect(labelCode('container', { ...record, groupId: record.id })).not.toBe(code)
    expect(isLabelCode(code)).toBe(true)
  })
  it('rejects noncanonical or external payloads', () => {
    const code = labelCode('container', record)
    for (const value of ['000123', 'https://legacy.invalid/?box=42', code.toUpperCase(),
      code + '\n', code.replace('v1', 'v2'), code.replace('-7000-', '-4000-'), code + ':extra']) {
      expect(isLabelCode(value)).toBe(false)
      expect(() => qrGeometry(value)).toThrow()
    }
  })
  it('renders every encoded module exactly once with a four-module quiet zone', () => {
    const code = labelCode('container', record)
    const { modules } = create(code, { errorCorrectionLevel: 'M' })
    const result = qrGeometry(code)
    expect(result.size).toBe(modules.size + 8)
    const actual = [...result.path.matchAll(/M(\d+) (\d+)h1v1h-1z/g)].map(match => [Number(match[1]), Number(match[2])])
    const expected = []
    for (let row = 0; row < modules.size; row++) {
      for (let col = 0; col < modules.size; col++) if (modules.get(row, col)) expected.push([col + 4, row + 4])
    }
    expect(actual).toEqual(expected)
    expect(actual.length).toBeGreaterThan(100)
  })
})
