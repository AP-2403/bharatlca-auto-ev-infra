// Words and numbers of the database charts and the query results, built on lib/format.ts (the one place that formats
// numbers for people). Kept apart from DbChart.tsx so that file exports components only.
import type { ChartTheme } from '../hooks'
import { fmtCompact, fmtInt, fmtSig, MISSING, plain } from '../lib/format'

/** A measured value as text: whole numbers grouped (12,34,567), others to four significant figures (0.002818,
 *  1,253). Missing or not a number: an en dash. */
export function fmtValue(v: number | null | undefined): string {
  if (typeof v !== 'number' || !Number.isFinite(v)) return MISSING
  return Number.isInteger(v) ? fmtInt(v) : fmtSig(v, Math.abs(v) >= 1000 ? 6 : 4)
}

/** A number in a result table: as exact as the database sent it, up to six significant figures, grouped. The full
 *  value is the cell's tooltip. 1252.699999999999 -> "1,252.7". */
export function fmtCell(v: number): string {
  if (!Number.isFinite(v)) return String(v)
  return Number.isInteger(v) ? fmtInt(v) : fmtSig(v, 6)
}

/** Columns whose numbers are names, not amounts (ids, codes, years, versions): shown exactly as stored, ungrouped. */
const NAME_LIKE = /(^|_)(id|pk|code|year|yr|no|version|rank|seq)s?$/i
export const nameLike = (column: string) => NAME_LIKE.test(column)

/** Axis tick: grouped, and short (12.3K, 15L) once the axis runs past 10,000. */
export const tickText = (max: number) => (v: number) => (Math.abs(max) >= 10000 ? fmtCompact(v) : fmtValue(v))

/** A group key from /db/stats (or a value used as a label) as text. */
export function keyText(k: unknown): string {
  if (k === null || k === undefined || k === '') return 'No value'
  if (typeof k === 'boolean') return k ? 'Yes' : 'No'
  return plain(k)
}

/** A column name in plain words, for chart titles, axes and choices: "dqi_reliability" -> "Reliability",
 *  "state_code" -> "State code". The name itself stays visible where people type SQL. */
const NAMES: Record<string, string> = {
  dqi_reliability: 'Reliability score', dqi_completeness: 'Completeness score', dqi_temporal: 'Time score',
  dqi_geographic: 'Geography score', dqi_technological: 'Technology score',
  gapfill_level: 'Gap-fill level', state_code: 'State', tech_route: 'Technology or route', is_synthetic: 'Made-up test data',
  kerb_mass_kg: 'Kerb weight (kg)', mass_kg: 'Mass (kg)', battery_kwh: 'Battery (kWh)', ef_production: 'Per kWh generated',
  ef_consumption: 'Per kWh used', td_loss: 'Transmission losses', created_at: 'Created', updated_at: 'Updated', approved_at: 'Approved',
  _pk: 'Record', id: 'Id', pk: 'Record',
}
export function columnLabel(name: string): string {
  if (NAMES[name]) return NAMES[name]
  const words = name.replace(/_id$/, '').replace(/_/g, ' ').trim()
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : name
}

// ---------------------------------------------------------------- tooltips of the charts
type TipRow = { name: string; value: string; color?: string }

/** Tooltip content built as DOM nodes with textContent: labels come from the database and are never parsed as HTML. */
export function tip(title: string, rows: TipRow[]): HTMLElement {
  const box = document.createElement('div')
  box.className = 'chart-tip'
  if (title) {
    const h = document.createElement('div')
    h.className = 'chart-tip__title'
    h.textContent = title
    box.append(h)
  }
  for (const r of rows) {
    const line = document.createElement('div')
    line.className = 'chart-tip__row'
    if (r.color) {
      const key = document.createElement('span')
      key.className = 'chart-tip__key'
      key.style.background = r.color
      line.append(key)
    }
    const val = document.createElement('strong')
    val.textContent = r.value
    const name = document.createElement('span')
    name.textContent = r.name
    line.append(val, name)
    box.append(line)
  }
  return box
}

/** The tooltip frame of every chart: the surface, a hairline, the shared shadow and radius. */
export const tooltipBase = (t: ChartTheme) => ({
  ...t.tooltip, borderWidth: 1, padding: [8, 10],
  textStyle: { ...t.tooltip.textStyle, fontSize: 13, fontFamily: t.fontFamily },
  extraCssText: 'box-shadow: var(--shadow-pop); border-radius: var(--r-sm); max-width: 320px;',
  confine: true,
})
