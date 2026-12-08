import ReactECharts from 'echarts-for-react'
import { useEffect, useMemo, useState } from 'react'
import { api, type ScenarioIn, type Schemas } from '../api/client'
import { cssVar, DQ, fmt, PT_LABEL, PT_SLOT, useCatalogue, useScheme } from '../components/common'

type Result = Schemas['AssessResult']
type Lever = { label: string; patch: Partial<ScenarioIn>; only?: string[] }

// PDF §4.3 "Key default assumptions (all adjustable)"; the API fills the rest.
const DEFAULTS: ScenarioIn = { state: 'IN-MH', purchase_year: 2026, grid_scenario: 'planned', grid_basis: 'consumption',
  charging_profile: 'home_night', lifetime_km: 150000, lifetime_years: 15, e20_feedstock: 'mix', include_luc: true,
  cng_source: 'mix', real_world_factor: null, cell_origin: 'imported_cells', eol_mode: 'cutoff', recycled_content: null }
const YEARS = [2025, 2026, 2027, 2028, 2029, 2030, 2031]          // 15-year life inside the grid horizon (FY 2045-46)
const GRID = ['slow', 'planned', 'accelerated'] as const
const DASH: Record<string, string> = { slow: 'dashed', planned: 'solid', accelerated: 'dotted' }
const LIQUID = ['petrol-E20', 'strong-hybrid']

// One-at-a-time levers around the current scenario (PDF §4.5 item 4 method sensitivities included).
const LEVERS: Lever[] = [
  { label: 'Grid: slow transition', patch: { grid_scenario: 'slow' } },
  { label: 'Grid: accelerated transition', patch: { grid_scenario: 'accelerated' } },
  { label: 'Grid factor: production-based', patch: { grid_basis: 'production' } },
  { label: 'Charging: workplace, solar noon', patch: { charging_profile: 'workplace_solar_noon' }, only: ['BEV'] },
  { label: 'Charging: depot', patch: { charging_profile: 'depot' }, only: ['BEV'] },
  { label: 'Purchase in 2030', patch: { purchase_year: 2030 } },
  { label: 'Lifetime 1,00,000 km', patch: { lifetime_km: 100000 } },
  { label: 'Lifetime 2,00,000 km', patch: { lifetime_km: 200000 } },
  { label: 'Ethanol from maize', patch: { e20_feedstock: 'maize' }, only: LIQUID },
  { label: 'Ethanol from molasses', patch: { e20_feedstock: 'molasses' }, only: LIQUID },
  { label: 'Ethanol without land-use change', patch: { include_luc: false }, only: LIQUID },
  { label: 'CNG from imported LNG', patch: { cng_source: 'lng' }, only: ['CNG'] },
  { label: 'Compressed biogas (CBG)', patch: { cng_source: 'cbg' }, only: ['CNG'] },
  { label: 'End of life: Circular Footprint Formula', patch: { eol_mode: 'cff' } },
  { label: 'Cells assembled in India', patch: { cell_origin: 'domestic_assembly_imported_materials' }, only: ['BEV'] },
  { label: 'Domestic cell chain (2030 grid)', patch: { cell_origin: 'domestic_2030' }, only: ['BEV'] },
  { label: 'Recycled content at least 50 %', patch: { recycled_content: 0.5 } },
]

const det = (vehicle_id: string, scenario: ScenarioIn) =>
  api.assess({ vehicle_id, scenario, uncertainty: false }).then((r) => r.total.median * 1000)

export default function Scenarios() {
  const { vehicles, states, err: catErr } = useCatalogue()
  const scheme = useScheme()
  const [vehicleId, setVehicleId] = useState('compact-tigor-bev')
  const [sc, setSc] = useState<ScenarioIn>(DEFAULTS)
  const [res, setRes] = useState<Result | null>(null)
  const [base, setBase] = useState<number | null>(null)
  const [traj, setTraj] = useState<Record<string, number[]> | null>(null)
  const [tornado, setTornado] = useState<{ label: string; delta: number }[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const pt = vehicles.find((v) => v.id === vehicleId)?.powertrain ?? 'BEV'
  const set = (k: keyof ScenarioIn, v: unknown) => setSc((s) => ({ ...s, [k]: v }))

  useEffect(() => {
    setErr(null)
    api.assess({ vehicle_id: vehicleId, scenario: sc }).then(setRes).catch((e: Error) => setErr(e.message))
  }, [vehicleId, sc])
  useEffect(() => {
    det(vehicleId, { ...DEFAULTS, state: sc.state }).then(setBase).catch(() => setBase(null))
  }, [vehicleId, sc.state])
  useEffect(() => {
    Promise.all(GRID.map((g) => Promise.all(YEARS.map((y) => det(vehicleId, { ...sc, grid_scenario: g, purchase_year: y })))))
      .then((rows) => setTraj(Object.fromEntries(GRID.map((g, i) => [g, rows[i]]))))
      .catch((e: Error) => setErr(e.message))
  }, [vehicleId, sc])
  useEffect(() => {
    const levers = LEVERS.filter((l) => !l.only || l.only.includes(pt))
      .filter((l) => Object.entries(l.patch).some(([k, v]) => sc[k as keyof ScenarioIn] !== v))
    Promise.all([det(vehicleId, sc), ...levers.map((l) => det(vehicleId, { ...sc, ...l.patch }))])
      .then(([b, ...xs]) => setTornado(levers.map((l, i) => ({ label: l.label, delta: xs[i] - b }))
        .sort((a, c) => Math.abs(c.delta) - Math.abs(a.delta))))
      .catch((e: Error) => setErr(e.message))
  }, [vehicleId, sc, pt])

  const color = cssVar(PT_SLOT[pt] ?? '--series-1')
  const trajOpt = useMemo(() => {
    const ink2 = cssVar('--text-secondary')
    return {
      animation: false,
      grid: { left: 8, right: 110, top: 16, bottom: 28, containLabel: true },
      tooltip: { trigger: 'axis', backgroundColor: cssVar('--surface-1'), borderColor: cssVar('--border'),
        textStyle: { color: cssVar('--text-primary') },
        formatter: (ps: { seriesName: string; value: number; axisValue: string }[]) =>
          `<span style="color:${ink2}">bought in ${ps[0]?.axisValue}</span><br/>` +
          ps.map((p) => `<strong>${fmt(p.value, 0)}</strong> g/km <span style="color:${ink2}">${p.seriesName} grid</span>`).join('<br/>') },
      xAxis: { type: 'category', data: YEARS.map(String), name: 'purchase year', nameLocation: 'middle', nameGap: 26,
        nameTextStyle: { color: ink2 }, axisLabel: { color: ink2 }, axisLine: { lineStyle: { color: cssVar('--axis') } } },
      yAxis: { type: 'value', scale: true, axisLabel: { color: ink2 }, splitLine: { lineStyle: { color: cssVar('--grid') } } },
      series: GRID.map((g) => ({
        name: g, type: 'line', data: traj?.[g] ?? [], lineStyle: { width: 2, color, type: DASH[g] }, itemStyle: { color },
        symbol: 'circle', symbolSize: (_: number, p: { dataIndex: number }) =>
          (YEARS[p.dataIndex] === sc.purchase_year && g === sc.grid_scenario ? 10 : 0),
        endLabel: { show: true, color: cssVar('--text-primary'), formatter: `${g} grid`, distance: 8 },
        labelLayout: { moveOverlap: 'shiftY' },
      })),
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [traj, color, scheme, sc.purchase_year, sc.grid_scenario])

  const tornadoOpt = useMemo(() => {
    const ink2 = cssVar('--text-secondary')
    const rows = tornado ?? []
    return {
      animation: false,
      grid: { left: 8, right: 48, top: 4, bottom: 24, containLabel: true },
      tooltip: { trigger: 'item', formatter: (p: { name: string; value: number }) =>
        `<strong>${p.value > 0 ? '+' : ''}${fmt(p.value, 1)}</strong> g CO2e/km<br/><span style="color:${ink2}">${p.name}</span>` },
      xAxis: { type: 'value', axisLabel: { color: ink2, formatter: (v: number) => `${v > 0 ? '+' : ''}${v}` },
        splitLine: { lineStyle: { color: cssVar('--grid') } } },
      yAxis: { type: 'category', inverse: true, data: rows.map((r) => r.label), axisTick: { show: false },
        axisLabel: { color: cssVar('--text-primary') }, axisLine: { onZero: true, lineStyle: { color: cssVar('--axis') } } },
      series: [{ type: 'bar', barMaxWidth: 16, data: rows.map((r) => ({ value: r.delta,
        itemStyle: { color, borderRadius: r.delta >= 0 ? [0, 4, 4, 0] : [4, 0, 0, 4] },
        label: { position: r.delta >= 0 ? 'right' : 'left' } })),     // label at the bar's outer end
        label: { show: true, color: ink2,
          formatter: (p: { value: number }) => `${p.value > 0 ? '+' : ''}${fmt(p.value, 1)}` } }],
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tornado, color, scheme])

  const now = res ? res.total.median * 1000 : null
  const changed = Object.entries(sc).filter(([k, v]) => k !== 'state' && DEFAULTS[k as keyof ScenarioIn] !== v)

  return (
    <section className="viz-root">
      <h1>Scenarios</h1>
      {catErr && <p className="err">API unreachable: {catErr}</p>}
      <div className="filters">
        <label>Vehicle
          <select value={vehicleId} onChange={(e) => setVehicleId(e.target.value)}>
            {vehicles.map((v) => <option key={v.id} value={v.id}>{v.name} ({PT_LABEL[v.powertrain] ?? v.powertrain})</option>)}
          </select>
        </label>
        <label>State
          <select value={sc.state} onChange={(e) => set('state', e.target.value)}>
            {states.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
          </select>
        </label>
        <label>Purchase year: {sc.purchase_year}
          <input type="range" min={YEARS[0]} max={YEARS[YEARS.length - 1]} value={sc.purchase_year}
            onChange={(e) => set('purchase_year', Number(e.target.value))} />
        </label>
        <label>Grid scenario
          <select value={sc.grid_scenario} onChange={(e) => set('grid_scenario', e.target.value)}>
            <option value="slow">Slow</option><option value="planned">Planned (NEP)</option><option value="accelerated">Accelerated</option>
          </select>
        </label>
        <label>Grid factor basis
          <select value={sc.grid_basis} onChange={(e) => set('grid_basis', e.target.value)}>
            <option value="consumption">Consumption (default)</option><option value="production">Production</option>
          </select>
        </label>
        <label>Charging time
          <select value={sc.charging_profile} disabled={pt !== 'BEV'} onChange={(e) => set('charging_profile', e.target.value)}>
            <option value="home_night">Home, night</option><option value="workplace_solar_noon">Workplace, solar noon</option>
            <option value="depot">Depot</option>
          </select>
        </label>
        <label>Lifetime: {fmt(sc.lifetime_km ?? 150000)} km
          <input type="range" min={80000} max={250000} step={10000} value={sc.lifetime_km ?? 150000}
            onChange={(e) => set('lifetime_km', Number(e.target.value))} />
        </label>
        <label>Real-world factor: {sc.real_world_factor ? sc.real_world_factor.toFixed(2) : 'ICCT default'}
          <input type="range" min={0.95} max={1.6} step={0.01} value={sc.real_world_factor ?? 0.95}
            onChange={(e) => set('real_world_factor', Number(e.target.value) < 1 ? null : Number(e.target.value))} />
        </label>
        <label>Ethanol feedstock
          <select value={sc.e20_feedstock} disabled={!LIQUID.includes(pt)} onChange={(e) => set('e20_feedstock', e.target.value)}>
            <option value="mix">PPAC mix (default)</option><option value="maize">Maize</option><option value="fci_rice">FCI rice</option>
            <option value="cane_juice">Cane juice</option><option value="molasses">Molasses</option>
          </select>
        </label>
        <label>Land-use change
          <select value={String(sc.include_luc)} disabled={!LIQUID.includes(pt)} onChange={(e) => set('include_luc', e.target.value === 'true')}>
            <option value="true">Included</option><option value="false">Excluded</option>
          </select>
        </label>
        <label>CNG source
          <select value={sc.cng_source} disabled={pt !== 'CNG'} onChange={(e) => set('cng_source', e.target.value)}>
            <option value="mix">Domestic + LNG mix</option><option value="domestic">Domestic gas</option>
            <option value="lng">Imported LNG</option><option value="cbg">Compressed biogas</option>
          </select>
        </label>
        <label title="CS-B: only the electricity of the steps moved to India changes (A-B-01)">Battery cells
          <select value={sc.cell_origin} disabled={pt !== 'BEV'} onChange={(e) => set('cell_origin', e.target.value)}>
            <option value="imported_cells">Imported from China (default)</option>
            <option value="domestic_assembly_imported_materials">Assembled in India, imported materials</option>
            <option value="domestic_2030">Domestic chain, 2030 grid</option>
          </select>
        </label>
        <label title="N7: cut-off counts RVSF dismantling only; CFF credits recovered steel, aluminium and battery materials">End of life
          <select value={sc.eol_mode} onChange={(e) => set('eol_mode', e.target.value)}>
            <option value="cutoff">Cut-off (default)</option><option value="cff">Circular Footprint Formula</option>
          </select>
        </label>
        <label title="At least this share recycled: battery (default: BWMR minimum, 5 % from 2027 to 20 % from 2030) and steel / aluminium (default: as built). A-N7-15..19">Recycled content: {sc.recycled_content ? `at least ${Math.round(sc.recycled_content * 100)} %` : 'regulatory minimum'}
          <input type="range" min={0} max={1} step={0.05} value={sc.recycled_content ?? 0}
            onChange={(e) => set('recycled_content', Number(e.target.value) === 0 ? null : Number(e.target.value))} />
        </label>
        <button type="button" className="reset" onClick={() => setSc({ ...DEFAULTS, state: sc.state })}>Reset to defaults</button>
      </div>
      {err && <p className="err">{err}</p>}
      {res && now !== null && (
        <div className="card">
          <h2>This scenario</h2>
          <p className="sub">Median of {fmt(res.total.n)} Monte Carlo runs · GWP100 · {changed.length ? `changed from the PDF §4.3 defaults: ${changed.map(([k]) => k.replace(/_/g, ' ')).join(', ')}` : 'PDF §4.3 defaults'}</p>
          <div className="hero">
            <span className="value">{fmt(now, 0)}</span><span className="unit">g CO2e/km</span>
            <DQ dq={res.total.dq} />
          </div>
          <div className="band">
            90% interval {fmt(res.total.p5 * 1000, 0)}–{fmt(res.total.p95 * 1000, 0)} g CO2e/km
            {base !== null && changed.length > 0 && <> · {now - base >= 0 ? '+' : ''}{fmt(now - base, 0)} g/km against the defaults in this state ({fmt(base, 0)}, deterministic)</>}
          </div>
        </div>
      )}
      <div className="card">
        <h2>Purchase year and grid trajectory</h2>
        <p className="sub">g CO2e/km for a car bought in each year, driven 15 years on the state grid · deterministic · dot = this scenario</p>
        {traj ? <ReactECharts option={trajOpt} style={{ height: 300 }} notMerge /> : <p className="muted">Computing…</p>}
        {traj && (
          <details className="table-view">
            <summary>Table view</summary>
            <table className="data">
              <thead><tr><th>Purchase year</th>{GRID.map((g) => <th key={g}>{g}</th>)}</tr></thead>
              <tbody>{YEARS.map((y, i) => <tr key={y}><td>{y}</td>{GRID.map((g) => <td key={g}>{fmt(traj[g][i], 1)}</td>)}</tr>)}</tbody>
            </table>
          </details>
        )}
      </div>
      <div className="card">
        <h2>Which lever moves the result most</h2>
        <p className="sub">Change in g CO2e/km when one setting changes from this scenario, all else equal · deterministic</p>
        {tornado ? (
          <>
            <ReactECharts option={tornadoOpt} style={{ height: 40 + tornado.length * 28 }} notMerge />
            <details className="table-view">
              <summary>Table view</summary>
              <table className="data">
                <thead><tr><th className="txt">Lever</th><th>Δ g CO2e/km</th></tr></thead>
                <tbody>{tornado.map((t) => <tr key={t.label}><td className="txt">{t.label}</td><td>{t.delta > 0 ? '+' : ''}{fmt(t.delta, 1)}</td></tr>)}</tbody>
              </table>
            </details>
          </>
        ) : <p className="muted">Computing…</p>}
      </div>
    </section>
  )
}
