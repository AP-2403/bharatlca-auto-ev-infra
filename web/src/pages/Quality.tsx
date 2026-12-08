import ReactECharts from 'echarts-for-react'
import { useEffect, useMemo, useState } from 'react'
import { api, type QualitySummary, type Schemas } from '../api/client'
import { cssVar, fmt, useScheme } from '../components/common'

type Gap = Schemas['DataGap']

const COST = ['', 'public, in pipeline', 'public, not yet extracted', 'supplier / association', 'commissioned study', 'measurement campaign']

/** 'lci:steel-automotive-in-2023' -> 'steel automotive (IN, 2023)'; fixed names for the use-phase groups. */
function gapLabel(p: string): string {
  if (p === 'use:rho') return 'Real-world energy factor ρ'
  if (p === 'eol:second-life') return 'Second-life displacement D (assumption)'
  if (p.startsWith('fuel:')) return `Fuel pathway: ${p.slice(5)}`
  const m = p.slice(4).match(/^(.*?)-(?:greet-)?([a-z]{2}|avg|msil|tml)-(?:[a-z]{2}-)?(\d{4})$/)
  const id = p.slice(4)
  return m ? `${m[1].replace(/-/g, ' ')} (${id.includes('greet') ? 'GREET proxy, ' : ''}${m[3]})` : id
}

function bar(names: string[], values: number[], fmtV: (v: number) => string, ink2: string) {
  return {
    animation: false,
    grid: { left: 8, right: 56, top: 4, bottom: 4, containLabel: true },
    tooltip: { trigger: 'item', formatter: (p: { name: string; value: number }) => `<strong>${fmtV(p.value)}</strong><br/><span style="color:${ink2}">${p.name}</span>` },
    xAxis: { type: 'value', show: false },
    yAxis: { type: 'category', inverse: true, data: names, axisTick: { show: false },
      axisLabel: { color: cssVar('--text-primary') }, axisLine: { lineStyle: { color: cssVar('--axis') } } },
    series: [{ type: 'bar', barMaxWidth: 18, data: values, itemStyle: { color: cssVar('--series-1'), borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: 'right', color: cssVar('--text-secondary'), formatter: (p: { value: number }) => fmtV(p.value) } }],
  }
}

export default function Quality() {
  const scheme = useScheme()
  const [q, setQ] = useState<QualitySummary | null>(null)
  const [gaps, setGaps] = useState<Gap[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [cs, setCs] = useState<'CS-A' | 'CS-B'>('CS-A')
  useEffect(() => {
    api.qualitySummary().then(setQ).catch((e: Error) => setErr(e.message))
  }, [])
  useEffect(() => {
    setGaps(null)
    api.qualityGaps({ case_study: cs, top: 15 }).then(setGaps).catch((e: Error) => setErr(e.message))
  }, [cs])

  const hist = useMemo(() => ['1', '2', '3', '4', '5'].map((k) => q?.dqi_histogram?.[k] ?? 0), [q])
  const histOpt = useMemo(() => bar(['1 best', '2', '3', '4', '5 worst'], hist, (v) => fmt(v), cssVar('--text-secondary')),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [hist, scheme])
  const gapOpt = useMemo(() => bar((gaps ?? []).map((g) => gapLabel(g.parameter)), (gaps ?? []).map((g) => g.priority),
    (v) => v.toFixed(3), cssVar('--text-secondary')),
  // eslint-disable-next-line react-hooks/exhaustive-deps
  [gaps, scheme])
  const total = hist.reduce((a, b) => a + b, 0)

  return (
    <section className="viz-root">
      <h1>Data quality</h1>
      {err && <p className="err">{err}</p>}
      {q && (
        <div className="tiles">
          <div className="card tile"><span className="value">{fmt(q.n_processes ?? 0)}</span><span className="label">processes</span></div>
          <div className="card tile"><span className="value">{fmt(q.n_exchanges ?? 0)}</span><span className="label">exchanges</span></div>
          <div className="card tile"><span className="value">{fmt(q.by_gapfill_level?.['4'] ?? 0)}</span><span className="label">processes from international proxies (gap-fill level 4)</span></div>
          <div className="card tile"><span className="value">{fmt(q.synthetic_count ?? 0)}</span><span className="label">synthetic processes (flagged in every result)</span></div>
        </div>
      )}
      {q && (
        <div className="card">
          <h2>Exchanges by mean pedigree score</h2>
          <p className="sub">Rounded mean of the five pedigree indicators (Ciroth et al. 2016); 1 = best, 5 = worst</p>
          <ReactECharts option={histOpt} style={{ height: 180 }} notMerge />
          <details className="table-view">
            <summary>Table view</summary>
            <table className="data">
              <thead><tr><th>Pedigree score</th><th>Exchanges</th><th>Share</th></tr></thead>
              <tbody>{hist.map((n, i) => <tr key={i}><td>{i + 1}</td><td>{fmt(n)}</td><td>{total ? fmt((n / total) * 100) : 0}%</td></tr>)}</tbody>
            </table>
            <table className="data">
              <thead><tr><th>Source tier</th><th>Exchanges</th></tr></thead>
              <tbody>{Object.entries(q.by_tier ?? {}).map(([k, n]) => <tr key={k}><td>{k}</td><td>{fmt(n)}</td></tr>)}</tbody>
            </table>
          </details>
        </div>
      )}
      <div className="card">
        <h2>What to collect next: {cs} data gaps</h2>
        <div className="filters">
          <label>Case study
            <fieldset>
              {(['CS-A', 'CS-B'] as const).map((c) => (
                <label key={c}><input type="radio" name="cs" checked={cs === c} onChange={() => setCs(c)} />
                  {c === 'CS-A' ? ' CS-A compact car (life cycle)' : ' CS-B battery pack (per kWh)'}</label>
              ))}
            </fieldset>
          </label>
        </div>
        <p className="sub"><a href={api.url(`/quality/gaps.csv?case_study=${cs}&top=20`)}>Download the ranked list (CSV, top 20)</a> for the data-collection plan.</p>
        <p className="sub">Priority = S<sub>T</sub> × (DQI − 1)/4 ÷ κ (Eq. 2): total Sobol index after Morris screening, times the data-quality gap, divided by the collection-cost class. A screening heuristic, not a value-of-information estimate.</p>
        {!gaps && !err && <p className="muted">Running Morris screening and Sobol analysis (about 15 s on first load)…</p>}
        {gaps && (
          <>
            <ReactECharts option={gapOpt} style={{ height: 24 + gaps.length * 26 }} notMerge />
            <table className="data">
              <thead><tr><th>#</th><th className="txt">Parameter group</th><th>S<sub>T</sub></th><th>DQI</th><th>κ</th><th>Priority</th><th className="txt">Suggested source</th></tr></thead>
              <tbody>
                {gaps.map((g) => (
                  <tr key={g.parameter}>
                    <td>{g.rank}</td>
                    <td className="txt" title={g.parameter}>{gapLabel(g.parameter)}</td>
                    <td>{g.sobol_total.toFixed(3)}</td>
                    <td>{g.dqi.toFixed(1)}</td>
                    <td title={COST[g.cost_class]}>{g.cost_class}</td>
                    <td>{g.priority.toFixed(4)}</td>
                    <td className="txt src">{g.suggested_source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </div>
    </section>
  )
}
