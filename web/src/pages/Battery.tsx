// Battery pack (/tools/battery): LFP against NMC-811 per kWh of pack, cradle to gate plus end of life, for imported
// cells, Indian assembly and a 2030 domestic chain, with recycling or second life when the Circular Footprint
// Formula is chosen. All controls sit in one bar; the headline card keeps its place while a new answer loads.
import ReactECharts from 'echarts-for-react'
import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { Schemas } from '../api/client'
import { Art, Card, ChartFrame, DataTable, Field, PageShell, Segmented, Select, Stat } from '../components'
import type { ChartTheme } from '../hooks'
import { fmtNum, fmtRange, MISSING } from '../lib/format'
import { calc } from '../tools/calc'
import { base, categoryAxis, labelWidth, muted, tooltip, valueAxis } from '../tools/chart'
import { CalcStatus, RangeField, RefLine } from '../tools/parts'
import { useCalc, useSettled } from '../tools/useCalc'
import { chance, esc, GRID_OPTIONS, gridWords, type GridScenario } from '../tools/words'

type Case = Schemas['BatteryCase']
type Mode = 'cutoff' | 'cff'
type Row = { origin: string; eol: string }

// Colour follows the chemistry (fixed slots 1 and 2), never its rank.
const CHEM = [{ id: 'LFP', label: 'LFP', slot: 0 }, { id: 'NMC811', label: 'NMC-811', slot: 1 }] as const
const ORIGIN: Record<string, string> = {
  imported_cells: 'Imported cells (China)',
  domestic_assembly_imported_materials: 'Assembled in India, imported materials',
  domestic_2030: 'Domestic chain, 2030 grid',
}
const EOL: Record<string, string> = { cutoff: 'Cut-off', recycling: 'Recycling', second_life: 'Second life, then recycling' }
const GROUPS = ['cathode', 'anode', 'electrolyte', 'cell manufacturing', 'housing, BMS and cooling']
const GROUP_LABEL: Record<string, string> = { cathode: 'Cathode material', anode: 'Anode (graphite)', electrolyte: 'Electrolyte',
  'cell manufacturing': 'Cell manufacturing', 'housing, BMS and cooling': 'Housing, battery management, cooling', eol: 'End of life (net)' }
const UNIT = 'kg CO₂e per kWh'

function dotOption(t: ChartTheme, rows: Row[], find: (c: string, o: string, e: string) => Case | undefined, label: (r: Row) => string) {
  return {
    ...base(t),
    legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 12, textStyle: { color: t.text }, data: CHEM.map((c) => ({ name: c.label, icon: 'circle' })) },
    grid: { left: 32, right: 24, top: 32, bottom: 32, containLabel: true },
    tooltip: { ...tooltip(t), formatter: (p: { seriesName: string; data: number[] }) =>
      `<strong>${esc(p.seriesName)}</strong>: ${fmtNum(p.data[2], 1)} ${UNIT}<br/>${muted(t, `9 runs in 10: ${fmtRange(p.data[0], p.data[1], '', 1)} · ${esc(label(rows[p.data[3]]))}`)}` },
    xAxis: valueAxis(t, { name: UNIT, nameLocation: 'middle', nameGap: 26 }),
    yAxis: categoryAxis(t, rows.map(label), { axisLabel: { color: t.text, width: labelWidth(), overflow: 'break' } }),
    series: CHEM.map((c, k) => ({
      name: c.label, type: 'custom', z: 3,
      itemStyle: { color: t.series[c.slot] },
      encode: { x: [0, 1, 2], y: 3 },
      data: rows.map((r, i) => { const x = find(c.id, r.origin, r.eol)?.total; return x ? [x.p5, x.p95, x.median, i] : [NaN, NaN, NaN, i] }),
      renderItem: (_: unknown, a: { value: (i: number) => number; coord: (v: number[]) => number[] }) => {
        const off = k === 0 ? -7 : 7
        const lo = a.coord([a.value(0), a.value(3)]), hi = a.coord([a.value(1), a.value(3)]), md = a.coord([a.value(2), a.value(3)])
        const col = t.series[c.slot]
        const y = lo[1] + off
        return { type: 'group', children: [
          { type: 'line', shape: { x1: lo[0], y1: y, x2: hi[0], y2: y }, style: { stroke: col, lineWidth: 2 } },
          { type: 'line', shape: { x1: lo[0], y1: y - 4, x2: lo[0], y2: y + 4 }, style: { stroke: col, lineWidth: 2 } },
          { type: 'line', shape: { x1: hi[0], y1: y - 4, x2: hi[0], y2: y + 4 }, style: { stroke: col, lineWidth: 2 } },
          { type: 'circle', shape: { cx: md[0], cy: y, r: 5 }, style: { fill: col, stroke: t.surface, lineWidth: 2 } },
        ] }
      },
    })),
  }
}

function partsOption(t: ChartTheme, parts: string[], value: (chem: string, g: string) => number) {
  return {
    ...base(t),
    legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 12, textStyle: { color: t.text } },
    grid: { left: 32, right: 48, top: 32, bottom: 24, containLabel: true },
    tooltip: { ...tooltip(t), formatter: (p: { seriesName: string; name: string; value: number }) =>
      `<strong>${esc(p.seriesName)}</strong>: ${fmtNum(p.value, 1)} ${UNIT}<br/>${muted(t, esc(p.name))}` },
    xAxis: valueAxis(t),
    yAxis: categoryAxis(t, parts.map((g) => GROUP_LABEL[g]), { axisLabel: { color: t.text, width: labelWidth(), overflow: 'break' } }),
    series: CHEM.map((c) => ({
      name: c.label, type: 'bar', barMaxWidth: 14, barGap: '20%',
      itemStyle: { color: t.series[c.slot], borderRadius: 4 },
      label: { show: true, color: t.muted, formatter: (p: { value: number }) => fmtNum(p.value, 1) },
      data: parts.map((g) => { const v = value(c.id, g); return { value: v, label: { position: v < 0 ? 'left' : 'right' } } }),
    })),
  }
}

export default function Battery() {
  const [params, setParams] = useSearchParams()
  const mode: Mode = params.get('eol') === 'cff' ? 'cff' : 'cutoff'
  const setMode = (m: Mode) => setParams(m === 'cff' ? { eol: 'cff' } : {}, { replace: true })
  const [grid, setGrid] = useState<GridScenario>('planned')
  const [d, setD] = useState(0.4)
  const displacement = useSettled(d)
  const [origin, setOrigin] = useState('imported_cells')
  const [eolChoice, setEolChoice] = useState('second_life')
  // with cut-off there is only one end of life; derived, so it is never a step behind the method
  const eol = mode === 'cutoff' ? 'cutoff' : eolChoice

  const body = { grid_scenario: grid, eol_mode: mode, second_life_displacement: mode === 'cff' ? displacement : 0.4,
    eol_options: (mode === 'cutoff' ? ['cutoff'] : ['cutoff', 'recycling', 'second_life']) as ('cutoff' | 'recycling' | 'second_life')[] }
  const q = useCalc(JSON.stringify(body), (signal) => calc.battery(body, { signal }))
  const res = q.data

  const cases = useMemo(() => res?.cases ?? [], [res])
  const rows = useMemo(() => {
    const keys: Row[] = []
    for (const c of cases) if (!keys.some((k) => k.origin === c.cell_origin && k.eol === c.eol)) keys.push({ origin: c.cell_origin, eol: c.eol })
    return keys
  }, [cases])
  const find = (chem: string, o: string, e: string): Case | undefined => cases.find((c) => c.chemistry === chem && c.cell_origin === o && c.eol === e)
  const pOf = (o: string, e: string) => res?.p_lfp_lower.find((p) => p.cell_origin === o && p.eol === e)?.p
  const rowLabel = (r: Row) => (mode === 'cutoff' ? ORIGIN[r.origin] : `${ORIGIN[r.origin]} · ${EOL[r.eol]}`)
  const parts = [...GROUPS, ...(eol !== 'cutoff' ? ['eol'] : [])]
  const partValue = (chem: string, g: string) => {
    const c = find(chem, origin, eol)
    return c ? (g === 'eol' ? c.eol_terms?.net ?? 0 : c.by_group?.[g] ?? 0) : 0
  }

  const lf = find('LFP', 'imported_cells', 'cutoff'), nm = find('NMC811', 'imported_cells', 'cutoff')
  const p0 = pOf('imported_cells', 'cutoff')
  const stale = q.stale ? 'is-stale' : undefined

  return (
    <PageShell title="Battery pack" actions={<Art name="pack" className="calc-art calc-art--pack" />}
      intro="Per kWh of pack capacity, from mining to the factory gate plus end of life: LFP against NMC-811, imported cells against Indian assembly and a 2030 domestic chain, recycling against second life.">
      <Card flat className="calc-filters">
        <div className="calc-grid">
          <Field label="Grid scenario" help="Used for the steps moved to India." className="calc-wide">
            <Segmented label="Grid scenario" value={grid} onChange={setGrid} options={GRID_OPTIONS} />
          </Field>
          <Field label="End-of-life method" help={mode === 'cutoff' ? 'Cut-off gives no credit for recycling or reuse.' : 'Choose the end of life below.'}>
            <Select value={mode} onChange={setMode} options={[
              { value: 'cutoff', label: 'Cut-off (default)' },
              { value: 'cff', label: 'Circular Footprint Formula' },
            ]} />
          </Field>
          <RangeField label="Second-life displacement" shown={fmtNum(d, 2)} value={d} min={0.2} max={0.6} step={0.05}
            disabled={mode === 'cutoff'} onChange={setD}
            help={mode === 'cutoff' ? 'Only with the Circular Footprint Formula.' : 'kWh of new stationary cells a retired kWh replaces. A team assumption, still a data gap.'} />
          <Field label="Cell origin" help="For the breakdown by part.">
            <Select value={origin} onChange={setOrigin} options={Object.entries(ORIGIN).map(([value, label]) => ({ value, label }))} />
          </Field>
          {mode === 'cff' && (
            <Field label="End of life" help="For the breakdown by part.">
              <Select value={eol} onChange={setEolChoice} options={Object.entries(EOL).map(([value, label]) => ({ value, label }))} />
            </Field>
          )}
        </div>
      </Card>

      <CalcStatus q={q} note="1,000 paired simulation runs; this can take up to a minute." />

      <div className="stack" aria-busy={q.loading || undefined}>
        <Card title="Is LFP lower than NMC-811?" intro="Imported cells, cut-off end of life." className={stale}>
          <div className="stats">
            <Stat size="lg" label="Share of paired runs where LFP is lower" value={lf && nm ? chance(p0) : MISSING} />
            <Stat label="Middle values, LFP against NMC-811" value={lf && nm ? `${fmtNum(lf.total.median, 1)} vs ${fmtNum(nm.total.median, 1)}` : MISSING} unit={UNIT} />
            <Stat label="Pack mass per kWh, LFP against NMC-811" note="LFP packs are heavier."
              value={res ? `${fmtNum(res.pack_kg_per_kwh?.LFP, 1)} vs ${fmtNum(res.pack_kg_per_kwh?.NMC811, 1)}` : MISSING} unit="kg" />
          </div>
        </Card>

        <Card title="All cases" className={stale}
          intro={`${UNIT} · dot: middle value · line: 9 runs in 10 · ${gridWords(grid)}${mode === 'cff' ? ` · Circular Footprint Formula, second-life displacement ${fmtNum(displacement, 2)}` : ' · cut-off end of life'}`}>
          <ChartFrame height={rows.length ? 56 + rows.length * 40 : undefined}
            summary={`Emissions per kWh for LFP and NMC-811 packs in ${rows.length} cases; LFP is lower in ${chance(p0).toLowerCase()} of paired runs with imported cells.`}
            table={<DataTable caption="Emissions per kWh in every case" plain rows={rows} rowKey={(r) => r.origin + r.eol} columns={[
              { key: 'case', header: 'Case', rowHeader: true, render: rowLabel },
              ...CHEM.map((c) => ({ key: c.id, header: `${c.label}, middle`, numeric: true, render: (r: Row) => fmtNum(find(c.id, r.origin, r.eol)?.total.median, 1) })),
              ...CHEM.map((c) => ({ key: `${c.id}b`, header: `${c.label}, 9 in 10`, numeric: true, nowrap: true,
                render: (r: Row) => { const x = find(c.id, r.origin, r.eol)?.total; return x ? fmtRange(x.p5, x.p95, '', 1) : MISSING } })),
              { key: 'p', header: 'Chance LFP is lower', numeric: true, render: (r) => chance(pOf(r.origin, r.eol)) },
            ]} />}>
            {(t) => (rows.length ? <ReactECharts option={dotOption(t, rows, find, rowLabel)} style={{ height: 56 + rows.length * 40 }} notMerge /> : null)}
          </ChartFrame>
        </Card>

        <Card title="Where the emissions are" className={stale}
          intro={`${UNIT}, middle values · ${ORIGIN[origin]}${mode === 'cff' ? ` · ${EOL[eol].toLowerCase()}` : ''}. Moving steps to India changes only the electricity they use.`}>
          <ChartFrame height={cases.length ? 56 + parts.length * 44 : undefined}
            summary={`Emissions per kWh by part of the pack for LFP and NMC-811, ${ORIGIN[origin].toLowerCase()}.`}
            table={<DataTable caption="Emissions per kWh by part of the pack" plain rows={parts} rowKey={(g) => g} columns={[
              { key: 'part', header: 'Part', rowHeader: true, render: (g) => GROUP_LABEL[g] },
              ...CHEM.map((c) => ({ key: c.id, header: c.label, numeric: true, render: (g: string) => (find(c.id, origin, eol) ? fmtNum(partValue(c.id, g), 1) : MISSING) })),
            ]} />}>
            {(t) => (cases.length ? <ReactECharts option={partsOption(t, parts, partValue)} style={{ height: 56 + parts.length * 44 }} notMerge /> : null)}
          </ChartFrame>
          <RefLine>case study CS-B, brief §4.6 · assumptions A-B-01, A-B-12</RefLine>
        </Card>
      </div>
    </PageShell>
  )
}
