import ReactECharts from 'echarts-for-react'
import { useEffect, useMemo, useState } from 'react'
import { api, type BomOverride, type ScenarioIn, type Schemas } from '../api/client'
import Builder from '../components/Builder'
import { cssVar, DQ, fmt, PT_LABEL, STAGE_LABEL, useCatalogue, useScheme } from '../components/common'

type Result = Schemas['AssessResult']

const COMP_LABEL: Record<string, string> = { 'battery-pack': 'Traction battery (pack + cells)' }

function SupplierFootprints({ vehicleId }: { vehicleId: string }) {
  const [rows, setRows] = useState<Schemas['ComponentFootprint'][] | null>(null)
  useEffect(() => { setRows(null); api.components(vehicleId).then(setRows).catch(() => setRows([])) }, [vehicleId])
  return (
    <div className="card">
      <h2>Supplier footprints, cradle to gate <span className="muted">(catalogue car)</span></h2>
      <p className="sub">Each component's materials and their processing (PDF §4.1), reference year 2026 · PCF summary downloads use
        PACT-style fields; they are summaries from open reference data, not verified PCFs ·{' '}
        <a href={api.pcfUrl(vehicleId)}>whole vehicle at the factory gate (JSON)</a></p>
      {!rows ? <p className="muted">Loading…</p> : (
        <table className="data">
          <thead><tr><th className="txt">Component</th><th>Mass, kg</th><th>kg CO2e</th><th>kg CO2e per kg</th>
            <th>Indian data</th><th className="txt">Data quality</th><th /></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.component}>
              <td>{COMP_LABEL[r.component] ?? (r.component[0].toUpperCase() + r.component.slice(1)).replace('-', ' ')}</td><td>{fmt(r.mass_kg, 1)}</td>
              <td>{fmt(r.kg_co2e, 0)}</td><td>{r.kg_co2e_per_kg != null ? fmt(r.kg_co2e_per_kg, 2) : '–'}</td>
              <td>{fmt((r.indian_data_share ?? 0) * 100, 0)}%</td><td className="txt"><DQ dq={r.dq} /></td>
              <td><a href={api.pcfUrl(vehicleId, r.component)}>PCF</a></td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </div>
  )
}

export default function Assess() {
  const { vehicles, states, err: catErr } = useCatalogue()
  const scheme = useScheme()
  const [vehicleId, setVehicleId] = useState('compact-tigor-bev')
  const [sc, setSc] = useState<ScenarioIn>({
    state: 'IN-MH', purchase_year: 2026, grid_scenario: 'planned', charging_profile: 'home_night',
    functional_unit: 'vehicle_km',
  })
  const [overrides, setOverrides] = useState<BomOverride[]>([])
  const [res, setRes] = useState<Result | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const isBev = vehicles.find((v) => v.id === vehicleId)?.powertrain === 'BEV'

  useEffect(() => {
    let current = true // only the latest request (vehicle, scenario, overrides) may update the page
    setLoading(true)
    api.assess({ vehicle_id: vehicleId, scenario: sc, ...(overrides.length ? { bom_overrides: overrides } : {}) })
      .then((r) => { if (current) { setRes(r); setErr(null) } })
      .catch((e: Error) => { if (current) setErr(e.message) })
      .finally(() => { if (current) setLoading(false) })
    return () => { current = false }
  }, [vehicleId, sc, overrides])

  // per km: show g CO2e/km (kg x 1000); per vehicle: tonnes
  const perKm = res?.total.unit === 'kg CO2e/km'
  const scale = perKm ? 1000 : 1 / 1000
  const unit = perKm ? 'g CO2e/km' : 't CO2e per vehicle'
  const stages = useMemo(() => (res?.stages ?? []).filter((s) => s.value.median !== 0), [res])

  const option = useMemo(() => {
    const ink2 = cssVar('--text-secondary')
    const names = stages.map((s) => STAGE_LABEL[s.stage] ?? s.stage)
    return {
      animation: false,
      grid: { left: 8, right: 24, top: 8, bottom: 24, containLabel: true },
      tooltip: {
        trigger: 'item',
        formatter: (p: { name: string; value: number; dataIndex: number }) => {
          const v = stages[p.dataIndex]?.value
          const band = v && v.n > 1 ? ` <span style="color:${ink2}">(90%: ${fmt(v.p5 * scale, perKm ? 1 : 2)}–${fmt(v.p95 * scale, perKm ? 1 : 2)})</span>` : ''
          return `<strong>${fmt(p.value, perKm ? 1 : 2)}</strong> ${unit}${band}<br/><span style="color:${ink2}">${p.name}</span>`
        },
      },
      xAxis: {
        type: 'value', axisLabel: { color: ink2 }, splitLine: { lineStyle: { color: cssVar('--grid'), width: 1 } },
        axisLine: { show: true, lineStyle: { color: cssVar('--axis') } },
      },
      yAxis: { type: 'category', inverse: true, data: names, axisLabel: { color: cssVar('--text-primary') },
        axisTick: { show: false }, axisLine: { lineStyle: { color: cssVar('--axis') } } },
      series: [{
        type: 'bar', barMaxWidth: 20, data: stages.map((s) => s.value.median * scale),
        itemStyle: { color: cssVar('--series-1'), borderRadius: [0, 4, 4, 0] },
        emphasis: { itemStyle: { opacity: 0.85 } },
      }, {
        // 90 % interval whisker (p5-p95) over each bar
        type: 'custom', silent: true, z: 3,
        data: stages.map((s, i) => [s.value.p5 * scale, s.value.p95 * scale, i]),
        renderItem: (_: unknown, api: { value: (i: number) => number; coord: (v: number[]) => number[] }) => {
          const lo = api.coord([api.value(0), api.value(2)])
          const hi = api.coord([api.value(1), api.value(2)])
          const st = { stroke: cssVar('--text-primary'), lineWidth: 1.5 }
          return { type: 'group', children: [
            { type: 'line', shape: { x1: lo[0], y1: lo[1], x2: hi[0], y2: hi[1] }, style: st },
            { type: 'line', shape: { x1: lo[0], y1: lo[1] - 5, x2: lo[0], y2: lo[1] + 5 }, style: st },
            { type: 'line', shape: { x1: hi[0], y1: hi[1] - 5, x2: hi[0], y2: hi[1] + 5 }, style: st },
          ] }
        },
      }],
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stages, scale, unit, perKm, scheme])

  const hotspots = (res?.sankey?.links ?? []).filter((l) => l.target === 'production' && l.source !== 'production-other')
  const set = (k: keyof ScenarioIn, v: unknown) => setSc((s) => ({ ...s, [k]: v }))

  return (
    <section className="viz-root">
      <h1>Assess</h1>
      {catErr && <p className="err">API unreachable: {catErr}</p>}
      <div className="filters">
        <label>Vehicle
          <select value={vehicleId} onChange={(e) => { setVehicleId(e.target.value); setOverrides([]) }}>
            {vehicles.map((v) => <option key={v.id} value={v.id}>{v.name} ({PT_LABEL[v.powertrain] ?? v.powertrain})</option>)}
          </select>
        </label>
        <label>State
          <select value={sc.state} onChange={(e) => set('state', e.target.value)}>
            {states.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
          </select>
        </label>
        <label>Purchase year
          <select value={sc.purchase_year} onChange={(e) => set('purchase_year', Number(e.target.value))}>
            {[2025, 2026, 2027, 2028, 2029, 2030].map((y) => <option key={y}>{y}</option>)}
          </select>
        </label>
        <label>Grid scenario
          <select value={sc.grid_scenario} onChange={(e) => set('grid_scenario', e.target.value)}>
            <option value="slow">Slow</option><option value="planned">Planned (NEP)</option>
            <option value="accelerated">Accelerated</option>
          </select>
        </label>
        <label>Charging
          <select value={sc.charging_profile} disabled={!isBev} onChange={(e) => set('charging_profile', e.target.value)}>
            <option value="home_night">Home, night</option><option value="workplace_solar_noon">Workplace, solar noon</option>
            <option value="depot">Depot</option>
          </select>
        </label>
        <label>Per
          <select value={sc.functional_unit} onChange={(e) => set('functional_unit', e.target.value)}>
            <option value="vehicle_km">km</option><option value="vehicle">vehicle (lifetime)</option>
          </select>
        </label>
        <label title="N5: adds the services, machinery and other purchases a process LCA leaves out, priced from the Mumbai ex-showroom price with EXIOBASE India (spend-based, so it grows with price)">Truncated supply chain (N5)
          <select value={String(sc.io_closure ?? false)} onChange={(e) => set('io_closure', e.target.value === 'true')}>
            <option value="false">not included</option><option value="true">add (input-output)</option>
          </select>
        </label>
      </div>
      <Builder vehicleId={vehicleId} applied={overrides} built={overrides.length && res?.built_vehicle?.base_vehicle_id === vehicleId ? res.built_vehicle : null} onApply={setOverrides} />
      {err && <p className="err">{err}</p>}
      {res && (
        <div className={loading ? 'loading' : ''}>
          <div className="card">
            <h2>Life-cycle greenhouse gases{res.built_vehicle ? ' · built vehicle' : ''}</h2>
            <p className="sub">{fmt(sc.lifetime_km ?? 150000)} km over {sc.lifetime_years ?? 15} years · GWP100 (IPCC AR6) · median of {fmt(res.total.n)} Monte Carlo runs</p>
            <div className="hero">
              <span className="value">{fmt(res.total.median * scale, perKm ? 0 : 1)}</span>
              <span className="unit">{unit}</span>
              <DQ dq={res.total.dq} />
            </div>
            <div className="band">
              90% interval {fmt(res.total.p5 * scale, perKm ? 0 : 1)}–{fmt(res.total.p95 * scale, perKm ? 0 : 1)} {unit}
            </div>
            {res.ghg_split && (
              <p className="muted" title="PDF §4.1: fossil, biogenic and land-use GHGs reported separately (A-U-20)">
                of which fossil {fmt((res.ghg_split.fossil?.median ?? 0) * scale, perKm ? 0 : 1)} · biogenic methane{' '}
                {fmt((res.ghg_split.biogenic?.median ?? 0) * scale, perKm ? 1 : 1)} · land-use change{' '}
                {fmt((res.ghg_split.luc?.median ?? 0) * scale, perKm ? 1 : 1)} {unit}
              </p>
            )}
          </div>
          <div className="card">
            <h2>By life-cycle stage</h2>
            <p className="sub">{unit} · bar = median, whisker = 90% interval</p>
            <ReactECharts option={option} style={{ height: 40 + stages.length * 36 }} notMerge />
            <details className="table-view">
              <summary>Table view</summary>
              <table className="data">
                <thead><tr><th>Stage</th><th>{unit}, median</th><th>p5</th><th>p95</th><th>Share</th><th>Pedigree</th><th>Proxy share</th></tr></thead>
                <tbody>
                  {stages.map((s) => (
                    <tr key={s.stage}>
                      <td>{STAGE_LABEL[s.stage] ?? s.stage}</td>
                      <td>{fmt(s.value.median * scale, perKm ? 1 : 2)}</td>
                      <td>{fmt(s.value.p5 * scale, perKm ? 1 : 2)}</td>
                      <td>{fmt(s.value.p95 * scale, perKm ? 1 : 2)}</td>
                      <td>{fmt(((s.value.mean ?? s.value.median) / (res.total.mean ?? res.total.median)) * 100, 0)}%</td>
                      <td>{s.value.dq ? s.value.dq.mean_dqi.toFixed(1) : '–'}</td>
                      <td>{s.value.dq ? `${fmt(s.value.dq.proxy_share * 100)}%` : '–'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </div>
          {res.other_indicators && (() => {
            const rows = res.other_indicators.filter((o) => o.indicator !== 'inventory')
            const inv = res.other_indicators.find((o) => o.indicator === 'inventory')?.inventory ?? {}
            const cols = (rows[0]?.stages ?? []).map((x) => x.stage)
              .filter((st) => rows.some((o) => Math.abs(o.stages.find((x) => x.stage === st)?.value ?? 0) > 0))
            const sig = (x: number) => (x === 0 ? '0' : Math.abs(x) >= 1000 ? fmt(x, 0) : Math.abs(x) < 0.001 ? x.toExponential(2) : x.toPrecision(3))
            return (
              <div className="card">
                <h2>Other impacts (EF 3.1)</h2>
                <p className="sub">Particulate matter, acidification, water use and minerals and metals · deterministic, representative data
                  (Indian BRSR ratios, EXIOBASE, GREET, BS VI) · method and limits: <a href={api.url('/files/ef31_indicators.md')}>EF 3.1 indicators</a></p>
                <table className="data">
                  <thead><tr><th>Indicator</th><th>Unit</th><th>Total</th>{cols.map((c) => <th key={c}>{STAGE_LABEL[c] ?? c}</th>)}</tr></thead>
                  <tbody>
                    {rows.map((o) => (
                      <tr key={o.indicator}>
                        <td>{o.name}</td><td className="txt">{o.unit}</td><td><strong>{sig(o.total ?? 0)}</strong></td>
                        {cols.map((c) => <td key={c}>{sig(o.stages.find((x) => x.stage === c)?.value ?? 0)}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="muted">Inventory{perKm ? ' per km' : ''}: NOx {sig(inv.nox_kg ?? 0)} kg · SO2 {sig(inv.sox_kg ?? 0)} kg ·
                  PM2.5 {sig(inv.pm25_kg ?? 0)} kg · NH3 {sig(inv.nh3_kg ?? 0)} kg · water consumed {sig(inv.water_m3 ?? 0)} m³</p>
              </div>
            )
          })()}
          <div className="card">
            <h2>Production hotspots</h2>
            <p className="sub">Largest processes in vehicle production, {unit} · deterministic</p>
            <table className="data">
              <thead><tr><th>Process</th><th>{unit}</th></tr></thead>
              <tbody>
                {hotspots.map((h) => <tr key={h.source}><td>{h.source}</td><td>{fmt((h.value ?? 0) * scale, perKm ? 1 : 2)}</td></tr>)}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <SupplierFootprints vehicleId={vehicleId} />
    </section>
  )
}
