// Data quality (/tools/quality): how good the data behind the results is, and which data to collect next. The
// ranking of gaps is a sensitivity analysis on the engine (can take a while the first time), so it can be cancelled
// and its parameters are named in words rather than ids.
import ReactECharts from 'echarts-for-react'
import { useMemo, useState } from 'react'
import { api } from '../api/client'
import { Button, Card, ChartFrame, DataTable, ErrorNote, Loading, PageShell, Segmented, Stat } from '../components'
import { useLoad, type ChartTheme } from '../hooks'
import { fmtInt, fmtNum, fmtPct, fmtSig } from '../lib/format'
import { labelOf } from '../lib/labels'
import { calc } from '../tools/calc'
import { base, categoryAxis, labelWidth, muted, tooltip } from '../tools/chart'
import { CalcStatus, RefLine } from '../tools/parts'
import { useCalc } from '../tools/useCalc'
import { esc } from '../tools/words'

type CaseStudy = 'CS-A' | 'CS-B'

const COST = ['', 'Public, being added', 'Public, not yet read', 'From a supplier or association', 'A commissioned study', 'A measurement campaign']
const FUEL: Record<string, string> = { cng: 'CNG', lng: 'LNG', cbg: 'compressed biogas', e20: 'petrol E20', petrol: 'petrol', diesel: 'diesel' }
const TIER: Record<string, string> = { 1: 'Official Indian', 2: 'Indian disclosure or literature', 3: 'International stand-in' }

/** A parameter id in words: a process by its catalogue name, the use-phase groups by fixed names. */
function gapLabel(p: string, names: Map<string, string>): string {
  if (p === 'use:rho') return 'Real-world energy use factor'
  if (p === 'eol:second-life') return 'Second-life displacement (team assumption)'
  if (p.startsWith('fuel:')) return `Fuel pathway: ${FUEL[p.slice(5)] ?? p.slice(5)}`
  const id = p.replace(/^[a-z]+:/, '')
  const known = names.get(id)
  if (known) return known
  const m = id.match(/^(.*?)-(?:greet-)?([a-z]{2}|avg|msil|tml)-(?:[a-z]{2}-)?(\d{4})$/)
  return m ? `${labelOf({}, m[1])} (${id.includes('greet') ? 'international stand-in, ' : ''}${m[3]})` : labelOf({}, id)
}

function barOption(t: ChartTheme, names: string[], values: number[], show: (v: number) => string) {
  return {
    ...base(t),
    grid: { left: 8, right: 64, top: 4, bottom: 4, containLabel: true },
    tooltip: { ...tooltip(t), formatter: (p: { name: string; value: number }) => `<strong>${show(p.value)}</strong><br/>${muted(t, esc(p.name))}` },
    xAxis: { type: 'value', show: false },
    yAxis: categoryAxis(t, names, { axisLabel: { color: t.text, width: labelWidth(380, 0.4), overflow: 'truncate' } }), // full names in the tooltip and the table
    series: [{ type: 'bar', barMaxWidth: 18, data: values, itemStyle: { color: t.series[0], borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: 'right', color: t.muted, formatter: (p: { value: number }) => show(p.value) } }],
  }
}

export default function Quality() {
  const sum = useLoad('quality-summary', (signal) => api.qualitySummary(signal))
  const [cs, setCs] = useState<CaseStudy>('CS-A')
  const gaps = useCalc(`gaps:${cs}`, (signal) => calc.gaps(cs, 15, { signal }))
  const procs = useLoad('process-names', (signal) => calc.processes('', null, { signal }))
  const names = useMemo(() => new Map((procs.data ?? []).map((p) => [p.id, p.name])), [procs.data])
  const s = sum.data
  const hist = ['1', '2', '3', '4', '5'].map((k) => s?.dqi_histogram?.[k] ?? 0)
  const total = hist.reduce((a, b) => a + b, 0)
  const rows = gaps.data ?? []

  return (
    <PageShell title="Data quality" intro="How good the data behind every result is, and which data would improve the results most.">
      {sum.error ? <ErrorNote error={sum.error} onRetry={sum.reload} /> : !s ? <Loading label="Loading the summary" /> : (
        <div className="stack">
          <div className="stats">
            <Stat label="Processes" value={s.n_processes ?? 0} />
            <Stat label="Exchanges (inputs and outputs)" value={s.n_exchanges ?? 0} />
            <Stat label="Processes from international stand-ins" value={s.by_gapfill_level?.['4'] ?? 0} note="Gap-filling level 4 of 5" />
            <Stat label="Synthetic processes" value={s.synthetic_count ?? 0} note="Flagged in every result" />
          </div>
          <Card title="Data quality score of each exchange" intro="The rounded mean of five quality indicators (pedigree): 1 best, 5 worst.">
            <ChartFrame height={180}
              summary={`Exchanges by data quality score: ${hist.map((n, i) => `${fmtInt(n)} score ${i + 1}`).join(', ')}.`}
              table={<div className="stack">
                <DataTable caption="Exchanges by data quality score" plain rows={hist} rowKey={(_, i) => i} columns={[
                  { key: 'k', header: 'Score', rowHeader: true, render: (_, i) => String(i + 1) },
                  { key: 'n', header: 'Exchanges', numeric: true, render: (n) => fmtInt(n) },
                  { key: 'p', header: 'Share', numeric: true, render: (n) => (total ? fmtPct(n / total) : '0%') },
                ]} />
                <DataTable caption="Exchanges by source tier" plain rows={Object.entries(s.by_tier ?? {})} rowKey={([k]) => k} columns={[
                  { key: 'k', header: 'Source', rowHeader: true, render: ([k]) => TIER[k] ?? k },
                  { key: 'n', header: 'Exchanges', numeric: true, render: ([, n]) => fmtInt(n) },
                ]} />
              </div>}>
              {(t) => <ReactECharts option={barOption(t, ['1 (best)', '2', '3', '4', '5 (worst)'], hist, (v) => fmtInt(v))} style={{ height: 180 }} notMerge />}
            </ChartFrame>
            <RefLine>pedigree matrix, Ciroth et al. 2016</RefLine>
          </Card>
        </div>
      )}

      <Card title="What to collect next"
        intro="Data that drives the result most, has poor quality now, and is cheap to collect comes first. A screening rule, not a full value-of-information estimate."
        actions={<Button size="sm" href={api.url(`/quality/gaps.csv?case_study=${cs}&top=20`)} download>Download the top 20 (CSV)</Button>}>
        <Segmented label="Case study" value={cs} onChange={setCs}
          options={[{ value: 'CS-A', label: 'Compact car, whole life' }, { value: 'CS-B', label: 'Battery pack, per kWh' }]} />
        <CalcStatus q={gaps} label="Ranking the data gaps" note="The first time takes about 15 seconds." />
        {gaps.data && (
          <ChartFrame className={gaps.stale ? 'is-stale' : undefined} height={24 + rows.length * 26}
            summary={rows[0] ? `The ${rows.length} data gaps that matter most; first is ${gapLabel(rows[0].parameter, names)}.` : 'No data gaps ranked.'}
            table={<DataTable caption="Data gaps, most important first" plain rows={rows} rowKey={(g) => g.parameter} columns={[
              { key: 'r', header: 'Rank', numeric: true, render: (g) => fmtInt(g.rank) },
              { key: 'p', header: 'Data', rowHeader: true, render: (g) => gapLabel(g.parameter, names) },
              { key: 's', header: 'Influence (Sobol index)', numeric: true, render: (g) => fmtNum(g.sobol_total, 3) },
              { key: 'q', header: 'Data quality score', numeric: true, render: (g) => fmtNum(g.dqi, 1) },
              { key: 'c', header: 'Cost to collect', render: (g) => COST[g.cost_class] ?? String(g.cost_class) },
              { key: 'pr', header: 'Priority', numeric: true, render: (g) => fmtSig(g.priority, 3) },
              { key: 'src', header: 'Where to get it', render: (g) => g.suggested_source ?? '–' },
            ]} />}>
            {(t) => <ReactECharts option={barOption(t, rows.map((g) => gapLabel(g.parameter, names)), rows.map((g) => g.priority), (v) => fmtSig(v, 3))}
              style={{ height: 24 + rows.length * 26 }} notMerge />}
          </ChartFrame>
        )}
        <RefLine>priority = S_T × (DQI − 1)/4 ÷ κ, brief Eq. 2 · Morris screening then Sobol indices</RefLine>
      </Card>
    </PageShell>
  )
}
