// Words the Calculator's pages share: the options of the common pickers, in sentence case, one table each, so
// "Planned (NEP)" or "Home, night" reads the same on every page.
import type { SegmentedOption } from '../components'
import { fmtPct, MISSING } from '../lib/format'

export type GridScenario = 'slow' | 'planned' | 'accelerated'
export const GRID_SCENARIOS: GridScenario[] = ['slow', 'planned', 'accelerated']
export const GRID_LABEL: Record<GridScenario, string> = { slow: 'Slow', planned: 'Planned', accelerated: 'Accelerated' }
export const GRID_OPTIONS: SegmentedOption<GridScenario>[] = GRID_SCENARIOS.map((g) => ({ value: g, label: GRID_LABEL[g] }))
/** "the planned grid" in a sentence */
export const gridWords = (g: string) => `${(GRID_LABEL[g as GridScenario] ?? g).toLowerCase()} grid`

export type Charging = 'home_night' | 'workplace_solar_noon' | 'depot'
export const CHARGING_OPTIONS: { value: Charging; label: string }[] = [
  { value: 'home_night', label: 'At home, at night' },
  { value: 'workplace_solar_noon', label: 'At work, around noon (solar)' },
  { value: 'depot', label: 'At a depot' },
]

export const PURCHASE_YEARS = [2025, 2026, 2027, 2028, 2029, 2030]
export const yearOptions = (years: number[]) => years.map((y) => ({ value: String(y), label: String(y) }))

/** Statuses of a submission (Add data) in plain words, with the badge tone for each. */
export const SUBMISSION_STATUS: Record<string, { label: string; tone: 'neutral' | 'success' | 'warning' | 'danger' | 'info' }> = {
  submitted: { label: 'Submitted', tone: 'neutral' },
  checks_failed: { label: 'Checks failed', tone: 'danger' },
  checks_passed: { label: 'Waiting for review', tone: 'warning' },
  approved: { label: 'Approved, waiting for release', tone: 'info' },
  rejected: { label: 'Rejected', tone: 'danger' },
  released: { label: 'Released', tone: 'success' },
}

/** Statuses of a value read by the AI-assisted extraction (Review queue). */
export const REVIEW_STATUS: Record<string, { label: string; tone: 'neutral' | 'success' | 'warning' | 'danger' | 'info' }> = {
  pending: { label: 'Waiting for review', tone: 'warning' },
  approved: { label: 'Approved', tone: 'success' },
  rejected: { label: 'Rejected', tone: 'danger' },
  re_extract: { label: 'Needs another look', tone: 'info' },
}

/** Escape text placed inside a chart tooltip (they are HTML). */
export const esc = (s: unknown) => String(s ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)

const SUP: Record<string, string> = { '-': '⁻', 0: '⁰', 1: '¹', 2: '²', 3: '³', 4: '⁴', 5: '⁵', 6: '⁶', 7: '⁷', 8: '⁸', 9: '⁹' }
/** 10 to a power, written with superscripts: tenTo(-9) -> "10⁻⁹". */
export const tenTo = (k: number) => `10${String(k).split('').map((c) => SUP[c] ?? c).join('')}`

/** The power of a thousand that brings the largest of `xs` between 0.01 and 100,000 (0 when they already are). */
export function scaleOf(xs: number[]): number {
  const m = Math.max(0, ...xs.filter(Number.isFinite).map(Math.abs))
  if (!m || (m >= 0.01 && m < 1e5)) return 0
  return Math.floor(Math.log10(m) / 3) * 3
}

/** A small mass in the unit that reads best: 0.0042 kg -> [4.2, 'g']. */
export function massIn(kg: number): [number, string] {
  const a = Math.abs(kg)
  if (!a || a >= 1) return [kg, 'kg']
  if (a >= 1e-3) return [kg * 1e3, 'g']
  if (a >= 1e-6) return [kg * 1e6, 'mg']
  return [kg * 1e9, 'µg']
}

/** A share of paired runs; the ends are said as "more than 99%" rather than a false 100%. */
export const chance = (p: number | undefined | null) => (p == null ? MISSING : p > 0.99 ? 'More than 99%' : p < 0.01 ? 'Less than 1%' : fmtPct(p))
