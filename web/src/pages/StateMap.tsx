import * as echarts from 'echarts'
import ReactECharts from 'echarts-for-react'
import { useEffect, useMemo, useState } from 'react'
import { api, type Schemas } from '../api/client'
import { cssVar, fmt, PT_LABEL, useCatalogue, useScheme } from '../components/common'

type Metric = 'grid_ef' | 'bev_minus_alt' | 'p_bev_lower'
type Geo = { attribution: string; features: { properties: { code: string; name: string } }[] }

// Reference palette (dataviz palette.md): blue sequential ramp; blue <-> red diverging with a gray midpoint.
const SEQ_LIGHT = ['#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#2370cd', '#1757ac', '#0e3d7e']
const ORD_LIGHT = ['#84b9f3', '#519ced', '#2370cd', '#0f4a96']        // ordinal: lightest step >= 250 on light
const ORD_DARK = ['#1757ac', '#2370cd', '#519ced', '#b6d5f8']         // darkest step <= 600 on dark; high = most contrast
const DIV = { light: ['#1757ac', '#efefef', '#ec4647'], dark: ['#338ced', '#383838', '#eb6263'] }
// IPCC likelihood classes (A-I-01); >= 90 % is the PDF's policy-readout threshold
const P_CLASSES = [{ min: 0, max: 0.33, label: '< 33%: unlikely' }, { min: 0.33, max: 0.66, label: '33–66%' },
  { min: 0.66, max: 0.9, label: '66–90%: likely' }, { min: 0.9, max: 1.0001, label: '≥ 90%: very likely' }]

let registered: Geo | null = null

export default function StateMap() {
  const { vehicles, err: catErr } = useCatalogue()
  const scheme = useScheme()
  const [geo, setGeo] = useState<Geo | null>(registered)
  const [metric, setMetric] = useState<Metric>('p_bev_lower')
  const [year, setYear] = useState(2026)
  const [grid, setGrid] = useState<'slow' | 'planned' | 'accelerated'>('planned')
  const [alt, setAlt] = useState('compact-dzire-petrol')
  const [res, setRes] = useState<Schemas['MapResult'] | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    if (registered) return
    fetch('/geo/india_states.json').then((r) => r.json()).then((g: Geo) => {
      echarts.registerMap('india', g as unknown as Parameters<typeof echarts.registerMap>[1])
      registered = g
      setGeo(g)
    }).catch((e: Error) => setErr(`state boundaries: ${e.message}`))
  }, [])

  useEffect(() => {
    setLoading(true)
    api.map({ metric, year, alt_vehicle_id: metric === 'grid_ef' ? undefined : alt, scenario: { state: 'IN-MH', purchase_year: year, grid_scenario: grid } })
      .then((r) => { setRes(r); setErr(null) })
      .catch((e: Error) => setErr(e.message))
      .finally(() => setLoading(false))
  }, [metric, year, grid, alt])

  const names = useMemo(() => Object.fromEntries((geo?.features ?? []).map((f) => [f.properties.code, f.properties.name])), [geo])
  const alts = vehicles.filter((v) => v.powertrain !== 'BEV')
  const altName = vehicles.find((v) => v.id === alt)?.name ?? alt
  const vals = useMemo(() => (res?.values ?? []).map((v) => ({ state: v.state ?? '', value: v.value ?? NaN,
    p5: v.p5 ?? NaN, p95: v.p95 ?? NaN })), [res])
  const missing = Object.keys(names).filter((c) => !vals.some((v) => v.state === c))

  const option = useMemo(() => {
    if (!geo) return {}
    const dark = scheme === 'dark'
    const ink2 = cssVar('--text-secondary')
    const fmtV = (v: number) => (metric === 'p_bev_lower' ? `${fmt(v * 100, 0)}%` : metric === 'grid_ef' ? v.toFixed(2) : `${v > 0 ? '+' : ''}${fmt(v, 0)}`)
    const ext = Math.max(1, ...vals.map((v) => Math.abs(v.value)))
    const visualMap = metric === 'p_bev_lower'
      ? { type: 'piecewise', pieces: P_CLASSES.map((p, i) => ({ ...p, color: (dark ? ORD_DARK : ORD_LIGHT)[i] })) }
      : metric === 'grid_ef'
        ? { type: 'continuous', min: 0, max: Math.max(...vals.map((v) => v.value), 0.1), calculable: false,
            inRange: { color: dark ? [...SEQ_LIGHT].reverse() : SEQ_LIGHT }, text: ['high', 'low'], formatter: (v: number) => v.toFixed(2) }
        : { type: 'continuous', min: -ext, max: ext, inRange: { color: DIV[dark ? 'dark' : 'light'] },
            text: ['BEV higher', 'BEV lower'], formatter: (v: number) => `${v > 0 ? '+' : ''}${fmt(v, 0)}` }
    return {
      animation: false,
      tooltip: {
        trigger: 'item', backgroundColor: cssVar('--surface-1'), borderColor: cssVar('--border'), textStyle: { color: cssVar('--text-primary') },
        formatter: (p: { name: string; data?: { value: number; p5: number; p95: number } }) => {
          const nm = names[p.name] ?? p.name
          if (!p.data || Number.isNaN(p.data.value)) return `${nm}<br/><span style="color:${ink2}">no data (not in the CEA grid database)</span>`
          const band = metric === 'bev_minus_alt' ? `<br/><span style="color:${ink2}">90%: ${fmtV(p.data.p5)} to ${fmtV(p.data.p95)}</span>` : ''
          return `${nm}<br/><strong>${fmtV(p.data.value)}</strong> <span style="color:${ink2}">${res?.unit ?? ''}</span>${band}`
        },
      },
      visualMap: { ...visualMap, left: 8, bottom: 8, orient: 'vertical', textStyle: { color: ink2 }, itemWidth: 14 },
      series: [{
        type: 'map', map: 'india', nameProperty: 'code', roam: true, zoom: 1.1, aspectScale: 0.95,
        itemStyle: { areaColor: cssVar('--grid'), borderColor: cssVar('--surface-1'), borderWidth: 0.6 },
        emphasis: { label: { show: false }, itemStyle: { borderColor: cssVar('--text-primary'), borderWidth: 1.2 } },
        select: { disabled: true },
        data: vals.map((v) => ({ name: v.state, value: v.value, p5: v.p5, p95: v.p95 })),
      }],
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [geo, vals, metric, scheme, names])

  const title = metric === 'grid_ef' ? `Grid emission factor, ${year} (${grid} scenario)`
    : metric === 'p_bev_lower' ? `Probability that a BEV bought in ${year} beats the ${altName}`
      : `BEV minus ${altName}, bought in ${year}`
  const sorted = [...vals].sort((a, b) => b.value - a.value)

  return (
    <section className="viz-root">
      <h1>State map</h1>
      {catErr && <p className="err">API unreachable: {catErr}</p>}
      <div className="filters">
        <label>Show
          <select value={metric} onChange={(e) => setMetric(e.target.value as Metric)}>
            <option value="p_bev_lower">P(BEV lower over life)</option>
            <option value="bev_minus_alt">BEV minus alternative, g CO2e/km</option>
            <option value="grid_ef">Grid emission factor</option>
          </select>
        </label>
        <label>Alternative
          <select value={alt} disabled={metric === 'grid_ef'} onChange={(e) => setAlt(e.target.value)}>
            {alts.map((v) => <option key={v.id} value={v.id}>{v.name} ({PT_LABEL[v.powertrain] ?? v.powertrain})</option>)}
          </select>
        </label>
        <label>{metric === 'grid_ef' ? 'Year' : 'Purchase year'}
          <select value={year} onChange={(e) => setYear(Number(e.target.value))}>
            {[2025, 2026, 2027, 2028, 2029, 2030, 2031].map((y) => <option key={y}>{y}</option>)}
          </select>
        </label>
        <label>Grid scenario
          <fieldset>
            {(['slow', 'planned', 'accelerated'] as const).map((s) => (
              <label key={s}><input type="radio" name="mg" checked={grid === s} onChange={() => setGrid(s)} /> {s}</label>
            ))}
          </fieldset>
        </label>
      </div>
      {err && <p className="err">{err}</p>}
      <div className={`card${loading ? ' loading' : ''}`}>
        <h2>{title}</h2>
        <p className="sub">
          {metric === 'grid_ef' ? 'Consumption-based state factor, kg CO2/kWh at the state periphery (station CO2, before T&D losses)'
            : `${metric === 'p_bev_lower' ? 'Share of 1,000 paired Monte Carlo runs' : 'Median of paired Monte Carlo runs'} · home-night charging · 1,50,000 km over 15 years · ${grid} grid`}
          {missing.length > 0 && <> · grey = no data ({missing.map((c) => names[c]).join(', ')})</>}
        </p>
        {geo ? <ReactECharts option={option} style={{ height: 620 }} notMerge /> : <p className="muted">Loading boundaries…</p>}
        <p className="attrib">{geo?.attribution}. Boundaries are for display only.</p>
        <details className="table-view">
          <summary>Table view</summary>
          <table className="data">
            <thead><tr><th className="txt">State</th><th>{res?.unit}</th>{metric === 'bev_minus_alt' && <><th>p5</th><th>p95</th></>}</tr></thead>
            <tbody>
              {sorted.map((v) => (
                <tr key={v.state}>
                  <td className="txt">{names[v.state] ?? v.state}</td>
                  <td>{metric === 'p_bev_lower' ? `${fmt(v.value * 100, 0)}%` : fmt(v.value, metric === 'grid_ef' ? 3 : 1)}</td>
                  {metric === 'bev_minus_alt' && <><td>{fmt(v.p5, 1)}</td><td>{fmt(v.p95, 1)}</td></>}
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      </div>
    </section>
  )
}
