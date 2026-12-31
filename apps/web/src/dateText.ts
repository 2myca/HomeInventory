// Display only: never use this formatter for writes, sorting or date inputs.
const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const dayMs = 86_400_000
const pad = (value: number) => String(value).padStart(2, '0')

export interface DateLabels {
  absolute: string
  relative: string | null
}

// Compare calendar days, not elapsed 24-hour periods (including across DST).
function dayNumber(year: number, month: number, day: number) {
  return Date.UTC(year, month, day) / dayMs
}

export function dateLabels(value: string, now = new Date()): DateLabels {
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(value)
  const date = new Date(value)
  if (!Number.isFinite(date.getTime()) || (dateOnly && date.toISOString().slice(0, 10) !== value))
    return { absolute: value, relative: null }

  // ISO calendar dates are parsed at UTC midnight, but are not instants.
  const year = dateOnly ? date.getUTCFullYear() : date.getFullYear()
  const month = dateOnly ? date.getUTCMonth() : date.getMonth()
  const day = dateOnly ? date.getUTCDate() : date.getDate()
  const time = dateOnly ? '' : ', ' + pad(date.getHours()) + ':' + pad(date.getMinutes())
  const absolute = day + ' ' + months[month] + ' ' + year + time
  const age = dayNumber(now.getFullYear(), now.getMonth(), now.getDate()) - dayNumber(year, month, day)

  let relative: string | null = null
  if (dateOnly || date.getTime() <= now.getTime()) {
    if (age === 0) relative = 'Today' + time
    else if (age === 1) relative = 'Yesterday'
    else if (age > 1 && age < 7) relative = age + ' days ago'
  }
  return { absolute, relative }
}
