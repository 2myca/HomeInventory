/** Exact entry/display conversion. Never coerce stock amounts to JS Number. */
import { unitText } from './unitText'
import type { components } from './generated/local-inventory-v2'

export type QuantityBasis = components['schemas']['CatalogueItem']['quantityUnit']
export type CanonicalQuantity = components['schemas']['CanonicalQuantity']
export type TotalQuantity = components['schemas']['TotalQuantity']
export type EntryUnit = 'count' | 'mg' | 'g' | 'kg' | 'mL' | 'L' | 'mm' | 'cm' | 'm'

export const entryUnits: Record<QuantityBasis, readonly EntryUnit[]> = {
  count: ['count'], g: ['mg', 'g', 'kg'], mL: ['mL', 'L'], mm: ['mm', 'cm', 'm'],
}
const SCALE = 1_000_000n
const MAX_COUNT = 2_147_483_647n
const MAX_MEASURE = 999_999_999_999_999_999n
const MAX_TOTAL = 10n ** 38n - 1n
const FACTOR: Record<EntryUnit, bigint> = {
  count: 1n, mg: 1_000n, g: SCALE, kg: 1_000_000_000n,
  mL: SCALE, L: 1_000_000_000n, mm: SCALE, cm: 10_000_000n, m: 1_000_000_000n,
}

function assertUnit(basis: QuantityBasis, unit: EntryUnit) {
  if (!Object.hasOwn(entryUnits, basis) || !entryUnits[basis].includes(unit))
    throw new RangeError('Unit must match catalogue basis.')
}

function parseDecimal(text: string, places: number, wholeDigits: number): bigint {
  // The full-string comparison rejects a trailing newline (unlike JS $).
  const match = /^(0|[1-9][0-9]*)(?:\.([0-9]+))?/.exec(text)
  if (!match || match[0] !== text || match[1]!.length > wholeDigits ||
      (match[2]?.length ?? 0) > places) throw new RangeError('Enter an exact nonnegative decimal quantity.')
  return BigInt(match[1]!) * 10n ** BigInt(places) + BigInt((match[2] ?? '').padEnd(places, '0') || '0')
}

function decimal(ticks: bigint, divisor: bigint, fixed = false): string {
  const whole = (ticks / divisor).toString()
  if (divisor === 1n) return whole
  const fraction = (ticks % divisor).toString().padStart(divisor.toString().length - 1, '0')
  const digits = fixed ? fraction : fraction.replace(/0+$/, '')
  return digits ? whole + '.' + digits : whole
}

function wireTicks(value: CanonicalQuantity | TotalQuantity, aggregate = false): bigint {
  assertUnit(value.unit, value.unit)
  const places = value.unit === 'count' ? 0 : 6
  const ticks = parseDecimal(value.amount, places, aggregate ? 32 : value.unit === 'count' ? 10 : 12)
  if (value.amount !== decimal(ticks, places === 0 ? 1n : SCALE, true))
    throw new RangeError('Invalid canonical quantity.')
  const max = aggregate ? (value.unit === 'count' ? 10n ** 32n - 1n : MAX_TOTAL)
    : value.unit === 'count' ? MAX_COUNT : MAX_MEASURE
  if (ticks > max) throw new RangeError('Quantity exceeds supported range.')
  return ticks
}

function asCanonical(ticks: bigint, basis: QuantityBasis): CanonicalQuantity {
  // Narrow the discriminated generated union without asserting a type.
  if (basis === 'count') return { amount: ticks.toString(), unit: 'count' }
  return { amount: decimal(ticks, SCALE, true), unit: basis }
}

export function parseQuantityEntry(text: string, basis: QuantityBasis, unit: EntryUnit,
  options: { allowZero?: boolean; max?: CanonicalQuantity } = {}): CanonicalQuantity {
  assertUnit(basis, unit)
  const count = basis === 'count'
  const scaled = parseDecimal(text, count ? 0 : 6, count ? 10 : 15)
  const product = scaled * FACTOR[unit]
  if (!count && product % SCALE !== 0n) throw new RangeError('Quantity loses canonical precision.')
  const ticks = count ? product : product / SCALE
  const bound = count ? MAX_COUNT : MAX_MEASURE
  if ((!options.allowZero && ticks === 0n) || ticks > bound)
    throw new RangeError('Quantity outside supported range.')
  if (options.max && (options.max.unit !== basis || ticks > wireTicks(options.max)))
    throw new RangeError('Quantity exceeds available stock or uses a different basis.')
  return asCanonical(ticks, basis)
}

export function formatQuantity(value: CanonicalQuantity | TotalQuantity, unit: EntryUnit = value.unit,
  aggregate = false): string {
  assertUnit(value.unit, unit)
  const amount = decimal(wireTicks(value, aggregate), FACTOR[unit])
  return unit === 'count' ? amount : unitText(amount, unit)
}

/** Changing entry units preserves the exact amount or rejects the switch.
 * Display may require more than six fractional digits; entry never rounds.
 */
export function convertQuantityEntry(text: string, basis: QuantityBasis, from: EntryUnit, to: EntryUnit,
  options: { allowZero?: boolean; max?: CanonicalQuantity } = {}): string {
  const value = parseQuantityEntry(text, basis, from, options)
  assertUnit(basis, to)
  const entry = decimal(wireTicks(value), FACTOR[to])
  parseQuantityEntry(entry, basis, to, options)
  return entry
}

export function compareQuantities(a: CanonicalQuantity, b: CanonicalQuantity): -1 | 0 | 1 {
  if (a.unit !== b.unit) throw new RangeError('Incompatible quantity basis.')
  const x = wireTicks(a), y = wireTicks(b)
  return x < y ? -1 : x > y ? 1 : 0
}

/** One displayed-unit step, never rounding/clamping the current draft. */
export function stepQuantityEntry(text: string, basis: QuantityBasis, unit: EntryUnit, direction: -1 | 1,
  options: { allowZero?: boolean; max?: CanonicalQuantity } = {}): string | null {
  try {
    const current = parseQuantityEntry(text, basis, unit, { ...options, allowZero: true })
    const next = wireTicks(current) + BigInt(direction) * FACTOR[unit]
    if (next < 0n) return null
    const entry = decimal(next, FACTOR[unit])
    parseQuantityEntry(entry, basis, unit, options)
    return entry
  } catch {
    return null
  }
}

/** Exact same-basis display total of several placements. Never a stock write. */
export function addQuantities(a: CanonicalQuantity | TotalQuantity, b: CanonicalQuantity | TotalQuantity): TotalQuantity {
  if (a.unit !== b.unit) throw new RangeError('Incompatible quantity basis.')
  const total = wireTicks(a, true) + wireTicks(b, true)
  if (a.unit === 'count') {
    if (total > 10n ** 32n - 1n) throw new RangeError('Quantity exceeds supported range.')
    return { amount: total.toString(), unit: 'count' }
  }
  if (total > MAX_TOTAL) throw new RangeError('Quantity exceeds supported range.')
  return { amount: decimal(total, SCALE, true), unit: a.unit }
}

/** Exact bounded subtraction for a confirmed same-basis stock debit. */
export function subtractQuantities(a: CanonicalQuantity, b: CanonicalQuantity): CanonicalQuantity {
  if (a.unit !== b.unit) throw new RangeError('Incompatible quantity basis.')
  const remaining = wireTicks(a) - wireTicks(b)
  if (remaining < 0n) throw new RangeError('Quantity exceeds available stock.')
  return asCanonical(remaining, a.unit)
}
