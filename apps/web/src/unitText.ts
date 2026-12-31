/** Display only: never parse, round, convert or rewrite a user's unit. */
const symbols = new Set(['mg', 'g', 'kg', 'ml', 'mL', 'L', 'mm', 'cm', 'm', 'km',
  'µg', 'μg', 'µL', 'μL', '°C', '°F', '°', '%', 'B', 'kB', 'KB', 'MB', 'GB', 'TB',
  'KiB', 'MiB', 'GiB', 'TiB', 'in', 'ft', 'oz', 'lb', 'lbs', 's', 'ms', 'h', '"', "'",
  '″', '′'])

/** Unknown/custom units are kept verbatim, with word spacing. */
export function unitText(amount: string | number, unit: string | null | undefined): string {
  return String(amount) + (unit ? (symbols.has(unit) ? '' : ' ') + unit : '')
}

export function wordQuantity(amount: string | number, singular: string, plural: string): string {
  return String(amount) + ' ' + (amount === 1 || (typeof amount === 'string' && /^1(?:\.0+)?$/.test(amount)) ? singular : plural)
}

const durationWords = { days: 'day', months: 'month', years: 'year' } as const
export function durationText(amount: number | null | undefined, unit: keyof typeof durationWords | null | undefined): string {
  return amount == null || !unit ? '' : wordQuantity(amount, durationWords[unit], unit)
}

/** Numeric detail values have an exact decimal string; other server-provided
 * displays (choices, text, dates) stay untouched. */
export function detailUnitText(detail: { kind: string; unit?: string | null; value: unknown; display: string }): string {
  return detail.kind === 'number' && typeof detail.value === 'string' && detail.unit
    ? unitText(detail.value, detail.unit) : detail.display
}
