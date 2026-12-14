// Assess (/tools): the life-cycle greenhouse gases of one vehicle, in one state, bought in one year, with the stages,
// other impacts, production hotspots and the footprint of each component. The calculation can take a minute when
// the engine is busy: the page says so, can cancel it, and never lets an older answer overwrite a newer one.
// "Build your own vehicle" (tools/Builder.tsx) changes the materials of the chosen vehicle for the same calculation.
import ReactECharts from 'echarts-for-react'
import { useMemo, useState } from 'react'
import { api, type BomOverride, type ScenarioIn, type Schemas } from '../api/client'
import { Art, Button, Card, ChartFrame, DataTable, ErrorNote, Field, Loading, PageShell, Segmented, Select, Stat, type ArtName, type Column } from '../components'
import { useLoad, type ChartTheme } from '../hooks'
import { fmtNum, fmtPct, fmtRange, fmtSig, fmtUnit, MISSING } from '../lib/format'
import { labelOf, STAGE_LABEL } from '../lib/labels'
import { Builder } from '../tools/Builder'
import { calc } from '../tools/calc'
import { useCatalogue, vehicleLabel } from '../tools/catalogue'
import { base, categoryAxis, muted, tooltip, valueAxis } from '../tools/chart'
import { CalcStatus, DqBadge, RefLine } from '../tools/parts'
import { useCalc } from '../tools/useCalc'
import { CHARGING_OPTIONS, esc, GRID_LABEL, GRID_SCENARIOS, massIn, PURCHASE_YEARS, scaleOf, tenTo, yearOptions } from '../tools/words'

type Result = Schemas['AssessResult']
type Stage = Schemas['StageResult']

const COMP_LABEL: Record<string, string> = { 'battery-pack': 'Traction battery (pack and cells)' }
const compLabel = (c: string) => COMP_LABEL[c] ?? labelOf({}, c)

/** The bar chart of stages with a 90% whisker over each bar. */
function stageOption(t: ChartTheme, stages: Stage[], scale: number, unit: string, digits: number) {
  const names = stages.map((s) => labelOf(STAGE_LABEL, s.stage))
  return {
    ...base(t),
    grid: { left: 8, right: 24, top: 8, bottom: 24, containLabel: true },
    tooltip: {
      ...tooltip(t),
      formatter: (p: { name: string; value: number; dataIndex: number }) => {
        const v = stages[p.dataIndex]?.value
        const band = v && v.n > 1 ? ` ${muted(t, `(90%: ${fmtRange(v.p5 * scale, v.p95 * scale, '', digits)})`)}` : ''
        return `<strong>${fmtNum(p.value, digits)}</strong> ${esc(unit)}${band}<br/>${muted(t, esc(p.name))}`
      },
    },
    xAxis: valueAxis(t),
    yAxis: categoryAxis(t, names),
    series: [{
      type: 'bar', barMaxWidth: 20, data: stages.map((s) => s.value.median * scale),
      itemStyle: { color: t.series[0], borderRadius: [0, 4, 4, 0] },
      emphasis: { itemStyle: { opacity: 0.85 } },
    }, {
      // 90 % interval whisker (p5-p95) over each bar
      type: 'custom', silent: true, z: 3,
      data: stages.map((s, i) => [s.value.p5 * scale, s.value.p95 * scale, i]),
      renderItem: (_: unknown, a: { value: (i: number) => number; coord: (v: number[]) => number[] }) => {
        const lo = a.coord([a.value(0), a.value(2)])
        const hi = a.coord([a.value(1), a.value(2)])
        const st = { stroke: t.text, lineWidth: 1.5 }
        return { type: 'group', children: [
          { type: 'line', shape: { x1: lo[0], y1: lo[1], x2: hi[0], y2: hi[1] }, style: st },
          { type: 'line', shape: { x1: lo[0], y1: lo[1] - 5, x2: lo[0], y2: lo[1] + 5 }, style: st },
          { type: 'line', shape: { x1: hi[0], y1: hi[1] - 5, x2: hi[0], y2: hi[1] + 5 }, style: st },
        ] }
      },
    }],
  }
}

// the life of a vehicle in five pictures, above the chart of its stages
const LIFE: [ArtName, string][] = [['stage-materials', 'Materials'], ['stage-parts', 'Parts'], ['stage-assembly', 'Assembly'], ['stage-use', 'Use'], ['stage-recycle', 'End of life']]
const CAR: Record<string, ArtName> = { BEV: 'car-bev', CNG: 'car-cng', 'strong-hybrid': 'car-hybrid' }
/** the drawing for a vehicle: by what drives it, and a three-wheeler has its own */
const carArt = (v: { id: string; powertrain: string; segment?: string }): ArtName =>
  /3w/i.test(`${v.id} ${v.segment ?? ''}`) ? 'car-e3w' : CAR[v.powertrain] ?? 'car-petrol'

function SupplierFootprints({ vehicleId, built }: { vehicleId: string; built: boolean }) {
  const q = useLoad(`components:${vehicleId}`, (signal) => calc.components(vehicleId, { signal }))
  const cols: Column<Schemas['ComponentFootprint']>[] = [
    { key: 'component', header: 'Component', rowHeader: true, render: (r) => compLabel(r.component) },
    { key: 'mass', header: 'Mass, kg', numeric: true, render: (r) => fmtNum(r.mass_kg, 1) },
    { key: 'co2', header: 'kg CO₂e', numeric: true, render: (r) => fmtNum(r.kg_co2e, 0) },
    { key: 'per', header: 'kg CO₂e per kg', numeric: true, render: (r) => fmtNum(r.kg_co2e_per_kg, 2) },
    { key: 'in', header: 'Indian data', numeric: true, render: (r) => fmtPct(r.indian_data_share ?? 0) },
    { key: 'dq', header: 'Data quality', nowrap: true, render: (r) => (r.dq ? `${fmtNum(r.dq.mean_dqi, 1)} of 5${r.dq.synthetic ? ' · synthetic' : ''}` : MISSING) },
    { key: 'pcf', header: <span className="sr-only">Download</span>, render: (r) => (
      <Button size="sm" variant="ghost" href={api.pcfUrl(vehicleId, r.component)} download aria-label={`Download the footprint summary of ${compLabel(r.component)}`}>Footprint file</Button>
    ) },
  ]
  return (
    <Card title="Footprint of each component, cradle to gate"
      intro={`${built ? 'For the catalogue vehicle, without your changes. ' : ''}Each component's materials and their processing, reference year 2026. The files use PACT-style fields; they summarise open reference data and are not verified product footprints.`}
      actions={<Button size="sm" href={api.pcfUrl(vehicleId)} download>Whole vehicle (JSON)</Button>}>
      {q.error ? <ErrorNote error={q.error} onRetry={q.reload} />
        : <DataTable caption="Footprint of each component" rows={q.data} loading={q.loading} rowKey={(r) => r.component} columns={cols}
            empty="No component footprints for this vehicle." plain />}
      <RefLine>brief §4.1</RefLine>
    </Card>
  )
}

export default function Assess() {
  const cat = useCatalogue()
  const [vehicleId, setVehicleId] = useState('compact-tigor-bev')
  const [sc, setSc] = useState<ScenarioIn>({
    state: 'IN-MH', purchase_year: 2026, grid_scenario: 'planned', charging_profile: 'home_night', functional_unit: 'vehicle_km',
  })
  const set = <K extends keyof ScenarioIn>(k: K, v: ScenarioIn[K]) => setSc((s) => ({ ...s, [k]: v }))
  const vehicles = cat.data?.vehicles ?? []
  const isBev = vehicles.find((v) => v.id === vehicleId)?.powertrain === 'BEV'
  // charging only matters for a BEV: not sent otherwise, so another vehicle does not run again for nothing
  const scenario = useMemo<ScenarioIn>(() => {
    const { charging_profile, ...rest } = sc
    return isBev ? { ...rest, charging_profile } : rest
  }, [sc, isBev])
  // nothing is sent until the vehicles are known (whether charging applies), so the first run is not thrown away
  // changes to the materials belong to one vehicle: choosing another vehicle goes back to its catalogue figures
  const [own, setOwn] = useState<{ vehicleId: string; overrides: BomOverride[] }>({ vehicleId, overrides: [] })
  const overrides = useMemo(() => (own.vehicleId === vehicleId ? own.overrides : []), [own, vehicleId])
  const key = cat.data ? JSON.stringify([vehicleId, scenario, overrides]) : null
  const q = useCalc<Result>(key, (signal) => calc.assess({ vehicle_id: vehicleId, scenario, ...(overrides.length ? { bom_overrides: overrides } : {}) }, { signal }))
  const names = useLoad('process-names', (signal) => calc.processes('', null, { signal }))
  const nameOf = useMemo(() => new Map((names.data ?? []).map((p) => [p.id, p.name])), [names.data])
  const res = q.data

  // per km: g CO2e/km (kg x 1000); per vehicle: tonnes
  const perKm = res?.total.unit === 'kg CO2e/km'
  const scale = perKm ? 1000 : 1 / 1000
  const unit = perKm ? 'g CO₂e/km' : 't CO₂e per vehicle'
  const d = perKm ? 1 : 2
  const stages = useMemo(() => (res?.stages ?? []).filter((s) => s.value.median !== 0), [res])
  const top = [...stages].sort((a, b) => b.value.median - a.value.median)[0]
  const chosen = vehicles.find((v) => v.id === vehicleId)
  // the summary of a built vehicle only while the result on the page is that vehicle's
  const built = overrides.length && !q.stale && res?.built_vehicle?.base_vehicle_id === vehicleId ? res.built_vehicle : null

  return (
    <PageShell title="Assess" intro="The life-cycle greenhouse gases of one vehicle, in one Indian state, bought in one year."
      actions={chosen && <Art name={carArt(chosen)} className="calc-art" />}>
      <Card flat className="calc-filters">
        {cat.error ? <ErrorNote error={cat.error} onRetry={cat.reload} title="The vehicles could not be loaded." /> : (
          <div className="calc-grid">
            <Field label="Vehicle" className="calc-wide">
              <Select value={vehicleId} onChange={setVehicleId} disabled={!cat.data}
                options={vehicles.length ? vehicles.map((v) => ({ value: v.id, label: vehicleLabel(v) })) : [{ value: vehicleId, label: 'Loading…' }]} />
            </Field>
            <Field label="State">
              <Select value={sc.state} onChange={(v) => set('state', v)} disabled={!cat.data}
                options={cat.data ? cat.data.states.map((s) => ({ value: s.code, label: s.name })) : [{ value: sc.state, label: 'Loading…' }]} />
            </Field>
            <Field label="Purchase year">
              <Select value={String(sc.purchase_year)} onChange={(v) => set('purchase_year', Number(v))} options={yearOptions(PURCHASE_YEARS)} />
            </Field>
            <Field label="Grid scenario" help="How fast India's electricity gets cleaner; Planned follows the National Electricity Plan.">
              <Select value={sc.grid_scenario ?? 'planned'} onChange={(v) => set('grid_scenario', v as ScenarioIn['grid_scenario'])}
                options={GRID_SCENARIOS.map((g) => ({ value: g, label: GRID_LABEL[g] }))} />
            </Field>
            {isBev && (
              <Field label="Charging">
                <Select value={sc.charging_profile ?? 'home_night'} onChange={(v) => set('charging_profile', v as ScenarioIn['charging_profile'])} options={CHARGING_OPTIONS} />
              </Field>
            )}
            <Field label="Show results">
              <Segmented label="Show results" value={sc.functional_unit === 'vehicle' ? 'vehicle' : 'vehicle_km'}
                onChange={(v) => set('functional_unit', v as ScenarioIn['functional_unit'])}
                options={[{ value: 'vehicle_km', label: 'Per km' }, { value: 'vehicle', label: 'Per vehicle' }]} />
            </Field>
            <Field label="Supply chain beyond the factory" help="Adds services, machinery and other purchases, estimated from the showroom price.">
              <Select value={String(sc.io_closure ?? false)} onChange={(v) => set('io_closure', v === 'true')}
                options={[{ value: 'false', label: 'Not included' }, { value: 'true', label: 'Add an estimate from price' }]} />
            </Field>
          </div>
        )}
      </Card>

      {cat.data && <Builder vehicleId={vehicleId} vehicleName={chosen?.name ?? ''} applied={overrides} built={built}
        onApply={(o) => setOwn({ vehicleId, overrides: o })} />}

      <CalcStatus q={q} />

      {res && (
        <div className={q.stale ? 'stack is-stale' : 'stack'} aria-busy={q.loading || undefined}>
          <Card title={res.built_vehicle ? 'Life-cycle greenhouse gases of your vehicle' : 'Life-cycle greenhouse gases'}
            intro={`${fmtUnit(sc.lifetime_km ?? 150000, 'km')} over ${sc.lifetime_years ?? 15} years · 100-year warming (IPCC AR6) · middle value of ${fmtNum(res.total.n)} simulation runs`}>
            <div className="stats">
              <Stat size="lg" label="Middle value (median)" value={res.total.median * scale} digits={perKm ? 0 : 1} unit={unit} />
              <Stat label="9 runs in 10 fall between" value={fmtRange(res.total.p5 * scale, res.total.p95 * scale, unit, perKm ? 0 : 1)} />
              {res.ghg_split && (
                <Stat label="Of which fossil" value={(res.ghg_split.fossil?.median ?? 0) * scale} digits={perKm ? 0 : 1} unit={unit}
                  note={`Biogenic methane ${fmtNum((res.ghg_split.biogenic?.median ?? 0) * scale, 1)} · land-use change ${fmtNum((res.ghg_split.luc?.median ?? 0) * scale, 1)}`} />
              )}
            </div>
            <DqBadge dq={res.total.dq} />
            <RefLine>brief §4.1 · assumption A-U-20</RefLine>
          </Card>

          <Card title="By life-cycle stage" intro={`${unit} · bar: middle value · line: 9 runs in 10`}>
            <ol className="calc-life" aria-hidden="true">
              {LIFE.map(([art, word]) => <li key={art}><Art name={art} /><span>{word}</span></li>)}
            </ol>
            <ChartFrame height={40 + stages.length * 36}
              summary={top ? `Life-cycle emissions by stage; the largest is ${labelOf(STAGE_LABEL, top.stage)} at ${fmtUnit(top.value.median * scale, unit, d)}.` : 'Life-cycle emissions by stage.'}
              table={<DataTable caption="Emissions by life-cycle stage" plain rowKey={(s) => s.stage} rows={stages} columns={[
                { key: 'stage', header: 'Stage', rowHeader: true, render: (s) => labelOf(STAGE_LABEL, s.stage) },
                { key: 'median', header: `${unit}, median`, numeric: true, render: (s) => fmtNum(s.value.median * scale, d) },
                { key: 'band', header: '9 runs in 10', numeric: true, nowrap: true, render: (s) => fmtRange(s.value.p5 * scale, s.value.p95 * scale, '', d) },
                { key: 'share', header: 'Share', numeric: true, render: (s) => fmtPct((s.value.mean ?? s.value.median) / (res.total.mean ?? res.total.median)) },
                { key: 'dq', header: 'Data quality (1 best, 5 worst)', numeric: true, render: (s) => (s.value.dq ? fmtNum(s.value.dq.mean_dqi, 1) : MISSING) },
                { key: 'proxy', header: 'Stand-in data', numeric: true, render: (s) => (s.value.dq ? fmtPct(s.value.dq.proxy_share) : MISSING) },
              ]} />}>
              {(t) => <ReactECharts option={stageOption(t, stages, scale, unit, d)} style={{ height: 40 + stages.length * 36 }} notMerge />}
            </ChartFrame>
          </Card>

          {res.other_indicators && <OtherImpacts res={res} perKm={perKm} />}

          <Card title="Production hotspots" intro={`The largest processes in making the vehicle, ${unit}, without uncertainty.`}>
            <DataTable caption="Largest processes in vehicle production" plain
              rows={(res.sankey?.links ?? []).filter((l) => l.target === 'production' && l.source !== 'production-other')}
              rowKey={(h, i) => h.source ?? i} empty="No production processes to show."
              columns={[
                { key: 'p', header: 'Process', rowHeader: true, render: (h) => nameOf.get(h.source ?? '') ?? (names.loading ? <Loading inline label="Naming" /> : labelOf({}, h.source)) },
                { key: 'v', header: unit, numeric: true, render: (h) => fmtNum((h.value ?? 0) * scale, d) },
              ]} />
          </Card>
        </div>
      )}
      <SupplierFootprints vehicleId={vehicleId} built={overrides.length > 0} />
    </PageShell>
  )
}

/** Particulate matter, acidification, water use and minerals: very small numbers, so each row is shown in a power
 *  of a thousand that reads well (10⁻⁹ disease incidence) rather than in exponent notation. */
function OtherImpacts({ res, perKm }: { res: Result; perKm: boolean }) {
  const all = res.other_indicators ?? []
  const rows = all.filter((o) => o.indicator !== 'inventory')
  const inv = all.find((o) => o.indicator === 'inventory')?.inventory ?? {}
  const cols = (rows[0]?.stages ?? []).map((x) => x.stage)
    .filter((st) => rows.some((o) => Math.abs(o.stages.find((x) => x.stage === st)?.value ?? 0) > 0))
  const scaled = rows.map((o) => ({ o, k: scaleOf([o.total ?? 0, ...o.stages.map((s) => s.value)]) }))
  const show = (x: number, k: number) => (x === 0 ? '0' : fmtSig(x / 10 ** k, 3))
  const mass = (kg: number | undefined) => { const [v, u] = massIn(kg ?? 0); return `${fmtSig(v, 3)} ${u}` }
  return (
    <Card title="Other impacts" intro="Particulate matter, acidification, water use, and minerals and metals. Without uncertainty, from representative data.">
      <DataTable caption="Other environmental impacts by stage" plain rows={scaled} rowKey={(r) => r.o.indicator} columns={[
        { key: 'name', header: 'Impact', rowHeader: true, render: (r) => r.o.name },
        { key: 'unit', header: 'Unit', render: (r) => (r.k ? `${tenTo(r.k)} ${r.o.unit}` : r.o.unit) },
        { key: 'total', header: 'Total', numeric: true, render: (r) => <strong>{show(r.o.total ?? 0, r.k)}</strong> },
        ...cols.map((c) => ({ key: c, header: labelOf(STAGE_LABEL, c), numeric: true,
          render: (r: (typeof scaled)[number]) => show(r.o.stages.find((x) => x.stage === c)?.value ?? 0, r.k) })),
      ]} />
      <p className="text-muted calc-note">
        Air pollutants and water{perKm ? ' per km' : ''}: nitrogen oxides {mass(inv.nox_kg)} · sulphur dioxide {mass(inv.sox_kg)} ·
        fine particles (PM2.5) {mass(inv.pm25_kg)} · ammonia {mass(inv.nh3_kg)} · water used {fmtSig((inv.water_m3 ?? 0) * 1000, 3)} litres
      </p>
      <RefLine to="/docs/ef31-indicators" label="Impacts beyond climate">EF 3.1 method · Indian BRSR ratios, EXIOBASE, GREET, BS VI</RefLine>
    </Card>
  )
}
