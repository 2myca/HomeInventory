import { describe, expect, it } from 'vitest'
import { durationText, unitText, wordQuantity, detailUnitText } from './unitText'
import { packingAmountText, packingItemText, quantityText, stockQuantityText, stockQuantitySuffix } from './packingQuantity'

describe('shared quantity and unit copy (§7)', () => {
  it.each([['500', 'g', '500g'], ['250', 'ml', '250ml'], ['250', 'mL', '250mL'],
    ['1.5', 'L', '1.5L'], ['30', 'cm', '30cm'], ['2', 'kg', '2kg'], ['20', '°C', '20°C'],
    ['25', 'MiB', '25MiB'], ['-1.2500', 'mm', '-1.2500mm']])('joins symbol %s %s exactly', (amount, unit, expected) => {
    expect(unitText(amount, unit)).toBe(expected)
  })
  it('spaces and inflects known words, without rewriting typed units', () => {
    expect(wordQuantity(1, 'cup', 'cups')).toBe('1 cup')
    expect(wordQuantity(5, 'cup', 'cups')).toBe('5 cups')
    expect(wordQuantity('1.000', 'pair', 'pairs')).toBe('1.000 pair')
    expect(wordQuantity('1.5', 'pair', 'pairs')).toBe('1.5 pairs')
    expect(wordQuantity(0, 'box', 'boxes')).toBe('0 boxes')
    expect(unitText('1.2500', 'Custom Units')).toBe('1.2500 Custom Units')
    expect(unitText('2', '#parts')).toBe('2 #parts')
    expect(unitText('1', 'cups')).toBe('1 cups') // a user-entered unit is not inflected
    expect(unitText('50', null)).toBe('50')
    expect(detailUnitText({ kind: 'number', value: '1.2500', unit: 'cm', display: '1.2500 cm' })).toBe('1.2500cm')
    expect(detailUnitText({ kind: 'number', value: '2', unit: 'scoops', display: '2 scoops' })).toBe('2 scoops')
    expect(detailUnitText({ kind: 'short_text', value: '1 cm', display: '1 cm' })).toBe('1 cm')
  })
  it.each([['days', 'day'], ['months', 'month'], ['years', 'year']] as const)('inflects %s durations', (unit, singular) => {
    expect(durationText(1, unit)).toBe('1 ' + singular)
    expect(durationText(2, unit)).toBe('2 ' + unit)
  })
  it('shares count order across legacy and canonical rows and packing labels', () => {
    for (const amount of [4, { amount: '4', unit: 'count' } as const]) {
      expect(packingAmountText(amount)).toBe('4')
      expect(quantityText(amount)).toBe('4')
      expect(stockQuantityText(amount)).toBe('×4')
      expect(packingItemText(amount, 'USB-C cable')).toBe('USB-C cable ×4')
    }
    expect(packingItemText(1, 'USB-C cable')).toBe('USB-C cable ×1')
    expect(stockQuantitySuffix({ amount: '9007199254740993', unit: 'count' }, true)).toBe('×9007199254740993')
  })
  it('puts measured amounts after the name and preserves exact decimals', () => {
    const amount = { amount: '500.000001', unit: 'g' } as const
    expect(quantityText(amount)).toBe('500.000001g')
    expect(packingAmountText(amount)).toBe('500.000001g')
    expect(stockQuantityText(amount)).toBe('500.000001g')
    expect(stockQuantitySuffix(amount)).toBe('· 500.000001g')
    expect(packingItemText(amount, 'Flour')).toBe('Flour · 500.000001g')
  })
})
