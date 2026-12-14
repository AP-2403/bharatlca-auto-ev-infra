// State map (/tools/map): one figure per Indian state on a map: the chance an electric car bought there ends its
// life lower than an alternative, the difference between the two, or the state's grid factor. Colours are the
// shared blue ramp (and blue to red around zero for the difference), read from the theme, with the legend beside
// the map and the same figures in a table.
import * as echarts from 'echarts'
import ReactECharts from 'echarts-for-react'
import { useMemo, useState } from 'react'
import { Card, ChartFrame, DataTable, ErrorNote, Field, Loading, PageShell, Segmented, Select } from '../components'
import { useLoad, useNarrow, type ChartTheme } from '../hooks'
import { fmtNum, fmtRange, MISSING } from '../lib/format'
import { calc, type MapIn } from '../tools/calc'
import { useCatalogue, vehicleLabel } from '../tools/catalogue'
import { base, muted, tooltip } from '../tools/chart'
import { CalcStatus, RefLine } from '../tools/parts'
import { useCalc } from '../tools/useCalc'
import { chance, esc, GRID_OPTIONS, gridWords, type GridScenario } from '../tools/words'

type Metric = MapIn['metric']
type Geo = { attribution: string; features: { properties: { code: string; name: string } }[] }
type Val = { state: string; value: number; p5: number; p95: number }

const METRICS: { value: Metric; label: string }[] = [
  { value: 'p_bev_lower', label: 'Chance an electric car is lower' },
  { value: 'bev_minus_alt', label: 'Difference against the alternative' },
  { value: 'grid_ef', label: 'Electricity grid factor' },
]
// IPCC likelihood words (A-I-01); 90% or more is the brief's threshold for a policy reading
const P_CLASSES = [{ min: 0, max: 0.33, label: 'Under 33%: unlikely' }, { min: 0.33, max: 0.66, label: '33–66%: as likely as not' },
  { min: 0.66, max: 0.9, label: '66–90%: likely' }, { min: 0.9, max: 1.0001, label: '90% or more: very likely' }]

// boundaries are registered with ECharts once per visit
let registered: Geo | null = null
async function boundaries(signal: AbortSignal): Promise<Geo> {
  if (registered) return registered
  const r = await fetch('/geo/india_states.json', { signal })
  if (!r.ok) throw new Error('The state boundaries could not be loaded.')
  const g = (await r.json()) as Geo
  echarts.registerMap('india', g as unknown as Parameters<typeof echarts.registerMap>[1])
  registered = g
  return g
}

function show(metric: Metric, v: number): string {
  if (!Number.isFinite(v)) return MISSING
  if (metric === 'p_bev_lower') return chance(v)
  if (metric === 'grid_ef') return fmtNum(v, 2)
  return `${v > 0 ? '+' : ''}${fmtNum(v)}`
}

function mapOption(t: ChartTheme, metric: Metric, vals: Val[], names: Record<string, string>, unit: string, narrow: boolean) {
  const ext = Math.max(1, ...vals.map((v) => Math.abs(v.value)).filter(Number.isFinite))
  // light to dark blue for more; the ramp is reversed in the dark theme, so "more" always has the most contrast
  const visualMap = metric === 'p_bev_lower'
    ? { type: 'piecewise', pieces: P_CLASSES.map((p, i) => ({ ...p, color: t.ramp[[2, 3, 4, 6][i]] })) }
    : metric === 'grid_ef'
      ? { type: 'continuous', min: 0, max: Math.max(...vals.map((v) => v.value).filter(Number.isFinite), 0.1), calculable: false,
          inRange: { color: t.ramp }, text: ['Higher', 'Lower'], formatter: (v: number) => fmtNum(v, 2) }
      : { type: 'continuous', min: -ext, max: ext, calculable: false, inRange: { color: [t.ramp[5], t.grid, t.danger] },
          text: ['Electric higher', 'Electric lower'], formatter: (v: number) => show(metric, v) }
  return {
    ...base(t),
    tooltip: {
      ...tooltip(t),
      formatter: (p: { name: string; data?: { value: number; p5: number; p95: number } }) => {
        const nm = esc(names[p.name] ?? p.name)
        if (!p.data || !Number.isFinite(p.data.value)) return `${nm}<br/>${muted(t, 'No data: not in the grid database')}`
        const band = metric === 'bev_minus_alt' ? `<br/>${muted(t, `9 runs in 10: ${show(metric, p.data.p5)} to ${show(metric, p.data.p95)}`)}` : ''
        return `${nm}<br/><strong>${show(metric, p.data.value)}</strong> ${metric === 'p_bev_lower' ? '' : muted(t, esc(unit))}${band}`
      },
    },
    // on a phone the legend goes under the map, so the map can use the full width
    visualMap: { ...visualMap, ...(narrow ? (metric === 'p_bev_lower' ? { left: 8, bottom: 0, orient: 'vertical' } : { left: 'center', bottom: 0, orient: 'horizontal' }) : { right: 8, top: 'middle', orient: 'vertical' }),
      textStyle: { color: t.muted }, itemWidth: 14 },
    series: [{
      type: 'map', map: 'india', nameProperty: 'code', roam: true, aspectScale: 0.95, left: 8, right: narrow ? 8 : 170, top: 8, bottom: narrow ? (metric === 'p_bev_lower' ? 112 : 56) : 8,
      itemStyle: { areaColor: t.grid, borderColor: t.surface, borderWidth: 0.6 },
      emphasis: { label: { show: false }, itemStyle: { borderColor: t.text, borderWidth: 1.2 } },
      select: { disabled: true },
      data: vals.map((v) => ({ name: v.state, value: v.value, p5: v.p5, p95: v.p95 })),
    }],
  }
}

export default function StateMap() {
  const narrow = useNarrow()
  const cat = useCatalogue()
  const geo = useLoad('india-boundaries', boundaries)
  const [metric, setMetric] = useState<Metric>('p_bev_lower')
  const [year, setYear] = useState(2026)
  const [grid, setGrid] = useState<GridScenario>('planned')
  const [alt, setAlt] = useState('compact-dzire-petrol')

  const body: MapIn = { metric, year, alt_vehicle_id: metric === 'grid_ef' ? undefined : alt, scenario: { state: 'IN-MH', purchase_year: year, grid_scenario: grid } }
  const q = useCalc(JSON.stringify(body), (signal) => calc.map(body, { signal }))
  // the last answer stays while a new one loads; one for another metric is not shown under this metric's title,
  // unit and scale (0.95 would read as "+1 g CO₂e/km"): the map waits empty, as on the first load
  const res = q.data?.metric === metric ? q.data : undefined

  const names = useMemo(() => Object.fromEntries((geo.data?.features ?? []).map((f) => [f.properties.code, f.properties.name])), [geo.data])
  const vehicles = cat.data?.vehicles ?? []
  const alts = vehicles.filter((v) => v.powertrain !== 'BEV')
  const altName = vehicles.find((v) => v.id === alt)?.name ?? 'alternative'
  const vals = useMemo<Val[]>(() => (res?.values ?? []).map((v) => ({ state: v.state ?? '', value: v.value ?? NaN, p5: v.p5 ?? NaN, p95: v.p95 ?? NaN })), [res])
  const missing = Object.keys(names).filter((c) => !vals.some((v) => v.state === c)).map((c) => names[c])
  const sorted = [...vals].sort((a, b) => b.value - a.value)
  const unit = res?.unit ?? ''

  const title = metric === 'grid_ef' ? `Grid emission factor in ${year}, ${gridWords(grid)}`
    : metric === 'p_bev_lower' ? `Chance an electric car bought in ${year} is lower than the ${altName}`
      : `Electric car minus the ${altName}, bought in ${year}`
  const intro = metric === 'grid_ef' ? 'kg CO₂ per kWh used in the state, before losses in the wires. Includes electricity bought from other states.'
    : `${metric === 'p_bev_lower' ? 'Share of 1,000 paired simulation runs' : 'g CO₂e/km, middle value of paired simulation runs'} · charging at home at night · 1,50,000 km over 15 years · ${gridWords(grid)}`

  return (
    <PageShell title="State map" intro="How the answer changes from state to state, because each state's electricity is different.">
      <Card flat className="calc-filters">
        <div className="calc-grid">
          <Field label="Show" className="calc-full">
            <Segmented label="Show" value={metric} onChange={setMetric} options={METRICS} />
          </Field>
          {metric !== 'grid_ef' && (
            <Field label="Alternative" className="calc-wide">
              {cat.error ? <ErrorNote error={cat.error} onRetry={cat.reload} title="The vehicles could not be loaded." />
                : <Select value={alt} onChange={setAlt} disabled={!cat.data}
                    options={alts.length ? alts.map((v) => ({ value: v.id, label: vehicleLabel(v) })) : [{ value: alt, label: 'Loading…' }]} />}
            </Field>
          )}
          <Field label={metric === 'grid_ef' ? 'Year' : 'Purchase year'}>
            <Select value={String(year)} onChange={(v) => setYear(Number(v))} options={[2025, 2026, 2027, 2028, 2029, 2030, 2031].map((y) => ({ value: String(y), label: String(y) }))} />
          </Field>
          <Field label="Grid scenario" className="calc-wide">
            <Segmented label="Grid scenario" value={grid} onChange={setGrid} options={GRID_OPTIONS} />
          </Field>
        </div>
      </Card>

      <CalcStatus q={q} />

      <Card title={title} intro={intro} className={q.stale ? 'is-stale' : undefined}>
        {geo.error ? <ErrorNote error={geo.error} onRetry={geo.reload} title="The map could not be drawn." text="The state boundaries did not load. Try again." />
          : !geo.data ? <Loading label="Loading the map" />
            : (
              <ChartFrame height={narrow ? 480 : 560}
                summary={sorted.length ? `${title}: highest in ${names[sorted[0].state] ?? sorted[0].state} (${show(metric, sorted[0].value)}), lowest in ${names[sorted[sorted.length - 1].state] ?? sorted[sorted.length - 1].state} (${show(metric, sorted[sorted.length - 1].value)}).` : title}
                table={<DataTable caption={title} plain rows={sorted} rowKey={(v) => v.state} columns={[
                  { key: 's', header: 'State', rowHeader: true, render: (v) => names[v.state] ?? v.state },
                  { key: 'v', header: metric === 'p_bev_lower' ? 'Chance' : unit, numeric: true, render: (v) => (metric === 'bev_minus_alt' ? show(metric, v.value) : metric === 'grid_ef' ? fmtNum(v.value, 3) : show(metric, v.value)) },
                  ...(metric === 'bev_minus_alt' ? [{ key: 'b', header: '9 runs in 10', numeric: true, nowrap: true, render: (v: Val) => fmtRange(v.p5, v.p95, '', 1) }] : []),
                ]} />}>
                {(t) => <ReactECharts option={mapOption(t, metric, vals, names, unit, narrow)} style={{ height: narrow ? 480 : 560 }} notMerge />}
              </ChartFrame>
            )}
        {res && missing.length > 0 && <p className="text-muted calc-note">Grey: no data for {missing.join(', ')}.</p>}
        <p className="text-muted calc-note">{geo.data?.attribution}. Boundaries are for display only.</p>
        <RefLine>likelihood words: assumption A-I-01</RefLine>
      </Card>
    </PageShell>
  )
}
