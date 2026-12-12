// The ONLY place that turns numbers, dates, units and sizes into text for people. Every screen imports from here, so
// the same count never looks different on two screens. Counts follow the person's number format (Settings >
// Appearance: 12,34,567 Indian or 1,234,567 international) and dates their time zone (settings/prefs.ts keeps both
// in force for the page). Anything missing is shown as an en dash.

import { displayTimeZone, numberLocale } from '../settings/prefs'

/** What stands in for a value that is not there. */
export const MISSING = '–'

const isNum = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x)

/** A whole number with grouping: 1234567 -> "12,34,567" or "1,234,567". */
export function fmtInt(n: number | null | undefined): string {
  return isNum(n) ? Math.round(n).toLocaleString(numberLocale(), { maximumFractionDigits: 0 }) : MISSING
}

/** A number with exactly `digits` decimals (0 by default), grouped. */
export function fmtNum(x: number | null | undefined, digits = 0): string {
  return isNum(x) ? x.toLocaleString(numberLocale(), { maximumFractionDigits: digits, minimumFractionDigits: digits }) : MISSING
}

/** A number to `sig` significant figures, for values whose size varies a lot (0.00123, 45.6, 12,300). */
export function fmtSig(x: number | null | undefined, sig = 3): string {
  return isNum(x) ? x.toLocaleString(numberLocale(), { maximumSignificantDigits: sig }) : MISSING
}

/** A short number for an axis tick, in the person's number format: 12,345 -> "12.3K", 15,00,000 -> "15L" (Indian)
 *  or "1.5M" (international). Three significant figures at most; numbers under 1,000 stay as they are. */
export function fmtCompact(x: number | null | undefined): string {
  return isNum(x) ? x.toLocaleString(numberLocale(), { notation: 'compact', maximumSignificantDigits: 3 }) : MISSING
}

/** A stored number in full: grouped, with every decimal it has (1234.5678 -> "1,234.5678"). Nothing is rounded
 *  away; a number so large or small that it is written with an exponent stays as written. */
export function fmtExact(x: number | null | undefined): string {
  if (!isNum(x)) return MISSING
  const raw = String(x)
  if (/e/i.test(raw)) return raw
  const dot = raw.indexOf('.')
  const digits = Math.min(dot < 0 ? 0 : raw.length - dot - 1, 20)
  return x.toLocaleString(numberLocale(), { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

/** A share between 0 and 1 as a percentage: 0.234 -> "23%". */
export function fmtPct(share: number | null | undefined, digits = 0): string {
  return isNum(share) ? `${fmtNum(share * 100, digits)}%` : MISSING
}

/** A value with its unit: fmtUnit(162, 'g CO2e/km') -> "162 g CO2e/km". The space never breaks across lines. */
export function fmtUnit(x: number | null | undefined, unit: string, digits = 0): string {
  return isNum(x) ? `${fmtNum(x, digits)} ${unit}` : MISSING
}

/** A low-high range in one unit: "147–176 g CO2e/km". */
export function fmtRange(lo: number | null | undefined, hi: number | null | undefined, unit = '', digits = 0): string {
  if (!isNum(lo) || !isNum(hi)) return MISSING
  return `${fmtNum(lo, digits)}–${fmtNum(hi, digits)}${unit ? ` ${unit}` : ''}`
}

/** Bytes as bytes, KB, MB, GB or TB. */
export function fmtBytes(n: number | null | undefined): string {
  if (!isNum(n)) return MISSING
  const units = ['bytes', 'KB', 'MB', 'GB', 'TB']
  let v = n, i = 0
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++ }
  return `${i === 0 ? fmtInt(v) : fmtNum(v, v >= 100 ? 0 : 1)} ${units[i]}`
}

// 24-hour clock, so a time never needs am or pm
const WHEN: Intl.DateTimeFormatOptions = { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }
const DAY: Intl.DateTimeFormatOptions = { year: 'numeric', month: 'short', day: 'numeric' }

function inZone(d: Date, opts: Intl.DateTimeFormatOptions, named: boolean): string {
  const zone = displayTimeZone()
  try {
    return d.toLocaleString('en-IN', zone ? { ...opts, timeZone: zone, ...(named ? { timeZoneName: 'short' as const } : {}) } : opts)
  } catch {
    return d.toLocaleString('en-IN', opts)          // a browser without that zone: this device's own
  }
}

/** A moment as date and time in the person's time zone: "12 Dec 2026, 14:05 IST" (24-hour; the zone is named when one was chosen in Settings). Text that is not a date is
 *  returned as it came. */
export function fmtWhen(iso: string | null | undefined): string {
  if (!iso) return MISSING
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : inZone(d, WHEN, true)
}

/** A moment as a date only: "12 Dec 2026". */
export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return MISSING
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : inZone(d, DAY, false)
}

/** A date bucket from /db/stats as text. The API rounds dates in India time and sends the bucket's start as
 *  "2026-04-01T00:00:00+05:30" (A-DB-06), so its calendar date is read from the text itself: parsing it as a
 *  moment would move it to the viewer's own time zone and could show the day before. */
export function bucketLabel(iso: string, bucket: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  if (!m) return iso
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])))
  const f = (o: Intl.DateTimeFormatOptions) => d.toLocaleDateString('en-IN', { timeZone: 'UTC', ...o })
  if (bucket === 'year') return f({ year: 'numeric' })
  if (bucket === 'quarter') return `Q${Math.floor(d.getUTCMonth() / 3) + 1} ${d.getUTCFullYear()}`
  if (bucket === 'month') return f({ month: 'short', year: 'numeric' })
  return `${bucket === 'week' ? 'week of ' : ''}${f({ day: 'numeric', month: 'short', year: 'numeric' })}`
}

/** Text of any value for a one-line cell or a title: objects as JSON, nothing as an en dash. */
export function plain(v: unknown): string {
  if (v === null || v === undefined) return MISSING
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

/** "1 row" / "12 rows": a count with its noun, plural when it should be. */
export function fmtCount(n: number | null | undefined, one: string, many = `${one}s`): string {
  return isNum(n) ? `${fmtInt(n)} ${Math.round(n) === 1 ? one : many}` : MISSING
}
