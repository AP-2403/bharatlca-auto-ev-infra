// Charts of the database app. Four forms, each chosen by the job the data does:
//   Bars     one measure across categories (ranked rows, or columns for an ordered scale)   one hue
//   Stacked  a count split into at most four named parts                                    fixed hue per part
//   Heat     a count on a grid of two scales                                                one hue, light to dark
//   Line     one measure over time                                                          one hue
// Colours are tokens of db.css (the dataviz reference palette, checked on this app's light and dark surfaces).
// Every chart sits in a ChartCard, which also holds the same numbers as a table.
import ReactECharts from 'echarts-for-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { fmtInt } from './shared'

// ---------------------------------------------------------------- tokens
export type Tokens = {
  ink: string; muted: string; line: string; grid: string; surface: string
  /** categorical slots, in their fixed order */
  series: string[]
  /** the part that is context, not the subject */
  rest: string
  /** one hue, from "few" to "many" on this surface */
  ramp: string[]
}

const FALLBACK: Record<string, string> = {
  '--ink': '#17201b', '--muted': '#5d6962', '--line': '#dfe4e0', '--chart-grid': '#e7e7e7', '--surface': '#ffffff',
  '--series-1': '#257de0', '--series-2': '#f47230', '--series-3': '#00b894', '--series-4': '#f2a600', '--chart-rest': '#c2c8c4',
  '--ramp': '#cce3fd,#9dc8f7,#6aabf1,#338ced,#2370cd,#1757ac,#0e3d7e',
}

/** The chart colours of the current theme. Read again when the OS or the page switches between light and dark. */
export function useTokens(): Tokens {
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const bump = () => setTick((n) => n + 1)
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    mq.addEventListener('change', bump)
    const mo = new MutationObserver(bump)
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => { mq.removeEventListener('change', bump); mo.disconnect() }
  }, [])
  return useMemo(() => {
    const el = document.querySelector('.db-app') ?? document.body
    const css = getComputedStyle(el)
    const v = (name: string) => css.getPropertyValue(name).trim() || FALLBACK[name]
    return {
      ink: v('--ink'), muted: v('--muted'), line: v('--line'), grid: v('--chart-grid'), surface: v('--surface'),
      series: [v('--series-1'), v('--series-2'), v('--series-3'), v('--series-4')],
      rest: v('--chart-rest'),
      ramp: v('--ramp').split(',').map((s) => s.trim()),
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tick])
}

// ---------------------------------------------------------------- numbers
/** A measured value as text: whole numbers grouped, others to at most two decimals. */
export function fmtNum(v: number): string {
  if (!Number.isFinite(v)) return '–'
  if (Number.isInteger(v)) return fmtInt(v)
  const a = Math.abs(v)
  return v.toLocaleString('en-IN', { maximumFractionDigits: a >= 100 ? 1 : a >= 1 ? 2 : 4 })
}

const compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 })
/** Axis tick: in full under 10,000, compact above (one style per axis). */
const tick = (max: number) => (v: number) => (Math.abs(max) >= 10000 ? compact.format(v) : fmtNum(v))

/** Group key from /db/stats as text. */
export function keyText(k: unknown): string {
  if (k === null || k === undefined) return '(empty)'
  if (typeof k === 'boolean') return k ? 'yes' : 'no'
  if (typeof k === 'object') return JSON.stringify(k)
  return String(k)
}

// ---------------------------------------------------------------- tooltip
type TipRow = { name: string; value: string; color?: string }

/** Tooltip content built as DOM nodes with textContent: labels come from the database and are never parsed as HTML. */
function tip(title: string, rows: TipRow[]): HTMLElement {
  const box = document.createElement('div')
  box.className = 'db-tip'
  if (title) {
    const h = document.createElement('div')
    h.className = 'db-tip-title'
    h.textContent = title
    box.append(h)
  }
  for (const r of rows) {
    const line = document.createElement('div')
    line.className = 'db-tip-row'
    if (r.color) {
      const key = document.createElement('span')
      key.className = 'db-tip-key'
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

const tooltipBase = (t: Tokens) => ({
  backgroundColor: t.surface, borderColor: t.line, borderWidth: 1, padding: [8, 10],
  textStyle: { color: t.ink, fontSize: 13 }, extraCssText: 'box-shadow: 0 6px 20px rgba(0,0,0,.16); border-radius: 8px; max-width: 320px;',
  confine: true,
})

const axisText = (t: Tokens) => ({ color: t.muted, fontSize: 12 })
const hair = (color: string) => ({ lineStyle: { color, width: 1, type: 'solid' as const } })
const clip = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s)

// ---------------------------------------------------------------- bars
export type Datum = { label: string; value: number }

/** One measure across categories. `rows`: horizontal bars, good for names. `columns`: upright, for a short ordered scale. */
export function Bars({ data, layout = 'rows', measure, max, onPick, height }: {
  data: Datum[]
  layout?: 'rows' | 'columns'
  /** what the number is, for the tooltip ("records", "kg") */
  measure: string
  /** shared axis end, for small multiples that must compare */
  max?: number
  onPick?: (index: number) => void
  height?: number
}) {
  const t = useTokens()
  const rows = layout === 'rows'
  const top = Math.max(max ?? 0, ...data.map((d) => d.value), 0)
  // a row has room for its value however many rows there are; columns crowd sooner
  const labelled = rows ? data.length <= 60 : data.length <= 14
  const option = useMemo(() => {
    const cat = {
      type: 'category' as const, data: data.map((d) => d.label), inverse: rows,
      axisLine: hair(t.line), axisTick: { show: false },
      axisLabel: { ...axisText(t), color: t.ink, width: rows ? 190 : 90, overflow: 'truncate' as const, interval: rows || data.length <= 16 ? 0 : ('auto' as const), hideOverlap: !rows },
    }
    const val = {
      type: 'value' as const, max: max ?? undefined, minInterval: data.every((d) => Number.isInteger(d.value)) ? 1 : undefined,
      axisLabel: { ...axisText(t), formatter: tick(top) }, splitLine: hair(t.grid), axisLine: { show: false }, axisTick: { show: false },
    }
    return {
      animationDuration: 350,
      grid: { left: 8, right: rows ? 56 : 12, top: rows ? 6 : 24, bottom: 4, containLabel: true },
      tooltip: {
        ...tooltipBase(t), trigger: 'item' as const,
        formatter: (p: { dataIndex: number }) => tip(data[p.dataIndex].label, [{ name: measure, value: fmtNum(data[p.dataIndex].value) }]),
      },
      xAxis: rows ? val : cat,
      yAxis: rows ? cat : val,
      series: [{
        // a zero keeps its label and draws no bar (the 2px minimum is for small values, not for none)
        type: 'bar' as const, data: data.map((d) => (d.value === 0 ? { value: 0, itemStyle: { opacity: 0 } } : d.value)), barMaxWidth: rows ? 16 : 24, barMinHeight: 2,
        cursor: onPick ? 'pointer' : 'default',
        itemStyle: { color: t.series[0], borderRadius: rows ? [0, 4, 4, 0] : [4, 4, 0, 0] },
        emphasis: { itemStyle: { color: t.series[0], opacity: 0.8 } },
        label: { show: labelled, position: rows ? ('right' as const) : ('top' as const), color: t.ink, fontSize: 12, formatter: (p: { value: number }) => fmtNum(p.value) },
      }],
    }
  }, [data, rows, t, measure, max, top, labelled, onPick])
  const h = height ?? (rows ? Math.max(90, data.length * 28 + 34) : 260)
  return (
    <ReactECharts option={option} notMerge style={{ height: h }}
      onEvents={onPick ? { click: (p: { dataIndex: number }) => onPick(p.dataIndex) } : undefined} />
  )
}

// ---------------------------------------------------------------- stacked bars
export type Part = { name: string; values: number[]; /** context, drawn in gray */ rest?: boolean }

/** Counts split into named parts (at most four: more are folded into one by the caller). The colour belongs to the
 *  part, by its position in `parts`, so a part keeps its colour when another one is empty. */
export function Stacked({ labels, parts, measure, onPick }: {
  labels: string[]
  parts: Part[]
  measure: string
  onPick?: (label: number, part: number) => void
}) {
  const t = useTokens()
  const option = useMemo(() => {
    // the n-th named part takes the n-th slot; a gray part takes none
    const colors = parts.map((p, i) => (p.rest ? t.rest : t.series[Math.min(parts.slice(0, i).filter((q) => !q.rest).length, t.series.length - 1)]))
    const totals = labels.map((_, i) => parts.reduce((a, p) => a + (p.values[i] ?? 0), 0))
    return {
      animationDuration: 350,
      grid: { left: 8, right: 56, top: 34, bottom: 4, containLabel: true },
      legend: {
        top: 0, left: 0, itemWidth: 12, itemHeight: 12, icon: 'roundRect', selectedMode: false,
        textStyle: { color: t.muted, fontSize: 12 }, data: parts.map((p) => p.name),
      },
      tooltip: {
        ...tooltipBase(t), trigger: 'axis' as const, axisPointer: { type: 'shadow' as const, shadowStyle: { color: t.grid, opacity: 0.5 } },
        formatter: (ps: { dataIndex: number }[]) => {
          const i = ps[0]?.dataIndex ?? 0
          return tip(labels[i], [
            ...parts.map((p, k) => ({ name: p.name, value: fmtNum(p.values[i] ?? 0), color: colors[k] })),
            { name: `${measure} in all`, value: fmtNum(totals[i]) },
          ])
        },
      },
      xAxis: { type: 'value' as const, minInterval: 1, axisLabel: { ...axisText(t), formatter: tick(Math.max(...totals, 0)) }, splitLine: hair(t.grid) },
      yAxis: {
        type: 'category' as const, data: labels, inverse: true, axisLine: hair(t.line), axisTick: { show: false },
        axisLabel: { ...axisText(t), color: t.ink, width: 190, overflow: 'truncate' as const },
      },
      series: parts.map((p, k) => ({
        name: p.name, type: 'bar' as const, stack: 'all', data: p.values, barMaxWidth: 16, cursor: onPick ? 'pointer' : 'default',
        // a 1px edge in the surface colour on each part leaves a 2px gap between neighbours
        itemStyle: { color: colors[k], borderColor: t.surface, borderWidth: 1 },
        emphasis: { disabled: true },
        // the total, once, at the end of the bar
        label: k === parts.length - 1
          ? { show: labels.length <= 14, position: 'right' as const, color: t.ink, fontSize: 12, formatter: (q: { dataIndex: number }) => fmtNum(totals[q.dataIndex]) }
          : { show: false },
      })),
    }
  }, [labels, parts, t, measure, onPick])
  return (
    <ReactECharts option={option} notMerge style={{ height: Math.max(110, labels.length * 30 + 64) }}
      onEvents={onPick ? { click: (p: { dataIndex: number; seriesIndex: number }) => onPick(p.dataIndex, p.seriesIndex) } : undefined} />
  )
}

// ---------------------------------------------------------------- heat grid
/** A count on a grid of two scales. One hue: the more, the further from the surface. Empty cells stay empty. */
export function Heat({ xLabels, yLabels, value, measure, xName, onPick }: {
  xLabels: string[]
  yLabels: string[]
  value: (x: number, y: number) => number
  measure: string
  xName?: string
  onPick?: (x: number, y: number) => void
}) {
  const t = useTokens()
  const option = useMemo(() => {
    const cells: [number, number, number][] = []
    let top = 0
    yLabels.forEach((_, y) => xLabels.forEach((__, x) => {
      const v = value(x, y)
      if (v > 0) { cells.push([x, y, v]); top = Math.max(top, v) }
    }))
    return {
      animationDuration: 300,
      grid: { left: 8, right: 12, top: 8, bottom: 64, containLabel: true },
      tooltip: {
        ...tooltipBase(t), trigger: 'item' as const,
        formatter: (p: { value: [number, number, number] }) =>
          tip(`${yLabels[p.value[1]]} · ${xName ? `${xName} ` : ''}${xLabels[p.value[0]]}`, [{ name: measure, value: fmtNum(p.value[2]) }]),
      },
      xAxis: {
        type: 'category' as const, data: xLabels, name: xName, nameLocation: 'middle' as const, nameGap: 28, nameTextStyle: axisText(t),
        axisLine: { show: false }, axisTick: { show: false }, axisLabel: { ...axisText(t), color: t.ink, interval: 0, hideOverlap: true }, splitArea: { show: false },
      },
      yAxis: {
        type: 'category' as const, data: yLabels, inverse: true, axisLine: { show: false }, axisTick: { show: false },
        axisLabel: { ...axisText(t), color: t.ink, width: 170, overflow: 'truncate' as const },
      },
      visualMap: {
        type: 'continuous' as const, min: 0, max: Math.max(top, 1), calculable: false, orient: 'horizontal' as const, left: 'center', bottom: 0,
        itemWidth: 10, itemHeight: 140, text: [fmtNum(Math.max(top, 1)), '0'], textStyle: axisText(t), inRange: { color: t.ramp },
      },
      series: [{
        type: 'heatmap' as const, data: cells, cursor: onPick ? 'pointer' : 'default',
        itemStyle: { borderColor: t.surface, borderWidth: 2, borderRadius: 4 },
        emphasis: { itemStyle: { borderColor: t.ink, borderWidth: 1 } },
      }],
    }
  }, [xLabels, yLabels, value, t, measure, xName, onPick])
  return (
    <ReactECharts option={option} notMerge style={{ height: Math.max(170, yLabels.length * 38 + 100) }}
      onEvents={onPick ? { click: (p: { value: [number, number, number] }) => onPick(p.value[0], p.value[1]) } : undefined} />
  )
}

// ---------------------------------------------------------------- line
/** One measure over an ordered scale (time). The pointer finds the nearest position; the last point carries its value. */
export function Line({ data, measure, onPick }: { data: Datum[]; measure: string; onPick?: (index: number) => void }) {
  const t = useTokens()
  const option = useMemo(() => {
    const top = Math.max(...data.map((d) => d.value), 0)
    return {
      animationDuration: 350,
      grid: { left: 8, right: 44, top: 20, bottom: 4, containLabel: true },
      tooltip: {
        ...tooltipBase(t), trigger: 'axis' as const, axisPointer: { type: 'line' as const, lineStyle: { color: t.muted, width: 1, type: 'solid' as const } },
        formatter: (ps: { dataIndex: number }[]) => {
          const d = data[ps[0]?.dataIndex ?? 0]
          return tip(d.label, [{ name: measure, value: fmtNum(d.value), color: t.series[0] }])
        },
      },
      xAxis: {
        type: 'category' as const, data: data.map((d) => d.label), boundaryGap: false, axisLine: hair(t.line), axisTick: { show: false },
        axisLabel: { ...axisText(t), hideOverlap: true, formatter: (s: string) => clip(s, 14) },
      },
      yAxis: {
        type: 'value' as const, minInterval: data.every((d) => Number.isInteger(d.value)) ? 1 : undefined,
        axisLabel: { ...axisText(t), formatter: tick(top) }, splitLine: hair(t.grid),
      },
      series: [{
        type: 'line' as const, data: data.map((d) => d.value), cursor: onPick ? 'pointer' : 'default',
        lineStyle: { color: t.series[0], width: 2, join: 'round' as const, cap: 'round' as const },
        symbol: 'circle', symbolSize: 8, showSymbol: data.length <= 40,
        itemStyle: { color: t.series[0], borderColor: t.surface, borderWidth: 2 },
        areaStyle: { color: t.series[0], opacity: 0.1 },
        endLabel: { show: true, color: t.ink, fontSize: 12, formatter: (p: { value: number }) => fmtNum(p.value) },
        emphasis: { scale: 1.4 },
      }],
    }
  }, [data, t, measure, onPick])
  return (
    <ReactECharts option={option} notMerge style={{ height: 260 }}
      onEvents={onPick ? { click: (p: { dataIndex: number }) => onPick(p.dataIndex) } : undefined} />
  )
}

// ---------------------------------------------------------------- frame
export type TableTwin = { head: string[]; rows: ReactNode[][] }

/** A chart with its title, what it shows, and the same numbers as a table (so no value depends on hovering). */
export function ChartCard({ title, sub, table, children, wide, note, open }: {
  title: string
  sub?: ReactNode
  table?: TableTwin
  children: ReactNode
  wide?: boolean
  note?: ReactNode
  /** start with the table open */
  open?: boolean
}) {
  return (
    <section className={`db-chart${wide ? ' wide' : ''}`}>
      <header>
        <h3>{title}</h3>
        {sub && <p>{sub}</p>}
      </header>
      {children}
      {note && <p className="db-hint">{note}</p>}
      {table && (
        <details className="db-chart-table" open={open}>
          <summary>Table</summary>
          <div className="db-grid-wrap">
            <table className="db-grid plain">
              <thead><tr>{table.head.map((h, i) => <th key={i} className={i ? 'num' : undefined}>{h}</th>)}</tr></thead>
              <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((c, k) => <td key={k} className={k ? 'num' : undefined}>{c}</td>)}</tr>)}</tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  )
}

/** A single headline number. Proportional figures: columns of digits are for tables. */
export function Tile({ label, value, sub, meter }: { label: string; value: string; sub?: ReactNode; meter?: number }) {
  return (
    <div className="db-tile">
      <span className="label">{label}</span>
      <span className="value">{value}</span>
      {meter !== undefined && (
        <span className="db-meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(meter * 100)} aria-label={label}>
          <span style={{ width: `${Math.min(100, Math.max(0, meter * 100))}%` }} />
        </span>
      )}
      {sub && <span className="sub">{sub}</span>}
    </div>
  )
}
