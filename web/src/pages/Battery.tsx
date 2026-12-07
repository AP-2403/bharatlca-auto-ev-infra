import ReactECharts from 'echarts-for-react'
import { useEffect, useMemo, useState } from 'react'
import { api, type Schemas } from '../api/client'
import { cssVar, fmt, useScheme } from '../components/common'

type Result = Schemas['BatteryResult']
type Case = Schemas['BatteryCase']

// CS-B (Round 1 PDF §4.6). Colour follows the chemistry (fixed slots), never its rank.
const CHEM = [{ id: 'LFP', label: 'LFP', slot: '--series-1' }, { id: 'NMC811', label: 'NMC-811', slot: '--series-2' }] as const
const ORIGIN: Record<string, string> = {
  imported_cells: 'Imported cells (China)',
  domestic_assembly_imported_materials: 'Assembled in India, imported materials',
  domestic_2030: 'Domestic chain, 2030 grid',
}
const EOL: Record<string, string> = { cutoff: 'cut-off', recycling: 'recycling', second_life: 'second life, then recycling' }
const GROUPS = ['cathode', 'anode', 'electrolyte', 'cell manufacturing', 'housing, BMS and cooling']
const GROUP_LABEL: Record<string, string> = { cathode: 'Cathode material', anode: 'Anode (graphite)', electrolyte: 'Electrolyte',
  'cell manufacturing': 'Cell manufacturing', 'housing, BMS and cooling': 'Housing, BMS, cooling', eol: 'End of life (net)' }
const pct = (p: number) => (p > 0.99 ? '> 99%' : p < 0.01 ? '< 1%' : `${fmt(p * 100, 0)}%`)

export default function Battery() {
  const scheme = useScheme()
  const [grid, setGrid] = useState<'slow' | 'planned' | 'accelerated'>('planned')
  const [mode, setMode] = useState<'cutoff' | 'cff'>(() => (new URLSearchParams(window.location.search).get('eol') === 'cff' ? 'cff' : 'cutoff'))
  const [d, setD] = useState(0.4)
  const [origin, setOrigin] = useState('imported_cells')
  const [eol, setEol] = useState('cutoff')
  const [res, setRes] = useState<Result | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true)
    api.battery({ grid_scenario: grid, eol_mode: mode, second_life_displacement: d,
      eol_options: mode === 'cutoff' ? ['cutoff'] : ['cutoff', 'recycling', 'second_life'] })
      .then((r) => { setRes(r); setErr(null) })
      .catch((e: Error) => setErr(e.message))
      .finally(() => setLoading(false))
  }, [grid, mode, d])
  useEffect(() => { setEol(mode === 'cutoff' ? 'cutoff' : 'second_life') }, [mode])

  const cases = useMemo(() => res?.cases ?? [], [res])
  const rows = useMemo(() => {
    const keys: { origin: string; eol: string }[] = []
    for (const c of cases) if (!keys.some((k) => k.origin === c.cell_origin && k.eol === c.eol)) keys.push({ origin: c.cell_origin, eol: c.eol })
    return keys
  }, [cases])
  const find = (chem: string, o: string, e: string): Case | undefined =>
    cases.find((c) => c.chemistry === chem && c.cell_origin === o && c.eol === e)
  const pOf = (o: string, e: string) => res?.p_lfp_lower.find((p) => p.cell_origin === o && p.eol === e)?.p
  const rowLabel = (r: { origin: string; eol: string }) => (mode === 'cutoff' ? ORIGIN[r.origin] : `${ORIGIN[r.origin]} · ${EOL[r.eol]}`)

  const tooltip = () => ({ trigger: 'item', backgroundColor: cssVar('--surface-1'), borderColor: cssVar('--border'),
    textStyle: { color: cssVar('--text-primary') } })

  const dotOpt = useMemo(() => {
    const ink2 = cssVar('--text-secondary')
    const names = rows.map(rowLabel)
    return {
      animation: false,
      legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 12, textStyle: { color: cssVar('--text-primary') },
        data: CHEM.map((c) => ({ name: c.label, icon: 'circle' })) },
      grid: { left: 8, right: 24, top: 32, bottom: 24, containLabel: true },
      tooltip: { ...tooltip(), formatter: (p: { seriesName: string; data: number[] }) => {
        const r = rows[p.data[3]]
        return `<strong>${p.seriesName}</strong>: ${fmt(p.data[2], 1)} kg CO2e/kWh<br/><span style="color:${ink2}">90%: ${fmt(p.data[0], 1)}–${fmt(p.data[1], 1)} · ${rowLabel(r)}</span>`
      } },
      xAxis: { type: 'value', name: 'kg CO2e per kWh', nameLocation: 'middle', nameGap: 26, nameTextStyle: { color: ink2 },
        axisLabel: { color: ink2 }, splitLine: { lineStyle: { color: cssVar('--grid') } },
        axisLine: { show: true, lineStyle: { color: cssVar('--axis') } } },
      yAxis: { type: 'category', inverse: true, data: names, axisTick: { show: false },
        axisLabel: { color: cssVar('--text-primary'), width: 260, overflow: 'break' }, axisLine: { lineStyle: { color: cssVar('--axis') } } },
      series: CHEM.map((c, k) => ({
        name: c.label, type: 'custom', z: 3,
        itemStyle: { color: cssVar(c.slot) },
        encode: { x: [0, 1, 2], y: 3 },
        data: rows.map((r, i) => { const x = find(c.id, r.origin, r.eol)?.total; return x ? [x.p5, x.p95, x.median, i] : [NaN, NaN, NaN, i] }),
        renderItem: (_: unknown, api: { value: (i: number) => number; coord: (v: number[]) => number[] }) => {
          const off = k === 0 ? -7 : 7
          const lo = api.coord([api.value(0), api.value(3)]), hi = api.coord([api.value(1), api.value(3)])
          const md = api.coord([api.value(2), api.value(3)])
          const col = cssVar(c.slot)
          const y = lo[1] + off
          return { type: 'group', children: [
            { type: 'line', shape: { x1: lo[0], y1: y, x2: hi[0], y2: y }, style: { stroke: col, lineWidth: 2 } },
            { type: 'line', shape: { x1: lo[0], y1: y - 4, x2: lo[0], y2: y + 4 }, style: { stroke: col, lineWidth: 2 } },
            { type: 'line', shape: { x1: hi[0], y1: y - 4, x2: hi[0], y2: y + 4 }, style: { stroke: col, lineWidth: 2 } },
            { type: 'circle', shape: { cx: md[0], cy: y, r: 5 }, style: { fill: col, stroke: cssVar('--surface-1'), lineWidth: 2 } },
          ] }
        },
      })),
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, cases, scheme, mode])

  const parts = [...GROUPS, ...(eol !== 'cutoff' ? ['eol'] : [])]
  const barOpt = useMemo(() => {
    const ink2 = cssVar('--text-secondary')
    const val = (c: Case | undefined, g: string) => (c ? (g === 'eol' ? c.eol_terms?.net ?? 0 : c.by_group?.[g] ?? 0) : 0)
    return {
      animation: false,
      legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 12, textStyle: { color: cssVar('--text-primary') } },
      grid: { left: 8, right: 48, top: 32, bottom: 24, containLabel: true },
      tooltip: { ...tooltip(), formatter: (p: { seriesName: string; name: string; value: number }) =>
        `<strong>${p.seriesName}</strong>: ${fmt(p.value, 1)} kg CO2e/kWh<br/><span style="color:${ink2}">${p.name}</span>` },
      xAxis: { type: 'value', axisLabel: { color: ink2 }, splitLine: { lineStyle: { color: cssVar('--grid') } },
        axisLine: { show: true, lineStyle: { color: cssVar('--axis') } } },
      yAxis: { type: 'category', inverse: true, data: parts.map((g) => GROUP_LABEL[g]), axisTick: { show: false },
        axisLabel: { color: cssVar('--text-primary') }, axisLine: { lineStyle: { color: cssVar('--axis') } } },
      series: CHEM.map((c) => ({
        name: c.label, type: 'bar', barMaxWidth: 14, barGap: '20%',
        itemStyle: { color: cssVar(c.slot), borderRadius: 4 },
        label: { show: true, position: 'right', color: ink2, formatter: (p: { value: number }) => fmt(p.value, 1) },
        data: parts.map((g) => { const v = val(find(c.id, origin, eol), g); return { value: v, label: { position: v < 0 ? 'left' : 'right' } } }),
      })),
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cases, origin, eol, scheme, parts.length])

  const base = { lf: find('LFP', 'imported_cells', 'cutoff'), nm: find('NMC811', 'imported_cells', 'cutoff') }
  const p0 = pOf('imported_cells', 'cutoff')

  return (
    <section className="viz-root">
      <h1>Battery pack (CS-B)</h1>
      <p className="muted">Per kWh of pack capacity, cradle to gate plus end of life: LFP vs NMC-811 · imported cells vs domestic assembly vs a 2030 domestic chain · recycling vs second life. 1,000 paired Monte Carlo runs.</p>
      <div className="filters">
        <label>Grid scenario (for the steps moved to India)
          <fieldset>
            {(['slow', 'planned', 'accelerated'] as const).map((s) => (
              <label key={s}><input type="radio" name="bg" checked={grid === s} onChange={() => setGrid(s)} /> {s}</label>
            ))}
          </fieldset>
        </label>
        <label>End-of-life method
          <select value={mode} onChange={(e) => setMode(e.target.value as 'cutoff' | 'cff')}>
            <option value="cutoff">Cut-off (default: recycling and reuse not credited)</option>
            <option value="cff">Circular Footprint Formula (option)</option>
          </select>
        </label>
        <label title="kWh of new stationary cells displaced per kWh retired (A-B-12; team assumption, a data gap)">
          Second-life displacement: {d.toFixed(2)}
          <input type="range" min={0.2} max={0.6} step={0.05} value={d} disabled={mode === 'cutoff'} onChange={(e) => setD(Number(e.target.value))} />
        </label>
      </div>
      {err && <p className="err">{err}</p>}

      {base.lf && base.nm && p0 !== undefined && (
        <div className={`card${loading ? ' loading' : ''}`}>
          <h2>Is LFP lower than NMC-811? Imported cells, cut-off</h2>
          <div className="hero">
            <span className="value">{pct(p0)}</span><span className="unit">of paired runs</span>
          </div>
          <div className="band">
            LFP {fmt(base.lf.total.median, 1)} vs NMC-811 {fmt(base.nm.total.median, 1)} kg CO2e/kWh (medians) ·
            LFP packs are heavier: {fmt(res?.pack_kg_per_kwh?.LFP ?? 0, 1)} vs {fmt(res?.pack_kg_per_kwh?.NMC811 ?? 0, 1)} kg per kWh
          </div>
        </div>
      )}

      <div className={`card${loading ? ' loading' : ''}`}>
        <h2>All cases</h2>
        <p className="sub">kg CO2e per kWh · dot = median, whisker = 90% interval · {grid} grid{mode === 'cff' ? ` · CFF, second-life displacement ${d.toFixed(2)}` : ' · cut-off end of life'}</p>
        {rows.length > 0 && <ReactECharts option={dotOpt} style={{ height: 56 + rows.length * 40 }} notMerge />}
        <details className="table-view">
          <summary>Table view</summary>
          <table className="data">
            <thead><tr><th className="txt">Case</th>{CHEM.map((c) => <th key={c.id}>{c.label} median</th>)}{CHEM.map((c) => <th key={c.id + 'b'}>{c.label} 90%</th>)}<th>P(LFP lower)</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.origin + r.eol}>
                  <td className="txt">{rowLabel(r)}</td>
                  {CHEM.map((c) => <td key={c.id}>{fmt(find(c.id, r.origin, r.eol)?.total.median ?? NaN, 1)}</td>)}
                  {CHEM.map((c) => { const x = find(c.id, r.origin, r.eol)?.total; return <td key={c.id + 'b'}>{x ? `${fmt(x.p5, 1)}–${fmt(x.p95, 1)}` : ''}</td> })}
                  <td>{pct(pOf(r.origin, r.eol) ?? NaN)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      </div>

      <div className={`card${loading ? ' loading' : ''}`}>
        <h2>Where the emissions are</h2>
        <div className="filters">
          <label>Cell origin
            <select value={origin} onChange={(e) => setOrigin(e.target.value)}>
              {Object.entries(ORIGIN).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label>End of life
            <select value={eol} disabled={mode === 'cutoff'} onChange={(e) => setEol(e.target.value)}>
              {Object.entries(EOL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
        </div>
        <p className="sub">kg CO2e per kWh, medians · moving steps to India changes only the electricity they buy (A-B-01)</p>
        {cases.length > 0 && <ReactECharts option={barOpt} style={{ height: 56 + parts.length * 44 }} notMerge />}
        <details className="table-view">
          <summary>Table view</summary>
          <table className="data">
            <thead><tr><th className="txt">Part</th>{CHEM.map((c) => <th key={c.id}>{c.label}</th>)}</tr></thead>
            <tbody>
              {parts.map((g) => (
                <tr key={g}>
                  <td className="txt">{GROUP_LABEL[g]}</td>
                  {CHEM.map((c) => { const x = find(c.id, origin, eol); return <td key={c.id}>{fmt(x ? (g === 'eol' ? x.eol_terms?.net ?? 0 : x.by_group?.[g] ?? 0) : NaN, 1)}</td> })}
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      </div>
    </section>
  )
}
