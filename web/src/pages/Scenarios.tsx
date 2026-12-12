// Scenarios (/tools/scenarios): every default assumption can be changed, and the page shows what that does: the
// result for this scenario, how it moves with the purchase year on each grid, and which single setting moves it
// most. The last two need many small calculations, so they are sent once the controls have settled, a few at a
// time, remembered for the visit (the same question is never asked twice), and shown with a count while they run.
import ReactECharts from 'echarts-for-react'
import { useState } from 'react'
import type { ScenarioIn } from '../api/client'
import { Button, Card, ChartFrame, DataTable, ErrorNote, Field, Loading, PageShell, Select, Stat } from '../components'
import { useLoad, useNarrow, type ChartTheme } from '../hooks'
import { fmtInt, fmtNum, fmtPct, fmtRange, fmtUnit } from '../lib/format'
import { calc, pool } from '../tools/calc'
import { useCatalogue, vehicleLabel } from '../tools/catalogue'
import { base, categoryAxis, labelWidth, muted, tooltip, valueAxis } from '../tools/chart'
import { CalcStatus, DqBadge, RangeField, RefLine } from '../tools/parts'
import { useCalc, useSettled } from '../tools/useCalc'
import { CHARGING_OPTIONS, esc, GRID_LABEL, GRID_SCENARIOS, gridWords } from '../tools/words'

type Lever = { label: string; patch: Partial<ScenarioIn>; only?: string[] }

// The brief's "key default assumptions (all adjustable)"; the API fills the rest.
const DEFAULTS: ScenarioIn = { state: 'IN-MH', purchase_year: 2026, grid_scenario: 'planned', grid_basis: 'consumption',
  charging_profile: 'home_night', lifetime_km: 150000, lifetime_years: 15, e20_feedstock: 'mix', include_luc: true,
  cng_source: 'mix', real_world_factor: null, cell_origin: 'imported_cells', eol_mode: 'cutoff', recycled_content: null }
const YEARS = [2025, 2026, 2027, 2028, 2029, 2030, 2031]          // 15-year life inside the grid horizon (FY 2045-46)
const DASH: Record<string, string> = { slow: 'dashed', planned: 'solid', accelerated: 'dotted' }
const LIQUID = ['petrol-E20', 'strong-hybrid']
const SETTING: Partial<Record<keyof ScenarioIn, string>> = {
  purchase_year: 'purchase year', grid_scenario: 'grid scenario', grid_basis: 'grid factor basis', charging_profile: 'charging',
  lifetime_km: 'lifetime', real_world_factor: 'real-world energy use', e20_feedstock: 'ethanol feedstock', include_luc: 'land-use change',
  cng_source: 'gas source', cell_origin: 'battery cells', eol_mode: 'end of life', recycled_content: 'recycled content',
}

// One-at-a-time levers around the current scenario (the brief's method sensitivities included).
const LEVERS: Lever[] = [
  { label: 'Grid: slow transition', patch: { grid_scenario: 'slow' } },
  { label: 'Grid: accelerated transition', patch: { grid_scenario: 'accelerated' } },
  { label: 'Grid factor: production-based', patch: { grid_basis: 'production' } },
  { label: 'Charging: at work, around noon', patch: { charging_profile: 'workplace_solar_noon' }, only: ['BEV'] },
  { label: 'Charging: at a depot', patch: { charging_profile: 'depot' }, only: ['BEV'] },
  { label: 'Bought in 2030', patch: { purchase_year: 2030 } },
  { label: 'Lifetime 1,00,000 km', patch: { lifetime_km: 100000 } },
  { label: 'Lifetime 2,00,000 km', patch: { lifetime_km: 200000 } },
  { label: 'Ethanol from maize', patch: { e20_feedstock: 'maize' }, only: LIQUID },
  { label: 'Ethanol from molasses', patch: { e20_feedstock: 'molasses' }, only: LIQUID },
  { label: 'Ethanol without land-use change', patch: { include_luc: false }, only: LIQUID },
  { label: 'Gas from imported LNG', patch: { cng_source: 'lng' }, only: ['CNG'] },
  { label: 'Compressed biogas', patch: { cng_source: 'cbg' }, only: ['CNG'] },
  { label: 'End of life: Circular Footprint Formula', patch: { eol_mode: 'cff' } },
  { label: 'Cells assembled in India', patch: { cell_origin: 'domestic_assembly_imported_materials' }, only: ['BEV'] },
  { label: 'Domestic cell chain (2030 grid)', patch: { cell_origin: 'domestic_2030' }, only: ['BEV'] },
  { label: 'Recycled content at least 50%', patch: { recycled_content: 0.5 } },
]

// Deterministic results (g CO2e/km) asked during this visit: the trajectory, the levers and the defaults share
// many scenarios, and moving a slider back and forth asks nothing new.
const known = new Map<string, number>()
async function det(vehicle_id: string, scenario: ScenarioIn, signal: AbortSignal): Promise<number> {
  const k = JSON.stringify([vehicle_id, scenario])
  const hit = known.get(k)
  if (hit !== undefined) return hit
  // up to three quiet waits when the engine says it is busy (a full page asks about forty questions)
  const r = await calc.assess({ vehicle_id, scenario, uncertainty: false }, { signal, retries: 3 })
  const v = r.total.median * 1000
  known.set(k, v)
  return v
}

function trajOption(t: ChartTheme, traj: Record<string, number[]>, colour: string, sc: ScenarioIn, narrow: boolean) {
  return {
    ...base(t),
    grid: { left: 8, right: narrow ? 84 : 110, top: 16, bottom: 32, containLabel: true },
    tooltip: { ...tooltip(t, 'axis'), formatter: (ps: { seriesName: string; value: number; axisValue: string }[]) =>
      `${muted(t, `bought in ${esc(ps[0]?.axisValue)}`)}<br/>` +
      ps.map((p) => `<strong>${fmtNum(p.value)}</strong> g/km ${muted(t, esc(p.seriesName))}`).join('<br/>') },
    xAxis: { type: 'category', data: YEARS.map(String), name: 'purchase year', nameLocation: 'middle', nameGap: 26,
      nameTextStyle: { color: t.muted }, axisLabel: { color: t.muted }, axisLine: { lineStyle: { color: t.line } } },
    yAxis: valueAxis(t, { scale: true, axisLine: { show: false } }),
    series: GRID_SCENARIOS.map((g) => ({
      name: `${GRID_LABEL[g]} grid`, type: 'line', data: traj[g] ?? [], lineStyle: { width: 2, color: colour, type: DASH[g] }, itemStyle: { color: colour },
      symbol: 'circle', symbolSize: (_: number, p: { dataIndex: number }) => (YEARS[p.dataIndex] === sc.purchase_year && g === sc.grid_scenario ? 10 : 0),
      endLabel: { show: true, color: t.text, lineHeight: 18, formatter: narrow ? GRID_LABEL[g] : `${GRID_LABEL[g]} grid`, distance: 8 },
      labelLayout: { moveOverlap: 'shiftY' },
    })),
  }
}

function tornadoOption(t: ChartTheme, rows: { label: string; delta: number }[], colour: string) {
  const signed = (v: number) => `${v > 0 ? '+' : ''}${fmtNum(v, 1)}`
  return {
    ...base(t),
    grid: { left: 8, right: 56, top: 4, bottom: 24, containLabel: true },
    tooltip: { ...tooltip(t), formatter: (p: { name: string; value: number }) => `<strong>${signed(p.value)}</strong> g CO₂e/km<br/>${muted(t, esc(p.name))}` },
    xAxis: valueAxis(t, { boundaryGap: ['12%', '6%'], axisLabel: { color: t.muted, hideOverlap: true, formatter: (v: number) => `${v > 0 ? '+' : ''}${v}` } }),
    yAxis: categoryAxis(t, rows.map((r) => r.label), { axisLabel: { color: t.text, width: labelWidth(200, 0.3), overflow: 'break' }, axisLine: { onZero: true, lineStyle: { color: t.line } } }),
    series: [{ type: 'bar', barMaxWidth: 16, data: rows.map((r) => ({ value: r.delta,
      itemStyle: { color: colour, borderRadius: r.delta >= 0 ? [0, 4, 4, 0] : [4, 0, 0, 4] },
      label: { position: r.delta >= 0 ? 'right' : 'left' } })),     // label at the bar's outer end
    label: { show: true, color: t.muted, formatter: (p: { value: number }) => signed(p.value) } }],
  }
}

export default function Scenarios() {
  const narrow = useNarrow()
  const cat = useCatalogue()
  const [vehicleId, setVehicleId] = useState('compact-tigor-bev')
  const [sc, setSc] = useState<ScenarioIn>(DEFAULTS)
  const set = <K extends keyof ScenarioIn>(k: K, v: ScenarioIn[K]) => setSc((s) => ({ ...s, [k]: v }))
  const vehicles = cat.data?.vehicles ?? []
  const pt = vehicles.find((v) => v.id === vehicleId)?.powertrain ?? 'BEV'
  const liquid = LIQUID.includes(pt)

  // requests follow the controls once they have stopped moving for a moment
  const settled = useSettled(JSON.stringify([vehicleId, sc]), 450)
  const [sv, ss] = JSON.parse(settled) as [string, ScenarioIn]
  const q = useCalc(settled, (signal) => calc.assess({ vehicle_id: sv, scenario: ss }, { signal }))
  const baseQ = useLoad(`base:${sv}:${ss.state}`, (signal) => det(sv, { ...DEFAULTS, state: ss.state }, signal))

  const [count, setCount] = useState<{ key: string; n: number } | null>(null)
  const trajKey = `traj:${settled}`
  const traj = useLoad(trajKey, async (signal) => {
    const jobs = GRID_SCENARIOS.flatMap((g) => YEARS.map((y) => () => det(sv, { ...ss, grid_scenario: g, purchase_year: y }, signal)))
    const xs = await pool(jobs, 3, (n) => setCount({ key: trajKey, n }))
    return Object.fromEntries(GRID_SCENARIOS.map((g, i) => [g, xs.slice(i * YEARS.length, (i + 1) * YEARS.length)]))
  })
  // the levers follow the settled vehicle, not the one just picked: else a vehicle change would run the new
  // powertrain's levers against the old vehicle until the controls settle
  const spt = vehicles.find((v) => v.id === sv)?.powertrain ?? 'BEV'
  const levers = LEVERS.filter((l) => !l.only || l.only.includes(spt))
    .filter((l) => Object.entries(l.patch).some(([k, v]) => ss[k as keyof ScenarioIn] !== v))
  // the levers wait for the trajectory, so the engine answers the questions in the order the page shows them
  const tornKey = traj.data && !traj.loading ? `tornado:${settled}:${spt}` : null
  const tornado = useLoad(tornKey, async (signal) => {
    const jobs = [() => det(sv, ss, signal), ...levers.map((l) => () => det(sv, { ...ss, ...l.patch }, signal))]
    const [b, ...xs] = await pool(jobs, 3, (n) => setCount({ key: tornKey ?? '', n }))
    return levers.map((l, i) => ({ label: l.label, delta: xs[i] - b })).sort((a, c) => Math.abs(c.delta) - Math.abs(a.delta))
  })
  const done = (key: string | null) => (count && count.key === key ? count.n : 0)

  const res = q.data
  const now = res ? res.total.median * 1000 : null
  const changed = (Object.keys(SETTING) as (keyof ScenarioIn)[]).filter((k) => DEFAULTS[k] !== sc[k])

  return (
    <PageShell title="Scenarios" intro="Change any default assumption and see how the result moves."
      actions={<Button onClick={() => setSc({ ...DEFAULTS, state: sc.state })} disabled={!changed.length}>Reset to defaults</Button>}>
      <Card flat className="calc-filters">
        {cat.error ? <ErrorNote error={cat.error} onRetry={cat.reload} title="The vehicles could not be loaded." /> : (
          <div className="calc-groups">
            <fieldset className="calc-group">
              <legend>Vehicle and place</legend>
              <div className="calc-grid">
                <Field label="Vehicle" className="calc-wide">
                  <Select value={vehicleId} onChange={setVehicleId} disabled={!cat.data}
                    options={vehicles.length ? vehicles.map((v) => ({ value: v.id, label: vehicleLabel(v) })) : [{ value: vehicleId, label: 'Loading…' }]} />
                </Field>
                <Field label="State">
                  <Select value={sc.state} onChange={(v) => set('state', v)} disabled={!cat.data}
                    options={cat.data ? cat.data.states.map((s) => ({ value: s.code, label: s.name })) : [{ value: sc.state, label: 'Loading…' }]} />
                </Field>
                <RangeField label="Purchase year" shown={String(sc.purchase_year)} value={sc.purchase_year} min={YEARS[0]} max={YEARS[YEARS.length - 1]} step={1}
                  onChange={(v) => set('purchase_year', v)} />
              </div>
            </fieldset>
            <fieldset className="calc-group">
              <legend>Electricity</legend>
              <div className="calc-grid">
                <Field label="Grid scenario">
                  <Select value={sc.grid_scenario ?? 'planned'} onChange={(v) => set('grid_scenario', v as ScenarioIn['grid_scenario'])}
                    options={GRID_SCENARIOS.map((g) => ({ value: g, label: GRID_LABEL[g] }))} />
                </Field>
                <Field label="Grid factor basis" help="Consumption counts electricity bought from other states.">
                  <Select value={sc.grid_basis ?? 'consumption'} onChange={(v) => set('grid_basis', v as ScenarioIn['grid_basis'])}
                    options={[{ value: 'consumption', label: 'Consumption (default)' }, { value: 'production', label: 'Production' }]} />
                </Field>
                {pt === 'BEV' && (
                  <Field label="Charging">
                    <Select value={sc.charging_profile ?? 'home_night'} onChange={(v) => set('charging_profile', v as ScenarioIn['charging_profile'])} options={CHARGING_OPTIONS} />
                  </Field>
                )}
              </div>
            </fieldset>
            <fieldset className="calc-group">
              <legend>Fuel and battery</legend>
              <div className="calc-grid">
                {liquid && (
                  <Field label="Ethanol feedstock">
                    <Select value={sc.e20_feedstock ?? 'mix'} onChange={(v) => set('e20_feedstock', v as ScenarioIn['e20_feedstock'])} options={[
                      { value: 'mix', label: 'Today’s mix (default)' }, { value: 'maize', label: 'Maize' }, { value: 'fci_rice', label: 'Surplus rice (FCI)' },
                      { value: 'cane_juice', label: 'Cane juice' }, { value: 'molasses', label: 'Molasses' }]} />
                  </Field>
                )}
                {liquid && (
                  <Field label="Land-use change">
                    <Select value={String(sc.include_luc)} onChange={(v) => set('include_luc', v === 'true')}
                      options={[{ value: 'true', label: 'Included' }, { value: 'false', label: 'Left out' }]} />
                  </Field>
                )}
                {pt === 'CNG' && (
                  <Field label="Gas source">
                    <Select value={sc.cng_source ?? 'mix'} onChange={(v) => set('cng_source', v as ScenarioIn['cng_source'])} options={[
                      { value: 'mix', label: 'Domestic and LNG mix (default)' }, { value: 'domestic', label: 'Domestic gas' },
                      { value: 'lng', label: 'Imported LNG' }, { value: 'cbg', label: 'Compressed biogas' }]} />
                  </Field>
                )}
                {pt === 'BEV' && (
                  <Field label="Battery cells" help="Only the electricity of the steps moved to India changes.">
                    <Select value={sc.cell_origin ?? 'imported_cells'} onChange={(v) => set('cell_origin', v as ScenarioIn['cell_origin'])} options={[
                      { value: 'imported_cells', label: 'Imported from China (default)' },
                      { value: 'domestic_assembly_imported_materials', label: 'Assembled in India, imported materials' },
                      { value: 'domestic_2030', label: 'Domestic chain, 2030 grid' }]} />
                  </Field>
                )}
                <RangeField label="Real-world energy use" shown={sc.real_world_factor ? `× ${fmtNum(sc.real_world_factor, 2)}` : 'Default'}
                  help="Against the test cycle. Default: the ICCT factor for the state's climate."
                  value={sc.real_world_factor ?? 0.95} min={0.95} max={1.6} step={0.01}
                  onChange={(v) => set('real_world_factor', v < 1 ? null : v)} />
              </div>
              <p className="text-muted calc-note">Settings for other kinds of vehicle are hidden.</p>
            </fieldset>
            <fieldset className="calc-group">
              <legend>Life and end of life</legend>
              <div className="calc-grid">
                <RangeField label="Lifetime" shown={fmtUnit(sc.lifetime_km ?? 150000, 'km')} value={sc.lifetime_km ?? 150000} min={80000} max={250000} step={10000}
                  onChange={(v) => set('lifetime_km', v)} />
                <Field label="End of life" help="Cut-off counts dismantling only; the formula credits recovered steel, aluminium and battery materials.">
                  <Select value={sc.eol_mode ?? 'cutoff'} onChange={(v) => set('eol_mode', v as ScenarioIn['eol_mode'])}
                    options={[{ value: 'cutoff', label: 'Cut-off (default)' }, { value: 'cff', label: 'Circular Footprint Formula' }]} />
                </Field>
                <RangeField label="Recycled content" shown={sc.recycled_content ? `At least ${fmtPct(sc.recycled_content)}` : 'Legal minimum'}
                  help="Battery: the legal minimum rises from 5% in 2027 to 20% from 2030. Steel and aluminium: as built."
                  value={sc.recycled_content ?? 0} min={0} max={1} step={0.05}
                  onChange={(v) => set('recycled_content', v === 0 ? null : v)} />
              </div>
            </fieldset>
          </div>
        )}
      </Card>

      <CalcStatus q={q} />

      <div className="stack">
        {res && now !== null && (
          <Card title="This scenario" className={q.stale ? 'is-stale' : undefined}
            intro={`Middle value of ${fmtInt(res.total.n)} simulation runs · 100-year warming · ${changed.length ? `changed from the defaults: ${changed.map((k) => SETTING[k]).join(', ')}` : 'the default assumptions'}`}>
            <div className="stats">
              <Stat size="lg" label="Life-cycle emissions" value={now} unit="g CO₂e/km" />
              <Stat label="9 runs in 10 fall between" value={fmtRange(res.total.p5 * 1000, res.total.p95 * 1000, 'g CO₂e/km')} />
              {baseQ.data != null && changed.length > 0 && (
                <Stat label="Against the defaults in this state" value={`${now - baseQ.data >= 0 ? '+' : ''}${fmtNum(now - baseQ.data)}`} unit="g CO₂e/km"
                  note={`Defaults: ${fmtNum(baseQ.data)} g CO₂e/km, without uncertainty`} />
              )}
            </div>
            <DqBadge dq={res.total.dq} />
          </Card>
        )}

        <Card title="Purchase year and the grid" intro="g CO₂e/km for a car bought in each year and driven 15 years on the state's grid · without uncertainty · dot: this scenario">
          {traj.error ? <ErrorNote error={traj.error} onRetry={traj.reload} />
            : !traj.data ? <Loading label="Calculating" note={`${done(trajKey)} of ${GRID_SCENARIOS.length * YEARS.length} done. This can take up to a minute.`} />
              : (
                <ChartFrame className={traj.stale ? 'is-stale' : undefined} height={300}
                  summary={`Emissions per km by purchase year from ${YEARS[0]} to ${YEARS[YEARS.length - 1]} on the slow, planned and accelerated grids.`}
                  table={<DataTable caption="Emissions per km by purchase year and grid" plain rows={YEARS} rowKey={(y) => y} columns={[
                    { key: 'y', header: 'Purchase year', rowHeader: true, render: (y) => String(y) },
                    ...GRID_SCENARIOS.map((g) => ({ key: g, header: `${GRID_LABEL[g]} grid`, numeric: true, render: (_: number, i: number) => fmtNum(traj.data![g][i], 1) })),
                  ]} />}>
                  {(t) => <ReactECharts option={trajOption(t, traj.data!, t.series[0], ss, narrow)} style={{ height: 300 }} notMerge />}
                </ChartFrame>
              )}
        </Card>

        <Card title="Which setting moves the result most" intro="Change in g CO₂e/km when one setting changes from this scenario, all else equal · without uncertainty">
          {tornado.error ? <ErrorNote error={tornado.error} onRetry={tornado.reload} />
            : !tornado.data ? (tornKey ? <Loading label="Calculating" note={`${done(tornKey)} of ${levers.length + 1} done.`} />
              : <p className="text-muted">Worked out after the purchase-year chart.</p>)
              : (
                <ChartFrame className={tornado.stale ? 'is-stale' : undefined} height={40 + tornado.data.length * 28}
                  summary={tornado.data[0] ? `The setting that moves the result most is “${tornado.data[0].label}”, by ${fmtNum(tornado.data[0].delta, 1)} g CO₂e/km on the ${gridWords(ss.grid_scenario ?? 'planned')}.` : 'No settings to compare.'}
                  table={<DataTable caption="Change from each setting" plain rows={tornado.data} rowKey={(r) => r.label} columns={[
                    { key: 'l', header: 'Setting', rowHeader: true, render: (r) => r.label },
                    { key: 'd', header: 'Change, g CO₂e/km', numeric: true, render: (r) => `${r.delta > 0 ? '+' : ''}${fmtNum(r.delta, 1)}` },
                  ]} />}>
                  {(t) => <ReactECharts option={tornadoOption(t, tornado.data!, t.series[0])} style={{ height: 40 + tornado.data!.length * 28 }} notMerge />}
                </ChartFrame>
              )}
          <RefLine>brief §4.3 default assumptions, §4.5 sensitivities · assumptions A-N7-15 to 19, A-B-01</RefLine>
        </Card>
      </div>
    </PageShell>
  )
}
