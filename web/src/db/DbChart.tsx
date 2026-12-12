// Charts of the database app. Four forms, each chosen by the job the data does:
//   Bars     one measure across categories (ranked rows, or columns for an ordered scale)   one hue
//   Stacked  a count split into at most four named parts                                    fixed hue per part
//   Heat     a count on a grid of two scales                                                one hue, light to dark
//   Line     one measure over time                                                          one hue
// Colours come from the shared tokens through useChartTheme() (data colours are the series slots, blue first, never
// the brand accent); the charts follow the theme switch live and stand still when the person asked for less motion.
// Every chart sits in a ChartCard, which also holds the same numbers as a table.
import ReactECharts from 'echarts-for-react'
import { useMemo, type ReactNode } from 'react'
import { ChartFrame } from '../components'
import { useChartTheme, type ChartTheme } from '../hooks'
import { fmtValue, tickText, tip, tooltipBase } from './chartText'

const axisText = (t: ChartTheme) => ({ color: t.muted, fontSize: 12, fontFamily: t.fontFamily })
const hair = (color: string) => ({ lineStyle: { color, width: 1, type: 'solid' as const } })
const clip = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s)
/** Motion: a short grow-in, or none at all when the person asked for less motion. */
const motion = (t: ChartTheme) => ({ animation: t.animation, animationDuration: t.animation ? 300 : 0 })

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
  const t = useChartTheme()
  const rows = layout === 'rows'
  const top = Math.max(max ?? 0, ...data.map((d) => d.value), 0)
  // a row has room for its value however many rows there are; columns crowd sooner
  const labelled = rows ? data.length <= 60 : data.length <= 14
  const option = useMemo(() => {
    const cat = {
      type: 'category' as const, data: data.map((d) => d.label), inverse: rows,
      axisLine: hair(t.line), axisTick: { show: false },
      axisLabel: { ...axisText(t), color: t.text, width: rows ? 190 : 90, overflow: 'truncate' as const, interval: rows || data.length <= 16 ? 0 : ('auto' as const), hideOverlap: !rows },
    }
    const val = {
      type: 'value' as const, max: max ?? undefined, minInterval: data.every((d) => Number.isInteger(d.value)) ? 1 : undefined,
      axisLabel: { ...axisText(t), formatter: tickText(top) }, splitLine: hair(t.grid), axisLine: { show: false }, axisTick: { show: false },
    }
    return {
      ...motion(t),
      grid: { left: 8, right: rows ? 56 : 12, top: rows ? 6 : 24, bottom: 4, containLabel: true },
      tooltip: {
        ...tooltipBase(t), trigger: 'item' as const,
        formatter: (p: { dataIndex: number }) => tip(data[p.dataIndex].label, [{ name: measure, value: fmtValue(data[p.dataIndex].value) }]),
      },
      xAxis: rows ? val : cat,
      yAxis: rows ? cat : val,
      series: [{
        // a zero keeps its label and draws no bar (the 2px minimum is for small values, not for none)
        type: 'bar' as const, data: data.map((d) => (d.value === 0 ? { value: 0, itemStyle: { opacity: 0 } } : d.value)), barMaxWidth: rows ? 16 : 24, barMinHeight: 2,
        cursor: onPick ? 'pointer' : 'default',
        itemStyle: { color: t.series[0], borderRadius: rows ? [0, 4, 4, 0] : [4, 4, 0, 0] },
        emphasis: { itemStyle: { color: t.series[0], opacity: 0.8 } },
        label: { show: labelled, position: rows ? ('right' as const) : ('top' as const), color: t.text, fontSize: 12, formatter: (p: { value: number }) => fmtValue(p.value) },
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
  const t = useChartTheme()
  const option = useMemo(() => {
    // the n-th named part takes the n-th slot; a gray part takes none
    const colors = parts.map((p, i) => (p.rest ? t.rest : t.series[Math.min(parts.slice(0, i).filter((q) => !q.rest).length, t.series.length - 1)]))
    const totals = labels.map((_, i) => parts.reduce((a, p) => a + (p.values[i] ?? 0), 0))
    return {
      ...motion(t),
      grid: { left: 8, right: 56, top: 34, bottom: 4, containLabel: true },
      legend: {
        top: 0, left: 0, itemWidth: 12, itemHeight: 12, icon: 'roundRect', selectedMode: false,
        textStyle: { color: t.muted, fontSize: 12, fontFamily: t.fontFamily }, data: parts.map((p) => p.name),
      },
      tooltip: {
        ...tooltipBase(t), trigger: 'axis' as const, axisPointer: { type: 'shadow' as const, shadowStyle: { color: t.grid, opacity: 0.5 } },
        formatter: (ps: { dataIndex: number }[]) => {
          const i = ps[0]?.dataIndex ?? 0
          return tip(labels[i], [
            ...parts.map((p, k) => ({ name: p.name, value: fmtValue(p.values[i] ?? 0), color: colors[k] })),
            { name: `${measure} in all`, value: fmtValue(totals[i]) },
          ])
        },
      },
      xAxis: { type: 'value' as const, minInterval: 1, axisLabel: { ...axisText(t), formatter: tickText(Math.max(...totals, 0)) }, splitLine: hair(t.grid) },
      yAxis: {
        type: 'category' as const, data: labels, inverse: true, axisLine: hair(t.line), axisTick: { show: false },
        axisLabel: { ...axisText(t), color: t.text, width: 190, overflow: 'truncate' as const },
      },
      series: parts.map((p, k) => ({
        name: p.name, type: 'bar' as const, stack: 'all', data: p.values, barMaxWidth: 16, cursor: onPick ? 'pointer' : 'default',
        // a 1px edge in the surface colour on each part leaves a 2px gap between neighbours
        itemStyle: { color: colors[k], borderColor: t.surface, borderWidth: 1 },
        emphasis: { disabled: true },
        // the total, once, at the end of the bar
        label: k === parts.length - 1
          ? { show: labels.length <= 14, position: 'right' as const, color: t.text, fontSize: 12, formatter: (q: { dataIndex: number }) => fmtValue(totals[q.dataIndex]) }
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
/** Cells with their number printed inside, while the grid is small enough to read them. */
const HEAT_LABEL_MAX = 160

/** A count on a grid of two scales. One hue: the more, the further from the surface. Empty cells stay empty. */
export function Heat({ xLabels, yLabels, value, measure, xName, onPick }: {
  xLabels: string[]
  yLabels: string[]
  value: (x: number, y: number) => number
  measure: string
  xName?: string
  onPick?: (x: number, y: number) => void
}) {
  const t = useChartTheme()
  const option = useMemo(() => {
    const raw: [number, number, number][] = []
    let top = 0
    yLabels.forEach((_, y) => xLabels.forEach((__, x) => {
      const v = value(x, y)
      if (v > 0) { raw.push([x, y, v]); top = Math.max(top, v) }
    }))
    const max = Math.max(top, 1)
    // the number in the cell contrasts with it: the ramp runs from the surface outwards in both themes, so the far
    // half takes the surface colour and the near half the text colour
    const cells = raw.map((c) => ({ value: c, label: { color: c[2] / max > 0.5 ? t.surface : t.text } }))
    return {
      ...motion(t),
      grid: { left: 8, right: 12, top: 8, bottom: 70, containLabel: true },
      tooltip: {
        ...tooltipBase(t), trigger: 'item' as const,
        formatter: (p: { value: [number, number, number] }) =>
          tip(`${yLabels[p.value[1]]} · ${xName ? `${xName} ` : ''}${xLabels[p.value[0]]}`, [{ name: measure, value: fmtValue(p.value[2]) }]),
      },
      xAxis: {
        type: 'category' as const, data: xLabels, name: xName, nameLocation: 'middle' as const, nameGap: 28, nameTextStyle: axisText(t),
        axisLine: { show: false }, axisTick: { show: false }, axisLabel: { ...axisText(t), color: t.text, interval: 0, hideOverlap: true }, splitArea: { show: false },
      },
      yAxis: {
        type: 'category' as const, data: yLabels, inverse: true, axisLine: { show: false }, axisTick: { show: false },
        axisLabel: { ...axisText(t), color: t.text, width: 170, overflow: 'truncate' as const },
      },
      visualMap: {
        type: 'continuous' as const, min: 0, max, calculable: false, orient: 'horizontal' as const, left: 'center', bottom: 0,
        itemWidth: 12, itemHeight: 180, text: [`${fmtValue(max)} ${measure}`, '0'], textGap: 8,
        textStyle: { ...axisText(t), fontSize: 13, color: t.text }, inRange: { color: t.ramp },
      },
      series: [{
        type: 'heatmap' as const, data: cells, cursor: onPick ? 'pointer' : 'default',
        label: {
          show: cells.length <= HEAT_LABEL_MAX, fontSize: 12, fontFamily: t.fontFamily,
          formatter: (p: { value: [number, number, number] }) => fmtValue(p.value[2]),
        },
        labelLayout: { hideOverlap: true },
        itemStyle: { borderColor: t.surface, borderWidth: 2, borderRadius: 4 },
        emphasis: { itemStyle: { borderColor: t.text, borderWidth: 1 } },
      }],
    }
  }, [xLabels, yLabels, value, t, measure, xName, onPick])
  return (
    <ReactECharts option={option} notMerge style={{ height: Math.max(180, yLabels.length * 38 + 110) }}
      onEvents={onPick ? { click: (p: { value: [number, number, number] }) => onPick(p.value[0], p.value[1]) } : undefined} />
  )
}

// ---------------------------------------------------------------- line
/** One measure over an ordered scale (time). The pointer finds the nearest position; the last point carries its value. */
export function Line({ data, measure, onPick }: { data: Datum[]; measure: string; onPick?: (index: number) => void }) {
  const t = useChartTheme()
  const option = useMemo(() => {
    const top = Math.max(...data.map((d) => d.value), 0)
    return {
      ...motion(t),
      grid: { left: 8, right: 44, top: 20, bottom: 4, containLabel: true },
      tooltip: {
        ...tooltipBase(t), trigger: 'axis' as const, axisPointer: { type: 'line' as const, lineStyle: { color: t.muted, width: 1, type: 'solid' as const } },
        formatter: (ps: { dataIndex: number }[]) => {
          const d = data[ps[0]?.dataIndex ?? 0]
          return tip(d.label, [{ name: measure, value: fmtValue(d.value), color: t.series[0] }])
        },
      },
      xAxis: {
        type: 'category' as const, data: data.map((d) => d.label), boundaryGap: false, axisLine: hair(t.line), axisTick: { show: false },
        axisLabel: { ...axisText(t), hideOverlap: true, formatter: (s: string) => clip(s, 14) },
      },
      yAxis: {
        type: 'value' as const, minInterval: data.every((d) => Number.isInteger(d.value)) ? 1 : undefined,
        axisLabel: { ...axisText(t), formatter: tickText(top) }, splitLine: hair(t.grid),
      },
      series: [{
        type: 'line' as const, data: data.map((d) => d.value), cursor: onPick ? 'pointer' : 'default',
        lineStyle: { color: t.series[0], width: 2, join: 'round' as const, cap: 'round' as const },
        symbol: 'circle', symbolSize: 8, showSymbol: data.length <= 40,
        itemStyle: { color: t.series[0], borderColor: t.surface, borderWidth: 2 },
        areaStyle: { color: t.series[0], opacity: 0.1 },
        endLabel: { show: true, color: t.text, fontSize: 12, formatter: (p: { value: number }) => fmtValue(p.value) },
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

/** The figures of a chart as a table: the first column names the row, the others are numbers. */
export function TwinTable({ table, caption }: { table: TableTwin; caption: string }) {
  return (
    <div className="table-wrap db-twin">
      <table className="table table--dense table--sticky">
        <caption className="sr-only">{caption}</caption>
        <thead><tr>{table.head.map((h, i) => <th key={i} scope="col" className={i ? 'num' : undefined}>{h}</th>)}</tr></thead>
        <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((c, k) => (k ? <td key={k} className="num">{c}</td> : <th key={k} scope="row">{c}</th>))}</tr>)}</tbody>
      </table>
    </div>
  )
}

/** A chart with its title, what it shows, and the same numbers as a table behind "Show as a table" (so no value
 *  depends on hovering). `summary` is the sentence read to people who cannot see the picture (the title by
 *  default); `tools` are the controls above the plot. */
export function ChartCard({ title, sub, summary, table, tools, children, wide, note, open }: {
  title: string
  sub?: ReactNode
  summary?: string
  table?: TableTwin
  tools?: ReactNode
  children: ReactNode
  wide?: boolean
  note?: ReactNode
  /** start with the table open */
  open?: boolean
}) {
  return (
    <section className={`card db-chart${wide ? ' is-wide' : ''}`} aria-label={title}>
      <header className="db-chart__head">
        <h3 className="db-chart__title">{title}</h3>
        {sub && <p className="db-chart__sub">{sub}</p>}
      </header>
      {tools && <div className="db-chart__tools">{tools}</div>}
      <ChartFrame summary={summary ?? title} note={note} tableOpen={open} tableClassName="db-chart__table"
        table={table && <TwinTable table={table} caption={title} />}>
        {children}
      </ChartFrame>
    </section>
  )
}

/** A single headline number with its label; `meter` (0 to 1) draws how far along it is. */
export function Tile({ label, value, sub, meter }: { label: string; value: string; sub?: ReactNode; meter?: number }) {
  const pct = meter === undefined ? 0 : Math.min(100, Math.max(0, meter * 100))
  return (
    <div className="card db-tile">
      <span className="stat__label">{label}</span>
      <span className="stat__value">{value}</span>
      {meter !== undefined && (
        <span className="db-meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)} aria-label={label}>
          <span style={{ inlineSize: `${pct}%` }} />
        </span>
      )}
      {sub && <span className="stat__note">{sub}</span>}
    </div>
  )
}
