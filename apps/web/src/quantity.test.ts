import { describe, expect, it } from 'vitest'
import { parseQuantityEntry, formatQuantity, convertQuantityEntry, compareQuantities,
  stepQuantityEntry, subtractQuantities, type CanonicalQuantity } from './quantity'

describe('exact candidate quantity arithmetic', () => {
  it('normalizes only approved same-basis units with no floating point', () => {
    expect(parseQuantityEntry('0.25', 'g', 'kg')).toEqual({ amount: '250.000000', unit: 'g' })
    expect(parseQuantityEntry('0.001', 'g', 'mg')).toEqual({ amount: '0.000001', unit: 'g' })
    expect(parseQuantityEntry('0.125001', 'mL', 'L')).toEqual({ amount: '125.001000', unit: 'mL' })
    expect(parseQuantityEntry('1.234567', 'mm', 'm')).toEqual({ amount: '1234.567000', unit: 'mm' })
    expect(parseQuantityEntry('1.2', 'mm', 'cm')).toEqual({ amount: '12.000000', unit: 'mm' })
    expect(parseQuantityEntry('2147483647', 'count', 'count')).toEqual({ amount: '2147483647', unit: 'count' })
  })
  it('rejects zero writes, overflow, extra precision, mismatched units and noncanonical syntax', () => {
    for (const text of ['0', '0.000000', '0.0000001', '1e3', '-1', '01', '1.', '1,2', '1\n', ' 1', 'Infinity', '1000000000000']) {
      expect(() => parseQuantityEntry(text, 'g', 'g')).toThrow(RangeError)
    }
    expect(() => parseQuantityEntry('0.000001', 'g', 'mg')).toThrow(RangeError)
    expect(() => parseQuantityEntry('1', 'g', 'L')).toThrow(RangeError)
    expect(() => parseQuantityEntry('2147483648', 'count', 'count')).toThrow(RangeError)
    expect(() => parseQuantityEntry('2.0', 'count', 'count')).toThrow(RangeError)
    expect(parseQuantityEntry('0', 'g', 'g', { allowZero: true })).toEqual({ amount: '0.000000', unit: 'g' })
    expect(parseQuantityEntry('999999999999.999999', 'g', 'g')).toEqual({ amount: '999999999999.999999', unit: 'g' })
  })
  it('shows full precision, even beyond JS safe integer range and row bounds', () => {
    const large: CanonicalQuantity = { amount: '999999999999.999999', unit: 'g' }
    expect(formatQuantity(large, 'kg')).toBe('999999999.999999999 kg')
    expect(formatQuantity({ amount: '9007199254740993', unit: 'count' }, 'count', true)).toBe('9007199254740993')
    expect(formatQuantity({ amount: '99999999999999999999999999999999.999999', unit: 'mL' }, 'mL', true))
      .toBe('99999999999999999999999999999999.999999 mL')
    expect(() => formatQuantity({ amount: '1.0', unit: 'g' })).toThrow(RangeError)
    expect(() => formatQuantity({ amount: '2147483648', unit: 'count' })).toThrow(RangeError)
  })
  it('preserves entry amount on unit changes or rejects unrepresentable edit precision', () => {
    expect(convertQuantityEntry('0.25', 'g', 'kg', 'g')).toBe('250')
    expect(convertQuantityEntry('250', 'g', 'g', 'kg')).toBe('0.25')
    expect(() => convertQuantityEntry('0.000001', 'g', 'g', 'kg')).toThrow(RangeError)
    expect(formatQuantity({ amount: '0.000001', unit: 'g' }, 'kg')).toBe('0.000000001 kg')
  })
  it('compares exact amounts and steps within explicit source bounds', () => {
    const max: CanonicalQuantity = { amount: '2.250001', unit: 'g' }
    expect(compareQuantities(max, { amount: '2.250000', unit: 'g' })).toBe(1)
    expect(() => compareQuantities(max, { amount: '2.250001', unit: 'mL' })).toThrow(RangeError)
    expect(stepQuantityEntry('1.250001', 'g', 'g', 1, { max })).toBe('2.250001')
    expect(stepQuantityEntry('2.250001', 'g', 'g', 1, { max })).toBeNull()
    expect(stepQuantityEntry('0.25', 'g', 'g', -1)).toBeNull()
    expect(stepQuantityEntry('1', 'count', 'count', -1)).toBeNull()
    expect(stepQuantityEntry('1', 'count', 'count', -1, { allowZero: true })).toBe('0')
    expect(stepQuantityEntry('bad', 'g', 'g', 1)).toBeNull()
  })
})

it('subtracts exact canonical amounts without rounding and rejects incompatible or excessive debits', () => {
  expect(subtractQuantities({ amount: '999999999999.999999', unit: 'g' }, { amount: '0.000001', unit: 'g' }))
    .toEqual({ amount: '999999999999.999998', unit: 'g' })
  expect(subtractQuantities({ amount: '1', unit: 'count' }, { amount: '1', unit: 'count' }))
    .toEqual({ amount: '0', unit: 'count' })
  expect(() => subtractQuantities({ amount: '1', unit: 'count' }, { amount: '2', unit: 'count' })).toThrow(RangeError)
  expect(() => subtractQuantities({ amount: '1.000000', unit: 'g' }, { amount: '1.000000', unit: 'mL' })).toThrow(RangeError)
})
