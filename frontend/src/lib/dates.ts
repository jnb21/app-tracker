// Dates as the user reads them. The API sends calendar days as "2026-11-04" (no time zone, so
// they never shift) and moments as ISO timestamps.

const day = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' })
const dayWithYear = new Intl.DateTimeFormat(undefined, {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
})
const weekdayTime = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  month: 'short',
  day: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
})
const weekday = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  month: 'short',
  day: 'numeric',
})

/** "2026-11-04" → a local Date at midnight (new Date("2026-11-04") would be UTC). */
export function parseDay(value: string): Date {
  const [y, m, d] = value.split('-').map(Number)
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1)
}

export function formatDay(value: string | null | undefined, withYear = false): string {
  if (!value) return '—'
  const date = parseDay(value)
  return (withYear || date.getFullYear() !== new Date().getFullYear() ? dayWithYear : day).format(
    date,
  )
}

export function formatMoment(value: string): string {
  return weekdayTime.format(new Date(value))
}

export function formatWeekday(value: string): string {
  return weekday.format(parseDay(value))
}

/** Today as "YYYY-MM-DD" in the browser's time zone. */
export function todayIso(): string {
  const now = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

/** A datetime-local input's value ("2026-12-15T14:00") → an ISO timestamp with the offset. */
export function localInputToIso(value: string): string {
  return new Date(value).toISOString()
}

/** The browser's IANA time zone, e.g. America/Toronto (sent at sign-up). */
export function browserTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/Toronto'
}
