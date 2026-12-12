// Compare (/tools/compare): the powertrains of one case study side by side, over the vehicle's life, under the three
// grid scenarios (switching the scenario on screen needs no new calculation). The comparison and its sentences are
// two cancellable requests; the sentences sit behind a click so the chart comes first.
import ReactECharts from 'echarts-for-react'
import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { CompareIn, Schemas } from '../api/client'
import { Button, Card, ChartFrame, DataTable, Disclosure, ErrorNote, Field, Loading, PageShell, Segmented, Select, Stat } from '../components'
import { useLoad, useNarrow, type ChartTheme } from '../hooks'
import { fmtInt, fmtNum, fmtRange, MISSING } from '../lib/format'
import { labelOf, PT_LABEL, PT_SLOT } from '../lib/labels'
import { calc, type CaseId } from '../tools/calc'
import { shortName, useCatalogue } from '../tools/catalogue'
import { base, muted, slotColour, tooltip, valueAxis } from '../tools/chart'
import { CalcStatus, RefLine } from '../tools/parts'
import { useCalc } from '../tools/useCalc'
import { chance, CHARGING_OPTIONS, esc, GRID_OPTIONS, GRID_SCENARIOS, gridWords, PURCHASE_YEARS, yearOptions, type Charging, type GridScenario } from '../tools/words'

type Curve = NonNullable<Schemas['CompareResult']['cumulative_curves']>[number]

const CASES: Record<CaseId, { label: string; note: string; ref: string }> = {
  'CS-A': { label: 'Compact cars', note: '', ref: 'case study CS-A' },
  'e-3W': {
    label: 'Three-wheelers',
    note: 'An electric three-wheeler (Mahindra Treo class) against a CNG auto-rickshaw: 8 years and 2,80,000 km, one battery replacement, on-road energy use from ITF. No three-wheeler bill of materials is published, so production is scaled from the compact cars and its data quality is poor.',
    ref: 'case study e-3W · assumptions A-E3W-01 to 09',
  },
}

function curveOption(t: ChartTheme, curves: Curve[], pt: Record<string, string>, narrow: boolean) {
  const colour = (lab: string) => slotColour(t, PT_SLOT[pt[lab] ?? ''])
  const name = (lab: string) => `${labelOf(PT_LABEL, pt[lab])} · ${shortName(lab)}`
  return {
    ...base(t),
    // on a phone the legend runs to four lines and the end labels would squeeze the lines: the legend names them
    grid: { left: 8, right: narrow ? 16 : 120, top: narrow ? 112 : 48, bottom: 32, containLabel: true },
    legend: { top: 0, left: 0, icon: 'path://M0,0 L14,0 L14,2 L0,2 Z', itemWidth: 14, itemHeight: 2,
      textStyle: { color: t.muted }, data: curves.map((c) => name(c.label ?? '')) },
    tooltip: {
      ...tooltip(t, 'axis'), axisPointer: { type: 'line', lineStyle: { color: t.line, width: 1 } },
      formatter: (all: { seriesName: string; value: [number, number]; color: string }[]) => {
        const ps = all.filter((p) => !p.seriesName.endsWith(' band'))
        return `${muted(t, `${fmtInt(ps[0]?.value[0])} km · middle value`)}<br/>` + ps.map((p) =>
          `<span style="display:inline-block;width:14px;height:2px;background:${p.color};vertical-align:middle;margin-right:6px"></span>` +
          `<strong>${fmtNum(p.value[1], 1)} t</strong> ${muted(t, esc(p.seriesName))}`).join('<br/>')
      },
    },
    xAxis: valueAxis(t, { name: 'km driven', nameLocation: 'middle', nameGap: 26, splitLine: { show: false },
      axisLabel: { color: t.muted, formatter: (v: number) => `${fmtInt(v / 1000)}k` } }),
    yAxis: valueAxis(t, { name: 't CO₂e', axisLine: { show: false } }),
    series: [...curves.flatMap((c) => {
      // the 9-in-10 band: an invisible p5 line with the (p95 - p5) area stacked on it
      const lab = c.label ?? ''
      const km = c.km ?? []
      return [
        { name: `${name(lab)} low band`, type: 'line', stack: `band-${lab}`, silent: true, showSymbol: false, lineStyle: { opacity: 0 },
          tooltip: { show: false }, data: km.map((k, i) => [k, (c.p5?.[i] ?? 0) / 1000]) },
        { name: `${name(lab)} band`, type: 'line', stack: `band-${lab}`, silent: true, showSymbol: false, lineStyle: { opacity: 0 },
          areaStyle: { color: colour(lab), opacity: 0.14 }, tooltip: { show: false },
          data: km.map((k, i) => [k, ((c.p95?.[i] ?? 0) - (c.p5?.[i] ?? 0)) / 1000]) },
      ]
    }), ...curves.map((c) => {
      const lab = c.label ?? ''
      return {
        name: name(lab), type: 'line', showSymbol: false,
        lineStyle: { width: 2, color: colour(lab), cap: 'round', join: 'round' }, itemStyle: { color: colour(lab) },
        // the same powertrain name as the legend starts with; converging ends get leader lines, never overlap
        endLabel: { show: !narrow, color: t.text, distance: 16, lineHeight: 18, formatter: () => labelOf(PT_LABEL, pt[lab]) },
        labelLayout: { moveOverlap: 'shiftY' },
        labelLine: { show: true, length2: 6, lineStyle: { color: t.line, width: 1 } },
        emphasis: { focus: 'series' },
        data: (c.km ?? []).map((k, i) => [k, (c.median?.[i] ?? 0) / 1000]),
      }
    })],
  }
}

export default function Compare() {
  const narrow = useNarrow()
  const [params, setParams] = useSearchParams()
  const caseId: CaseId = params.get('case') === 'e-3W' ? 'e-3W' : 'CS-A'
  const cat = useCatalogue(caseId)
  const [state, setState] = useState('IN-MH')
  const [year, setYear] = useState(2026)
  const [charging, setCharging] = useState<Charging>('home_night')
  const [shown, setShown] = useState<GridScenario>('planned')
  const [allSentences, setAllSentences] = useState(false)

  // BEV first, so pairwise rows read "BEV against ..."
  const alts = useMemo(() => [...(cat.data?.vehicles ?? [])].sort((a, b) => (a.powertrain === 'BEV' ? -1 : b.powertrain === 'BEV' ? 1 : 0)), [cat.data])
  const pt = useMemo(() => Object.fromEntries(alts.map((v) => [v.name, v.powertrain])), [alts])
  const body = useMemo<CompareIn | null>(() => (alts.length < 2 ? null : {
    alternatives: alts.slice(0, 4).map((v) => ({ label: v.name, vehicle_id: v.id,
      scenario: { state, purchase_year: year, ...(v.powertrain === 'BEV' ? { charging_profile: charging } : {}) } })),
    grid_scenarios: GRID_SCENARIOS,
  }), [alts, state, year, charging])
  const key = body ? JSON.stringify(body) : null
  const q = useCalc(key, (signal) => calc.compare(body!, { signal }))
  const ins = useLoad(key && `insights:${key}`, (signal) => calc.insights(body!, { signal }))
  const res = q.data

  const curves = (res?.cumulative_curves ?? []).filter((c) => c.grid_scenario === shown)
  const rows = (res?.results ?? []).filter((r) => r.grid_scenario === shown)
  const bevName = alts.find((v) => v.powertrain === 'BEV')?.name
  const pairs = (res?.pairwise ?? []).filter((p) => p.grid_scenario === shown && p.a === bevName)
  const sentences = ins.data ?? []
  const lowest = [...rows].sort((a, b) => (a.result?.total.median ?? 0) - (b.result?.total.median ?? 0))[0]

  return (
    <PageShell title="Compare" intro="Powertrains side by side over the vehicle's life: what it takes to make them, then what they emit year by year.">
      <Card flat className="calc-filters">
        {cat.error ? <ErrorNote error={cat.error} onRetry={cat.reload} title="The vehicles could not be loaded." /> : (
          <div className="calc-grid">
            <Field label="Case study" className="calc-wide">
              <Segmented label="Case study" value={caseId} onChange={(c) => setParams(c === 'CS-A' ? {} : { case: c }, { replace: true })}
                options={(Object.keys(CASES) as CaseId[]).map((c) => ({ value: c, label: CASES[c].label }))} />
            </Field>
            <Field label="State">
              <Select value={state} onChange={setState} disabled={!cat.data}
                options={cat.data ? cat.data.states.map((s) => ({ value: s.code, label: s.name })) : [{ value: state, label: 'Loading…' }]} />
            </Field>
            <Field label="Purchase year">
              <Select value={String(year)} onChange={(v) => setYear(Number(v))} options={yearOptions(PURCHASE_YEARS)} />
            </Field>
            <Field label="Electric vehicle charging">
              <Select value={charging} onChange={setCharging} options={CHARGING_OPTIONS} />
            </Field>
          </div>
        )}
        {CASES[caseId].note && <p className="text-muted calc-note">{CASES[caseId].note}</p>}
      </Card>

      <CalcStatus q={q} />

      {res && (
        <div className={q.stale ? 'stack is-stale' : 'stack'} aria-busy={q.loading || undefined}>
          <Card title="Cumulative emissions over the vehicle's life"
            intro="Making the vehicle at 0 km, then use and maintenance year by year. Line: middle value; shading: 9 runs in 10."
            actions={<Segmented size="sm" label="Grid scenario" value={shown} onChange={setShown} options={GRID_OPTIONS} />}>
            <ChartFrame height={narrow ? 460 : 400}
              summary={`Cumulative emissions in tonnes of CO₂e against km driven for ${curves.length} vehicles on the ${gridWords(shown)}${lowest?.label ? `; the lowest over the whole life is the ${lowest.label}` : ''}.`}
              table={<DataTable caption={`Results on the ${gridWords(shown)}`} plain rows={rows} rowKey={(r) => r.label ?? ''} columns={[
                { key: 'v', header: 'Vehicle', rowHeader: true, render: (r) => r.label },
                { key: 'km', header: 'g CO₂e/km', numeric: true, render: (r) => fmtNum((r.result?.total.median ?? 0) * 1000) },
                { key: 'band', header: '9 runs in 10', numeric: true, nowrap: true, render: (r) => fmtRange((r.result?.total.p5 ?? 0) * 1000, (r.result?.total.p95 ?? 0) * 1000) },
                { key: 'life', header: 't CO₂e, whole life', numeric: true, render: (r) => fmtNum(lifeT(r.result, r.result?.total.median), 1) },
                { key: 'prod', header: 'Making it, t', numeric: true, render: (r) => fmtNum(lifeT(r.result, production(r.result)), 1) },
                { key: 'use', header: 'Fuel and electricity, t', numeric: true, render: (r) => fmtNum(lifeT(r.result, stage(r.result, 'use_energy')), 1) },
              ]} />}>
              {(t) => <ReactECharts option={curveOption(t, curves, pt, narrow)} style={{ height: narrow ? 460 : 400 }} notMerge />}
            </ChartFrame>
          </Card>

          <Card title={`${bevName ?? 'The electric car'} against each alternative`}
            intro="Paired simulation runs. Break-even is the distance after which the electric vehicle's total stays lower, over the runs where that happens.">
            <div className="stats">
              {pairs.map((p) => (
                <Stat key={p.b} label={`Chance it is lower than the ${shortName(p.b)}`} value={chance(p.p_a_lower)}
                  note={p.p_a_lower >= 0.9 ? 'Lower with at least 90% confidence' : 'Not lower with 90% confidence'} />
              ))}
            </div>
            <DataTable caption="Break-even distance against each alternative" plain rows={pairs} rowKey={(p) => p.b} columns={[
              { key: 'b', header: 'Alternative', rowHeader: true, render: (p) => p.b },
              { key: 'p', header: 'Chance it is lower', numeric: true, render: (p) => chance(p.p_a_lower) },
              { key: 'be', header: 'Break-even, km (middle value)', numeric: true, render: (p) => (p.breakeven_km ? fmtInt(p.breakeven_km.median) : 'Not within its life') },
              { key: 'bb', header: '9 runs in 10', numeric: true, nowrap: true, render: (p) => (p.breakeven_km ? fmtRange(p.breakeven_km.p5, p.breakeven_km.p95) : MISSING) },
            ]} />
            <RefLine>{CASES[caseId].ref}</RefLine>
          </Card>

          <Card title="In plain words" intro="Sentences written by fixed rules from these results (no AI). Open one to see the numbers behind it.">
            {ins.error ? <ErrorNote error={ins.error} onRetry={ins.reload} title="The sentences could not be written." />
              : !ins.data ? <Loading label="Writing the sentences" />
                : sentences.length === 0 ? <p className="text-muted">Nothing to add for these choices.</p> : (
                  <>
                    <ul className="calc-insights">
                      {(allSentences ? sentences : sentences.slice(0, 3)).map((i, k) => (
                        <li key={k}>
                          <Disclosure summary={i.text}>
                            <pre className="calc-pre">{JSON.stringify({ rule: i.rule_id, ...i.inputs }, (_, v) => (typeof v === 'number' ? Number(v.toPrecision(4)) : v), 2)}</pre>
                          </Disclosure>
                        </li>
                      ))}
                    </ul>
                    {sentences.length > 3 && (
                      <Button size="sm" variant="ghost" onClick={() => setAllSentences((a) => !a)} aria-expanded={allSentences}>
                        {allSentences ? 'Show fewer' : `Show all ${sentences.length}`}
                      </Button>
                    )}
                  </>
                )}
          </Card>
        </div>
      )}
    </PageShell>
  )
}

type Assess = Schemas['AssessResult'] | undefined
const stage = (r: Assess, s: string) => r?.stages.find((x) => x.stage === s)?.value.median ?? 0
const production = (r: Assess) => ['materials', 'components_battery', 'assembly', 'supply_chain_io'].reduce((a, s) => a + stage(r, s), 0)
/** kg CO2e per km over the vehicle's own lifetime, in tonnes (cars drive 1,50,000 km, three-wheelers 2,80,000). */
const lifeT = (r: Assess, perKm: number | undefined) => ((perKm ?? 0) * (r?.scenario.lifetime_km ?? 150000)) / 1000
