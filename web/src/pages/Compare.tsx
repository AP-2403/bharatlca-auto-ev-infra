import ReactECharts from 'echarts-for-react'
import { useEffect, useMemo, useState } from 'react'
import { api, type Schemas } from '../api/client'
import { cssVar, fmt, PT_LABEL, PT_SLOT, useCatalogue, useScheme } from '../components/common'

type GridScenario = 'slow' | 'planned' | 'accelerated'
const SCEN: GridScenario[] = ['slow', 'planned', 'accelerated']

type CaseId = 'CS-A' | 'e-3W'
type Charging = NonNullable<Schemas['Scenario']['charging_profile']>
const CASES: Record<CaseId, { label: string; note: string }> = {
  'CS-A': { label: 'Compact cars (CS-A)', note: '' },
  'e-3W': {
    label: 'Three-wheelers (e-3W)',
    note: 'L5 e-3W (Mahindra Treo class) vs CNG auto-rickshaw: 8 years / 2.8 lakh km, one battery replacement, ITF on-road energy use. Bills of materials are scaled from the CS-A cars (no three-wheeler BOM is published), so production has poor pedigree (A-E3W-01..09).',
  },
}

export default function Compare() {
  const [caseId, setCaseId] = useState<CaseId>(() => (new URLSearchParams(window.location.search).get('case') === 'e-3W' ? 'e-3W' : 'CS-A'))
  const { vehicles, states, err: catErr } = useCatalogue(caseId)
  const scheme = useScheme()
  const [state, setState] = useState('IN-MH')
  const [year, setYear] = useState(2026)
  const [charging, setCharging] = useState<Charging>('home_night')
  const [shown, setShown] = useState<GridScenario>('planned')
  const [res, setRes] = useState<Schemas['CompareResult'] | null>(null)
  const [ins, setIns] = useState<Schemas['Insight'][] | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  // BEV first, so pairwise rows read "BEV vs ..."
  const alts = useMemo(() => [...vehicles].sort((a, b) => (a.powertrain === 'BEV' ? -1 : b.powertrain === 'BEV' ? 1 : 0)), [vehicles])
  const pt = useMemo(() => Object.fromEntries(vehicles.map((v) => [v.name, v.powertrain])), [vehicles])

  useEffect(() => {
    if (alts.length < 2) return
    setLoading(true)
    const body = {
      alternatives: alts.slice(0, 4).map((v) => ({ label: v.name, vehicle_id: v.id,
        scenario: { state, purchase_year: year, ...(v.powertrain === 'BEV' ? { charging_profile: charging } : {}) } })),
      grid_scenarios: SCEN,
    }
    api.compare(body)
      .then((r) => { setRes(r); setErr(null) })
      .catch((e: Error) => setErr(e.message))
      .finally(() => setLoading(false))
    setIns(null)
    api.insights(body).then(setIns).catch(() => setIns([]))
  }, [alts, state, year, charging])

  const curves = (res?.cumulative_curves ?? []).filter((c) => c.grid_scenario === shown)
  const rows = (res?.results ?? []).filter((r) => r.grid_scenario === shown)
  const pairs = (res?.pairwise ?? []).filter((p) => p.grid_scenario === shown)
  const bevName = alts.find((v) => v.powertrain === 'BEV')?.name

  const option = useMemo(() => {
    const ink2 = cssVar('--text-secondary')
    const surface = cssVar('--surface-1')
    return {
      animation: false,
      grid: { left: 8, right: 130, top: 40, bottom: 28, containLabel: true },
      legend: { top: 0, left: 0, icon: 'path://M0,0 L14,0 L14,2 L0,2 Z', itemWidth: 14, itemHeight: 2,
        textStyle: { color: ink2 }, data: curves.map((c) => c.label) },
      tooltip: {
        trigger: 'axis', axisPointer: { type: 'line', lineStyle: { color: cssVar('--axis'), width: 1 } },
        backgroundColor: surface, borderColor: cssVar('--border'), textStyle: { color: cssVar('--text-primary') },
        formatter: (all: { seriesName: string; value: [number, number]; color: string }[]) => {
          const ps = all.filter((p) => p.seriesName in pt)
          return `<span style="color:${ink2}">${fmt(ps[0]?.value[0] ?? 0)} km · median</span><br/>` +
          ps.map((p) => `<span class="key" style="display:inline-block;width:14px;height:2px;background:${p.color};vertical-align:middle;margin-right:6px"></span>` +
            `<strong>${fmt(p.value[1], 1)} t</strong> <span style="color:${ink2}">${PT_LABEL[pt[p.seriesName] ?? ''] ?? p.seriesName}</span>`).join('<br/>')
        },
      },
      xAxis: { type: 'value', name: 'km driven', nameLocation: 'middle', nameGap: 26, nameTextStyle: { color: ink2 },
        axisLabel: { color: ink2, formatter: (v: number) => `${v / 1000}k` }, splitLine: { show: false },
        axisLine: { lineStyle: { color: cssVar('--axis') } } },
      yAxis: { type: 'value', axisLabel: { color: ink2 }, splitLine: { lineStyle: { color: cssVar('--grid') } } },
      series: [...curves.map((c) => {
        // 90 % band: an invisible p5 line with the (p95 - p5) area stacked on it
        const lab = c.label ?? ''
        const color = cssVar(PT_SLOT[pt[lab] ?? ''] ?? '--series-1')
        const km = c.km ?? []
        return [
          { name: `${lab} p5`, type: 'line', stack: `band-${lab}`, silent: true, showSymbol: false, lineStyle: { opacity: 0 },
            tooltip: { show: false }, data: km.map((k, i) => [k, (c.p5?.[i] ?? 0) / 1000]) },
          { name: `${lab} 90%`, type: 'line', stack: `band-${lab}`, silent: true, showSymbol: false, lineStyle: { opacity: 0 },
            areaStyle: { color, opacity: 0.14 }, tooltip: { show: false },
            data: km.map((k, i) => [k, ((c.p95?.[i] ?? 0) - (c.p5?.[i] ?? 0)) / 1000]) },
        ]
      }).flat(), ...curves.map((c) => {
        const lab = c.label ?? ''
        const color = cssVar(PT_SLOT[pt[lab] ?? ''] ?? '--series-1')
        return {
          name: lab, type: 'line', showSymbol: false, smooth: false,
          lineStyle: { width: 2, color, cap: 'round', join: 'round' }, itemStyle: { color },
          endLabel: { show: true, color: cssVar('--text-primary'), distance: 16,
            formatter: () => PT_LABEL[pt[lab] ?? ''] ?? lab },
          // converging line ends: leader lines from the label to the line end, never nudged loose
          labelLayout: { moveOverlap: 'shiftY' },
          labelLine: { show: true, length2: 6, lineStyle: { color: cssVar('--axis'), width: 1 } },
          emphasis: { focus: 'series' },
          data: (c.km ?? []).map((k, i) => [k, (c.median?.[i] ?? 0) / 1000]),
        }
      })],
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [curves, pt, scheme])

  return (
    <section className="viz-root">
      <h1>Compare</h1>
      {catErr && <p className="err">API unreachable: {catErr}</p>}
      <div className="filters">
        <label>Case
          <select value={caseId} onChange={(e) => { setRes(null); setCaseId(e.target.value as CaseId) }}>
            {(Object.keys(CASES) as CaseId[]).map((c) => <option key={c} value={c}>{CASES[c].label}</option>)}
          </select>
        </label>
        <label>State
          <select value={state} onChange={(e) => setState(e.target.value)}>
            {states.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
          </select>
        </label>
        <label>Purchase year
          <select value={year} onChange={(e) => setYear(Number(e.target.value))}>
            {[2025, 2026, 2027, 2028, 2029, 2030].map((y) => <option key={y}>{y}</option>)}
          </select>
        </label>
        <label>BEV charging
          <select value={charging} onChange={(e) => setCharging(e.target.value as Charging)}>
            <option value="home_night">Home, night</option><option value="workplace_solar_noon">Workplace, solar noon</option>
            <option value="depot">Depot</option>
          </select>
        </label>
        <label>Grid scenario
          <fieldset>
            {SCEN.map((s) => (
              <label key={s}><input type="radio" name="gs" checked={shown === s} onChange={() => setShown(s)} /> {s}</label>
            ))}
          </fieldset>
        </label>
      </div>
      {CASES[caseId].note && <p className="sub">{CASES[caseId].note}</p>}
      {err && <p className="err">{err}</p>}
      {res && (
        <div className={loading ? 'loading' : ''}>
          <div className="card">
            <h2>In plain language</h2>
            <p className="sub">Generated from fixed rule templates (no AI); open a sentence to see the exact numbers behind it</p>
            {!ins && <p className="muted">Writing…</p>}
            <ul className="insights">
              {(ins ?? []).map((i, k) => (
                <li key={k}>
                  <details>
                    <summary>{i.text}</summary>
                    <div className="trace"><code>{i.rule_id}</code>
                      <pre>{JSON.stringify(i.inputs, (_, v) => (typeof v === 'number' ? Number(v.toPrecision(4)) : v), 2)}</pre>
                    </div>
                  </details>
                </li>
              ))}
            </ul>
          </div>
          <div className="card">
            <h2>Cumulative emissions over the vehicle's life</h2>
            <p className="sub">Production at 0 km, then use and maintenance year by year · t CO2e · {shown} grid scenario · line = median, shading = 90% interval</p>
            <ReactECharts option={option} style={{ height: 380 }} notMerge />
            <details className="table-view">
              <summary>Table view</summary>
              <table className="data">
                <thead><tr><th>Vehicle</th><th>g CO2e/km</th><th>90% interval</th><th>t CO2e, life</th><th>Production, t</th><th>Use, t</th></tr></thead>
                <tbody>
                  {rows.map((r) => {
                    const st = Object.fromEntries((r.result?.stages ?? []).map((s) => [s.stage, s.value.median]))
                    const prod = (st.materials ?? 0) + (st.components_battery ?? 0) + (st.assembly ?? 0) + (st.supply_chain_io ?? 0)
                    return (
                      <tr key={r.label}>
                        <td>{r.label}</td>
                        <td>{fmt((r.result?.total.median ?? 0) * 1000, 0)}</td>
                        <td>{fmt((r.result?.total.p5 ?? 0) * 1000, 0)}–{fmt((r.result?.total.p95 ?? 0) * 1000, 0)}</td>
                        <td>{fmt((r.result?.total.median ?? 0) * 150, 1)}</td>
                        <td>{fmt(prod * 150, 1)}</td>
                        <td>{fmt((st.use_energy ?? 0) * 150, 1)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </details>
          </div>
          <div className="card">
            <h2>{bevName ?? 'BEV'} against each alternative</h2>
            <p className="sub">Paired Monte Carlo runs (common random numbers) · break-even = km after which the BEV's cumulative emissions stay lower, over the runs where that happens</p>
            <table className="data">
              <thead><tr><th>Alternative</th><th>P(BEV lower over life)</th><th>Lower with ≥90% probability?</th><th>Break-even km, median</th><th>90% interval</th></tr></thead>
              <tbody>
                {pairs.filter((p) => p.a === bevName).map((p) => (
                  <tr key={p.b}>
                    <td>{p.b}</td>
                    <td>{fmt(p.p_a_lower * 100, 0)}%</td>
                    <td>{p.p_a_lower >= 0.9 ? 'yes' : 'no'}</td>
                    <td>{p.breakeven_km ? fmt(p.breakeven_km.median) : 'not within lifetime'}</td>
                    <td>{p.breakeven_km ? `${fmt(p.breakeven_km.p5)}–${fmt(p.breakeven_km.p95)}` : '–'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  )
}
