// Visualize (/db/visualize): ready-made charts of the whole database, a graph of how records link, and a chart
// builder for any table. Every number is read live from /db/stats, /db/tables and /db/graph; nothing is drawn
// from sample data. Clicking a bar or a cell opens the table browser on exactly those records.
import ReactECharts from 'echarts-for-react'
import { useCallback, useMemo, useState, useSyncExternalStore } from 'react'
import { Link, useNavigate, useOutletContext, useSearchParams } from 'react-router-dom'
import { db, filteredPath, recordPath, tablePath, type DbGraph, type DbSchemaMap, type DbStats, type DbTable, type StatsQuery } from '../api/db'
import { Bars, ChartCard, fmtNum, Heat, keyText, Line, Stacked, Tile, useTokens, type Datum, type Part, type TableTwin } from './DbChart'
import { bucketLabel, ErrorNote, exactFilter, fmtInt, Segmented, Spinner, useLoad, useTitle, type DbOutlet } from './shared'

type Tab = 'overview' | 'links' | 'builder'
const TABS: { value: Tab; label: string }[] = [
  { value: 'overview', label: 'Overview' },
  { value: 'links', label: 'Link graph' },
  { value: 'builder', label: 'Chart builder' },
]

export default function DbVisualize() {
  const [params, setParams] = useSearchParams()
  const tab = (TABS.find((t) => t.value === params.get('tab'))?.value ?? 'overview') as Tab
  useTitle(`Visualize: ${TABS.find((t) => t.value === tab)!.label}`)
  return (
    <div className="db-page db-viz">
      <div className="db-head">
        <div>
          <h1>Visualize</h1>
          <p className="db-sub">Charts drawn from the live database. Click a bar or a cell to open the records behind it; every chart has its numbers as a table.</p>
        </div>
        <Segmented label="Section" value={tab} options={TABS} onChange={(v) => setParams(v === 'overview' ? {} : { tab: v })} />
      </div>
      {tab === 'overview' ? <Overview /> : tab === 'links' ? <Links /> : <Builder />}
    </div>
  )
}

// ================================================================ overview
const DQI: [string, string][] = [
  ['dqi_reliability', 'Reliability'],
  ['dqi_completeness', 'Completeness'],
  ['dqi_temporal', 'Time'],
  ['dqi_geographic', 'Geography'],
  ['dqi_technological', 'Technology'],
]
const SCORES = ['1', '2', '3', '4', '5']

type OverviewData = {
  schema: DbSchemaMap | null
  signed: number | null
  dqi: (DbStats | null)[]
  gap: DbStats | null
  how: DbStats | null
  howSigned: DbStats | null
  tier: DbStats | null
  publisher: DbStats | null
  bom: DbStats | null
  bomVehicle: Record<string, string>
}

/** A chart whose table is missing or unreadable is left out; the rest of the page still loads. */
const opt = <T,>(p: Promise<T>): Promise<T | null> => p.catch(() => null)
/** A measured value; null (an average of nothing) is NaN, so it is left out rather than drawn as 0. */
const num = (v: unknown): number => (typeof v === 'number' ? v : v === null || v === undefined || v === '' ? NaN : Number(v))

async function loadOverview(): Promise<OverviewData> {
  const count = (table: string, group: string, extra: Partial<StatsQuery> = {}) => opt(db.stats({ table, group_by: [group], limit: 100, ...extra }))
  const [schema, signed, gap, how, howSigned, tier, publisher, bom, boms, vehicles, ...dqi] = await Promise.all([
    opt(db.schema()),
    opt(db.rows('provenance', { limit: 1, filters: ['approver:notnull'] }).then((r) => r.total)),
    count('process', 'gapfill_level', { order: 'key' }),
    count('provenance', 'extractor'),
    count('provenance', 'extractor', { filters: ['approver:notnull'] }),
    count('source', 'tier', { order: 'key' }),
    count('source', 'publisher', { limit: 12 }),
    opt(db.stats({ table: 'bom_item', group_by: ['bom_id', 'component'], measure: 'sum', column: 'mass_kg', limit: 1000 })),
    opt(db.rows('bom', { limit: 500 })),
    opt(db.rows('vehicle', { limit: 500 })),
    ...DQI.map(([col]) => count('exchange', col, { order: 'key' })),
  ])
  const vName: Record<string, string> = {}
  for (const v of vehicles?.rows ?? []) vName[String(v.id)] = String(v.name ?? v.id)
  const bomVehicle: Record<string, string> = {}
  for (const b of boms?.rows ?? []) bomVehicle[String(b.id)] = vName[String(b.vehicle_id)] ?? String(b.vehicle_id ?? b.id)
  return { schema, signed, dqi, gap, how, howSigned, tier, publisher, bom, bomVehicle }
}

/** The filter that selects the records of one group key, or null when no exact filter can be written (exactFilter). */
const eq = (column: string, key: unknown, category?: string) => exactFilter(column, key, category)
/** Address of a table narrowed to one group, or null when the group cannot be selected exactly. */
const narrowed = (table: string, filters: (string | null)[], q?: string) =>
  (filters.every((f): f is string => f !== null) ? filteredPath(table, filters, q) : null)

function Overview() {
  const { tables } = useOutletContext<DbOutlet>()
  const go = useNavigate()
  const res = useLoad('viz-overview', loadOverview)
  const o = res.data

  const describe = useCallback((table: string, column: string) =>
    o?.schema?.tables.find((t) => t.name === table)?.columns.find((c) => c.name === column)?.description ?? undefined, [o])

  const perTable = useMemo(() => [...tables].filter((t) => t.rows > 0).sort((a, b) => b.rows - a.rows), [tables])
  const perTableData = useMemo<Datum[]>(() => perTable.map((t) => ({ label: t.name, value: t.rows })), [perTable])

  const dqiMap = useMemo(() => {
    const m = new Map<string, number>()
    o?.dqi.forEach((s, y) => s?.rows.forEach((r) => m.set(`${keyText(r.keys[0])}/${y}`, num(r.value))))
    return m
  }, [o])
  const dqiValue = useCallback((x: number, y: number) => dqiMap.get(`${SCORES[x]}/${y}`) ?? 0, [dqiMap])
  const dqiLabels = useMemo(() => DQI.map(([, l]) => l), [])

  const gap = useMemo<Datum[]>(() => (o?.gap?.rows ?? []).map((r) => ({ label: `Level ${keyText(r.keys[0])}`, value: num(r.value) })), [o])
  const tier = useMemo<Datum[]>(() => (o?.tier?.rows ?? []).map((r) => ({ label: `Tier ${keyText(r.keys[0])}`, value: num(r.value) })), [o])
  const publisher = useMemo<Datum[]>(() => (o?.publisher?.rows ?? []).map((r) => ({ label: keyText(r.keys[0]), value: num(r.value) })), [o])

  const how = useMemo(() => {
    const rows = o?.how?.rows ?? []
    const ok = new Map((o?.howSigned?.rows ?? []).map((r) => [keyText(r.keys[0]), num(r.value)]))
    const labels = rows.map((r) => keyText(r.keys[0]))
    const signed = labels.map((l) => ok.get(l) ?? 0)
    const parts: Part[] = [
      { name: 'Signed off by a person', values: signed },
      { name: 'Waiting for review', values: rows.map((r, i) => num(r.value) - signed[i]), rest: true },
    ]
    return { labels, parts, keys: rows.map((r) => r.keys[0]) }
  }, [o])

  const bom = useMemo(() => {
    const rows = o?.bom?.rows ?? []
    const total = new Map<string, number>()
    const cell = new Map<string, number>()
    const ids: string[] = []
    for (const r of rows) {
      const id = keyText(r.keys[0]), comp = keyText(r.keys[1]), v = num(r.value)
      if (!Number.isFinite(v)) continue
      if (!ids.includes(id)) ids.push(id)
      total.set(comp, (total.get(comp) ?? 0) + v)
      cell.set(`${id}/${comp}`, v)
    }
    // the same component order in every panel, so the panels compare
    const comps = [...total.keys()].sort((a, b) => total.get(b)! - total.get(a)!)
    const max = Math.max(0, ...cell.values())
    const name = (id: string) => o?.bomVehicle[id] ?? id
    ids.sort((a, b) => name(a).localeCompare(name(b)))
    return {
      comps, max, ids,
      panels: ids.map((id) => ({ id, name: name(id), data: comps.map((c) => ({ label: c, value: cell.get(`${id}/${c}`) ?? 0 })) })),
      get: (id: string, c: string) => cell.get(`${id}/${c}`) ?? 0,
    }
  }, [o])

  if (res.error) return <ErrorNote error={res.error} />
  if (!o) return <Spinner label="Reading the database" />

  const total = tables.reduce((a, t) => a + t.rows, 0)
  const provenance = tables.find((t) => t.name === 'provenance')?.rows ?? 0
  const sources = tables.find((t) => t.name === 'source')?.rows
  const exchanges = tables.find((t) => t.name === 'exchange')?.rows ?? 0
  const link = (to: string, text: string) => <Link to={to}>{text}</Link>
  const linkOr = (to: string | null, text: string) => (to ? link(to, text) : text)
  const twin = (data: Datum[], head: [string, string], to?: (i: number) => string | null): TableTwin => ({
    head, rows: data.map((d, i) => [linkOr(to?.(i) ?? null, d.label), fmtNum(d.value)]),
  })
  const open = (to: string | null) => { if (to) go(to) }

  return (
    <>
      <div className="db-tiles">
        <Tile label="Records" value={fmtInt(total)} sub={`in ${perTable.length} of ${tables.length} tables`} />
        {sources !== undefined && <Tile label="Source documents" value={fmtInt(sources)} sub={link(tablePath('source'), 'Open the sources')} />}
        {o.signed !== null && provenance > 0 && (
          <Tile label="Values signed off by a person" value={`${fmtInt(o.signed)} of ${fmtInt(provenance)}`} meter={o.signed / provenance}
            sub={link(filteredPath('provenance', ['approver:null']), `${fmtInt(provenance - o.signed)} waiting for review`)} />
        )}
        {o.schema && <Tile label="Links between tables" value={fmtInt(o.schema.relations.length)} sub={link('/db/schema', 'See the schema diagram')} />}
      </div>

      <section className="db-viz-part">
        <h2>What is in it</h2>
        <div className="db-charts">
          <ChartCard title="Records per table" sub="How much each table holds today."
            table={twin(perTableData, ['Table', 'Records'], (i) => tablePath(perTable[i].name))}>
            <Bars data={perTableData} measure="records" onPick={(i) => go(tablePath(perTable[i].name))} />
          </ChartCard>

          {o.dqi.some(Boolean) && (
            <ChartCard title={`Data quality of ${fmtInt(exchanges)} values`}
              sub="Each value in the exchange table carries five scores, from 1 (best) to 5 (worst). The colour shows how many values have each score; the scale is under the grid."
              table={{ head: ['Score', ...SCORES], rows: DQI.map(([col, label], y) => [label, ...SCORES.map((s, x) => {
                const v = dqiValue(x, y)
                return v ? link(filteredPath('exchange', [`${col}:eq:${s}`]), fmtNum(v)) : '0'
              })]) }}>
              <Heat xLabels={SCORES} yLabels={dqiLabels} value={dqiValue} measure="values" xName="score"
                onPick={(x, y) => go(filteredPath('exchange', [`${DQI[y][0]}:eq:${SCORES[x]}`]))} />
            </ChartCard>
          )}
        </div>
      </section>

      {(gap.length > 0 || tier.length > 0 || publisher.length > 0 || how.labels.length > 0) && (
        <section className="db-viz-part">
          <h2>Where it comes from</h2>
          {/* one way of reading values is a sentence, not a one-bar chart */}
          {how.labels.length === 1 && (
            <p className="db-statement">
              All {fmtInt(how.parts[0].values[0] + how.parts[1].values[0])} provenance records were read by <strong>{how.labels[0]}</strong>;{' '}
              {link(filteredPath('provenance', ['approver:notnull']), `${fmtInt(how.parts[0].values[0])} are signed off by a person`)}.
            </p>
          )}
          <div className="db-charts">
            {gap.length > 0 && (
              <ChartCard title="How Indian is the data?" sub={legendText(describe('process', 'gapfill_level')) ?? 'Processes by gap-fill level.'}
                table={twin(gap, ['Gap-fill level', 'Processes'], (i) => narrowed('process', [eq('gapfill_level', o.gap!.rows[i].keys[0])]))}>
                <Bars data={gap} layout="columns" measure="processes" onPick={(i) => open(narrowed('process', [eq('gapfill_level', o.gap!.rows[i].keys[0])]))} />
              </ChartCard>
            )}

            {tier.length > 0 && (
              <ChartCard title="Sources by tier" sub={legendText(describe('source', 'tier')) ?? 'Source documents by tier.'}
                table={twin(tier, ['Tier', 'Sources'], (i) => narrowed('source', [eq('tier', o.tier!.rows[i].keys[0])]))}>
                <Bars data={tier} layout="columns" measure="sources" onPick={(i) => open(narrowed('source', [eq('tier', o.tier!.rows[i].keys[0])]))} />
              </ChartCard>
            )}

            {how.labels.length > 1 && (
              <ChartCard title="How each value got in" sub="Provenance records by the way the value was read, and how many a person has approved."
                table={{ head: ['Read by', 'Signed off', 'Waiting', 'All'], rows: how.labels.map((l, i) => [
                  linkOr(narrowed('provenance', [eq('extractor', how.keys[i])]), l), fmtNum(how.parts[0].values[i]), fmtNum(how.parts[1].values[i]), fmtNum(how.parts[0].values[i] + how.parts[1].values[i]),
                ]) }}>
                <Stacked labels={how.labels} parts={how.parts} measure="records"
                  onPick={(i, part) => open(narrowed('provenance', [eq('extractor', how.keys[i]), part === 0 ? 'approver:notnull' : 'approver:null']))} />
              </ChartCard>
            )}

            {publisher.length > 1 && (
              <ChartCard title="Who published the sources" sub={o.publisher!.truncated ? `The ${publisher.length} publishers with the most documents, of ${fmtInt(o.publisher!.groups)}.` : 'Source documents per publisher.'}
                table={twin(publisher, ['Publisher', 'Sources'], (i) => narrowed('source', [eq('publisher', o.publisher!.rows[i].keys[0])]))}>
                <Bars data={publisher} measure="sources" onPick={(i) => open(narrowed('source', [eq('publisher', o.publisher!.rows[i].keys[0])]))} />
              </ChartCard>
            )}
          </div>
        </section>
      )}

      {bom.panels.length > 0 && (
        <section className="db-viz-part">
          <h2>The vehicles</h2>
          <ChartCard wide title="What each vehicle is made of" sub="Mass of each component group in kg, from the bill of materials. All panels share one scale and one order."
            table={{ head: ['Component', ...bom.panels.map((p) => p.name)], rows: bom.comps.map((c) => [c, ...bom.ids.map((id) => fmtNum(bom.get(id, c)))]) }}>
            <div className="db-multiples">
              {bom.panels.map((p) => (
                <div key={p.id}>
                  <h4>{p.name}</h4>
                  <Bars data={p.data} measure="kg" max={bom.max} onPick={(i) => open(narrowed('bom_item', [eq('bom_id', p.id), eq('component', bom.comps[i])]))} />
                </div>
              ))}
            </div>
          </ChartCard>
        </section>
      )}
    </>
  )
}

/** A column note such as "1 first thing 2 second thing" as "1 first thing · 2 second thing". */
function legendText(note: string | undefined): string | undefined {
  return note?.replace(/[,;]?\s+(?=[2-9]\s+[A-Za-z])/g, ' · ')
}

// ================================================================ link graph
const DEPTHS = [{ value: '1', label: '1 step' }, { value: '2', label: '2 steps' }, { value: '3', label: '3 steps' }]

function Links() {
  const { tables } = useOutletContext<DbOutlet>()
  const [params, setParams] = useSearchParams()
  const withRows = useMemo(() => tables.filter((t) => t.rows > 0 && t.primary_key.length > 0), [tables])
  const table = withRows.find((t) => t.name === params.get('table'))?.name ?? (withRows.find((t) => t.name === 'vehicle') ?? withRows[0])?.name ?? ''
  const depth = ['1', '2', '3'].includes(params.get('depth') ?? '') ? params.get('depth')! : '2'
  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(patch)) { if (v === null) next.delete(k); else next.set(k, v) }
    setParams(next, { replace: true })
  }

  const loaded = useLoad(`viz-records:${table}`, () => (table ? db.rows(table, { limit: 500 }) : Promise.resolve(null)))
  // while the next table's records load, useLoad still holds the previous table's: they must not choose the
  // start record, or the graph is asked for the new table with a record of the old one
  const rows = loaded.data?.table === table ? loaded.data : null
  const list = { ...loaded, data: rows }
  const label = list.data?.label_column
  const pk = params.get('pk') ?? list.data?.rows[0]?._pk ?? ''
  const graph = useLoad(`viz-graph:${table}/${pk}/${depth}`, () => (table && pk ? db.graph(table, String(pk), Number(depth), 20) : Promise.resolve(null)))
  const [sel, setSel] = useState<string | null>(null)

  return (
    <>
      <div className="db-toolbar">
        <div className="db-filters">
          <label className="db-field">Start from
            <select value={table} onChange={(e) => { setSel(null); set({ table: e.target.value, pk: null }) }}>
              {withRows.map((t) => <option key={t.name} value={t.name}>{t.name}</option>)}
            </select>
          </label>
          <label className="db-field">Record
            <select value={String(pk)} onChange={(e) => { setSel(null); set({ pk: e.target.value }) }} disabled={!list.data}>
              {/* a record reached by "Start from here" may lie beyond the first 500 of its table */}
              {list.data && pk && !list.data.rows.some((r) => String(r._pk) === String(pk)) && <option value={String(pk)}>{String(pk)}</option>}
              {(list.data?.rows ?? []).map((r) => (
                <option key={String(r._pk)} value={String(r._pk)}>{label && r[label] != null ? String(r[label]) : String(r._pk)}</option>
              ))}
            </select>
          </label>
          <Segmented label="How far to follow links" value={depth} options={DEPTHS} onChange={(v) => { setSel(null); set({ depth: v }) }} />
        </div>
      </div>
      {list.data && list.data.total > list.data.rows.length && <p className="db-hint">The list shows the first {fmtInt(list.data.rows.length)} of {fmtInt(list.data.total)} {table} records. Open any record and use “Linked records” to start from it.</p>}
      {graph.error ? <ErrorNote error={graph.error} />
        : !graph.data ? <Spinner label="Following links" />
          : <GraphView g={graph.data} sel={sel} onSel={setSel} onStart={(t, p) => { setSel(null); set({ table: t, pk: p }) }} stale={graph.loading} />}
    </>
  )
}

const NARROW = '(max-width: 600px)'
const watchNarrow = (cb: () => void) => { const m = matchMedia(NARROW); m.addEventListener('change', cb); return () => m.removeEventListener('change', cb) }
/** true on a phone-sized screen (the same width as the phone rules in db.css) */
function useNarrow() {
  return useSyncExternalStore(watchNarrow, () => matchMedia(NARROW).matches, () => false)
}

function GraphView({ g, sel, onSel, onStart, stale }: {
  g: DbGraph
  sel: string | null
  onSel: (id: string | null) => void
  onStart: (table: string, pk: string) => void
  stale: boolean
}) {
  const t = useTokens()
  const narrow = useNarrow()
  const byId = useMemo(() => new Map(g.nodes.map((n) => [n.id, n])), [g])
  const title = useCallback((id: string) => { const n = byId.get(id); return n ? n.label ?? `${n.table} ${n.pk ?? ''}` : id }, [byId])
  // one hue: the start is the strongest step, each step away is a lighter one
  const tone = useCallback((depth: number) => t.ramp[Math.max(1, t.ramp.length - 1 - depth * 2)], [t])

  const option = useMemo(() => ({
    // drawn in one step: a graph that grows in from nothing is unreadable while it moves, and redraws on every resize
    animation: false,
    tooltip: {
      trigger: 'item' as const, backgroundColor: t.surface, borderColor: t.line, borderWidth: 1, textStyle: { color: t.ink, fontSize: 13 }, confine: true,
      formatter: (p: { dataType: string; data: { id?: string; source?: string; target?: string; column?: string } }) => {
        const box = document.createElement('div')
        box.className = 'db-tip'
        const a = document.createElement('div'); a.className = 'db-tip-title'
        const b = document.createElement('div'); b.className = 'db-tip-row'
        if (p.dataType === 'edge') {
          a.textContent = `${title(p.data.source ?? '')} → ${title(p.data.target ?? '')}`
          b.textContent = `through ${p.data.column}`
        } else {
          const n = byId.get(p.data.id ?? '')
          a.textContent = title(p.data.id ?? '')
          b.textContent = n ? `${n.table}${n.depth === 0 ? ' · start' : ` · ${n.depth} ${n.depth === 1 ? 'step' : 'steps'} away`}` : ''
        }
        box.append(a, b)
        return box
      },
    },
    series: [{
      type: 'graph' as const, layout: 'force' as const, roam: true, draggable: true, cursor: 'pointer',
      // fewer records get more room each, so a small graph fills the frame and a large one still fits it
      // on a phone the frame is a third as wide, so records keep closer together and the graph stays inside it
      force: { initLayout: 'circular' as const, repulsion: (g.nodes.length > 120 ? 80 : g.nodes.length > 40 ? 160 : g.nodes.length > 12 ? 240 : 420) * (narrow ? 0.4 : 1), edgeLength: (g.nodes.length > 12 ? [40, 130] : [70, 190]).map((l) => l * (narrow ? 0.55 : 1)), gravity: narrow ? 0.2 : 0.1, friction: 0.25, layoutAnimation: false },
      data: g.nodes.map((n) => ({
        id: n.id, name: n.id, symbolSize: n.depth === 0 ? 30 : n.expanded ? 18 : 12,
        itemStyle: { color: tone(n.depth), borderColor: t.surface, borderWidth: 2 },
        label: {
          show: n.depth <= 1 || g.nodes.length <= 30, position: 'right' as const, color: t.ink, fontSize: 12,
          formatter: () => { const s = title(n.id); return s.length > 34 ? `${s.slice(0, 33)}…` : s },
        },
      })),
      links: g.edges.map((e) => ({ source: e.source, target: e.target, column: e.column })),
      edgeSymbol: ['none', 'arrow'], edgeSymbolSize: 7,
      lineStyle: { color: t.muted, opacity: 0.55, width: 1, curveness: 0.08 },
      emphasis: { focus: 'adjacency' as const, lineStyle: { width: 2, opacity: 0.9 } },
      labelLayout: { hideOverlap: true },
    }],
  }), [g, t, byId, title, tone, narrow])

  const counts = useMemo(() => {
    const m = new Map<string, number>()
    for (const n of g.nodes) m.set(n.table, (m.get(n.table) ?? 0) + 1)
    return [...m.entries()].sort((a, b) => b[1] - a[1])
  }, [g])
  const picked = sel ? byId.get(sel) : undefined
  const depths = [...new Set(g.nodes.map((n) => n.depth))].sort((a, b) => a - b)
  const events = useMemo(() => ({ click: (p: { dataType: string; data: { id?: string } }) => { if (p.dataType === 'node' && p.data.id) onSel(p.data.id) } }), [onSel])

  return (
    <div className={`db-graph${stale ? ' stale' : ''}`}>
      <section className="db-chart">
        <header>
          <h3>{title(g.root)}</h3>
          <p>{fmtInt(g.nodes.length)} records, {fmtInt(g.edges.length)} links. An arrow points from the record that holds a reference to the record it refers to. Drag to move, pinch or scroll to zoom, click a record for details.</p>
        </header>
        <div className="db-legend" aria-label="Colour: distance from the start">
          {depths.map((d) => <span key={d}><i style={{ background: tone(d) }} />{d === 0 ? 'start' : `${d} ${d === 1 ? 'step' : 'steps'} away`}</span>)}
        </div>
        <ReactECharts option={option} notMerge style={{ height: narrow ? 440 : 560 }} onEvents={events} />
        {g.truncated && <p className="db-hint">The graph stops at {fmtInt(g.nodes.length)} records. Follow fewer steps, or start from a record further in.</p>}
        <details className="db-chart-table">
          <summary>Table</summary>
          <div className="db-grid-wrap">
            <table className="db-grid plain">
              <thead><tr><th>Record</th><th>Table</th><th className="num">Steps away</th></tr></thead>
              <tbody>
                {g.nodes.map((n) => (
                  <tr key={n.id}>
                    <td>{n.pk ? <Link to={recordPath(n.table, n.pk)}>{title(n.id)}</Link> : title(n.id)}</td>
                    <td>{n.table}</td>
                    <td className="num">{n.depth}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>
      <aside className="db-panel">
        {picked ? (
          <>
            <h2>Selected</h2>
            <p className="db-graph-name">{title(picked.id)}</p>
            <p className="db-muted">{picked.table}{picked.pk && <> · <code>{picked.pk}</code></>}</p>
            {picked.pk && (
              <div className="db-graph-actions">
                <Link className="db-btn primary" to={recordPath(picked.table, picked.pk)}>Open record</Link>
                {picked.id !== g.root && <button type="button" className="db-btn" onClick={() => onStart(picked.table, picked.pk!)}>Start from here</button>}
              </div>
            )}
            {Object.entries(picked.more).map(([key, n]) => {
              const [tb, col] = key.split('.')
              return (
                <p key={key} className="db-hint">
                  {fmtInt(n)} more {tb} {n === 1 ? 'record links' : 'records link'} here and {n === 1 ? 'is' : 'are'} not drawn.{' '}
                  {picked.pk && col && <Link to={filteredPath(tb, [`${col}:eq:${picked.pk}`])}>Open them</Link>}
                </p>
              )
            })}
          </>
        ) : (
          <>
            <h2>In this graph</h2>
            <ul className="db-list plain">
              {counts.map(([name, n]) => <li key={name}><Link to={tablePath(name)}>{name}</Link><span className="db-muted">{fmtInt(n)}</span></li>)}
            </ul>
            <p className="db-hint">Click a record in the graph to see it here.</p>
          </>
        )}
      </aside>
    </div>
  )
}

// ================================================================ chart builder
const MEASURES: { value: NonNullable<StatsQuery['measure']>; label: string; needs: 'none' | 'any' | 'number' }[] = [
  { value: 'count', label: 'Number of records', needs: 'none' },
  { value: 'count_distinct', label: 'Number of different values of', needs: 'any' },
  { value: 'sum', label: 'Sum of', needs: 'number' },
  { value: 'avg', label: 'Average of', needs: 'number' },
  { value: 'min', label: 'Smallest', needs: 'number' },
  { value: 'max', label: 'Largest', needs: 'number' },
]
const BUCKETS = ['day', 'week', 'month', 'quarter', 'year'] as const
const TOPS = ['10', '25', '50', '100']
type Form = 'bars' | 'columns' | 'line' | 'heat' | 'stacked'
const HEAT_MAX = { x: 24, y: 30 }

function Builder() {
  const { tables } = useOutletContext<DbOutlet>()
  const [params, setParams] = useSearchParams()
  const withRows = useMemo(() => tables.filter((t) => t.rows > 0), [tables])
  const table = withRows.find((t) => t.name === params.get('table'))?.name ?? (withRows.find((t) => t.name === 'process') ?? withRows[0])?.name ?? ''
  const loaded = useLoad(`viz-table:${table}`, () => (table ? db.table(table) : Promise.resolve(null)))
  // the previous table's definition, kept while the next loads, would chart the old table once more: not used
  const def = { ...loaded, data: loaded.data?.name === table ? loaded.data : null }
  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(patch)) { if (v === null || v === '') next.delete(k); else next.set(k, v) }
    setParams(next, { replace: true })
  }
  const [text, setText] = useState(params.get('q') ?? '')

  return (
    <>
      <div className="db-toolbar">
        <div className="db-filters">
          <label className="db-field">Table
            <select value={table} onChange={(e) => { setText(''); setParams({ tab: 'builder', table: e.target.value }, { replace: true }) }}>
              {withRows.map((t) => <option key={t.name} value={t.name}>{t.name} ({fmtInt(t.rows)})</option>)}
            </select>
          </label>
          {def.data && <BuilderControls t={def.data} params={params} set={set} text={text} setText={setText} />}
        </div>
      </div>
      {def.error ? <ErrorNote error={def.error} /> : !def.data ? <Spinner /> : <BuilderChart t={def.data} params={params} set={set} />}
    </>
  )
}

/** What the address asks for, checked against the table (an unknown column falls back to a sensible one). */
function plan(t: DbTable, params: URLSearchParams) {
  const groupable = t.columns.filter((c) => c.type !== 'json')
  const numbers = t.columns.filter((c) => c.category === 'number')
  const pick = (name: string | null) => groupable.find((c) => c.name === name)
  const links = new Set(t.foreign_keys.flatMap((f) => f.columns))
  // a good first question: a short text or whole-number column that is not an id
  const first = groupable.find((c) => !t.primary_key.includes(c.name) && !links.has(c.name) && c.category !== 'datetime' && c.name !== t.label_column && c.category !== 'number')
    ?? groupable.find((c) => !t.primary_key.includes(c.name)) ?? groupable[0]
  const g1 = pick(params.get('by')) ?? first
  const g2 = pick(params.get('then'))
  const m = MEASURES.find((x) => x.value === params.get('measure')) ?? MEASURES[0]
  const pool = m.needs === 'number' ? numbers : m.needs === 'any' ? groupable : []
  const column = m.needs === 'none' ? undefined : (pool.find((c) => c.name === params.get('of')) ?? pool[0])
  const measure = m.needs !== 'none' && !column ? MEASURES[0] : m
  const dated = [g1, g2].some((c) => c?.category === 'datetime')
  /** a moment (timestamptz) is grouped by its day in India time; a plain date has no time zone (A-DB-06) */
  const india = [g1, g2].some((c) => c?.category === 'datetime' && /^timestamp(\(\d\))? with time zone$/.test(c.type))
  const bucket = dated ? (BUCKETS.find((b) => b === params.get('bucket')) ?? 'month') : undefined
  const top = TOPS.includes(params.get('top') ?? '') ? params.get('top')! : '25'
  const q = params.get('q') ?? ''
  return { groupable, numbers, g1, g2: g2 && g2.name !== g1?.name ? g2 : undefined, measure, column: measure.needs === 'none' ? undefined : column, bucket, top, q, dated, india }
}

function BuilderControls({ t, params, set, text, setText }: {
  t: DbTable
  params: URLSearchParams
  set: (patch: Record<string, string | null>) => void
  text: string
  setText: (s: string) => void
}) {
  const p = plan(t, params)
  const pool = p.measure.needs === 'number' ? p.numbers : p.groupable
  return (
    <>
      <label className="db-field">Group by
        <select value={p.g1?.name ?? ''} onChange={(e) => set({ by: e.target.value, form: null })}>
          {p.groupable.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
        </select>
      </label>
      <label className="db-field">Then by
        <select value={p.g2?.name ?? ''} onChange={(e) => set({ then: e.target.value || null, form: null })}>
          <option value="">(nothing)</option>
          {p.groupable.filter((c) => c.name !== p.g1?.name).map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
        </select>
      </label>
      <label className="db-field">Measure
        <select value={p.measure.value} onChange={(e) => set({ measure: e.target.value === 'count' ? null : e.target.value, of: null })}>
          {MEASURES.map((m) => <option key={m.value} value={m.value} disabled={m.needs === 'number' && p.numbers.length === 0}>{m.label}{m.needs === 'none' ? '' : ' …'}</option>)}
        </select>
      </label>
      {p.measure.needs !== 'none' && (
        <label className="db-field">Column
          <select value={p.column?.name ?? ''} onChange={(e) => set({ of: e.target.value })}>
            {pool.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
          </select>
        </label>
      )}
      {p.dated && (
        <label className="db-field" title={p.india ? 'Days, weeks and months are counted in India time (IST, UTC+05:30)' : undefined}>Dates by{p.india ? ' (India time)' : ''}
          <select value={p.bucket} onChange={(e) => set({ bucket: e.target.value })}>
            {BUCKETS.map((b) => <option key={b} value={b}>{b}</option>)}
          </select>
        </label>
      )}
      {!p.g2 && (
        <label className="db-field">Show
          <select value={p.top} onChange={(e) => set({ top: e.target.value === '25' ? null : e.target.value })}>
            {TOPS.map((n) => <option key={n} value={n}>top {n}</option>)}
          </select>
        </label>
      )}
      <form className="db-field" onSubmit={(e) => { e.preventDefault(); set({ q: text.trim() || null }) }}>
        <label htmlFor="viz-q">Only records containing</label>
        <input id="viz-q" className="db-input" type="search" value={text} onChange={(e) => setText(e.target.value)} onBlur={() => text.trim() !== p.q && set({ q: text.trim() || null })} placeholder="any text" maxLength={200} />
      </form>
    </>
  )
}

function BuilderChart({ t, params, set }: { t: DbTable; params: URLSearchParams; set: (patch: Record<string, string | null>) => void }) {
  const go = useNavigate()
  const p = plan(t, params)
  const group = [p.g1?.name, p.g2?.name].filter((s): s is string => !!s)
  const timeFirst = p.g1?.category === 'datetime'
  const ordered = timeFirst || p.g1?.category === 'number' || p.g1?.category === 'boolean'
  const query: StatsQuery = {
    table: t.name, group_by: group, measure: p.measure.value, column: p.column?.name, bucket: p.bucket, q: p.q || undefined,
    order: p.g2 || ordered ? 'key' : 'value', limit: p.g2 ? 1000 : timeFirst ? 366 : Number(p.top),
  }
  const res = useLoad(`viz-build:${JSON.stringify(query)}`, () => (group.length ? db.stats(query) : Promise.resolve(null)))
  const s = res.data

  const isDate = (i: number) => (i === 0 ? p.g1 : p.g2)?.category === 'datetime'
  const text = useCallback((k: unknown, i: number) => (isDate(i) && typeof k === 'string' && p.bucket ? bucketLabel(k, p.bucket) : keyText(k)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [p.g1?.name, p.g2?.name, p.bucket])
  const what = p.measure.needs === 'none' ? 'records' : `${p.measure.label.toLowerCase()} ${p.column?.name}`
  /** records of one group: an exact filter per key. None for a date bucket (a range, which the table browser's
   *  filters cannot express), nor for a key that has no exact filter (exactFilter: cut-short text, some JSON). */
  const target = (keys: unknown[]): string | null => {
    if (keys.some((_, i) => isDate(i))) return null
    return narrowed(t.name, keys.map((k, i) => eq(group[i], k, (i === 0 ? p.g1 : p.g2)?.category)), p.q || undefined)
  }

  const one = useMemo(() => {
    if (!s || p.g2) return null
    const rows = s.rows.filter((r) => Number.isFinite(num(r.value)))
    return { rows, data: rows.map((r) => ({ label: text(r.keys[0], 0), value: num(r.value) })) as Datum[] }
  }, [s, p.g2, text])

  const two = useMemo(() => {
    if (!s || !p.g2) return null
    const cell = new Map<string, number>()
    const xs = new Map<string, { key: unknown; total: number }>()
    const ys = new Map<string, { key: unknown; total: number }>()
    for (const r of s.rows) {
      const v = num(r.value)
      if (!Number.isFinite(v)) continue
      const y = text(r.keys[0], 0), x = text(r.keys[1], 1)
      cell.set(`${x}\u0000${y}`, v)
      ys.set(y, { key: r.keys[0], total: (ys.get(y)?.total ?? 0) + Math.abs(v) })
      xs.set(x, { key: r.keys[1], total: (xs.get(x)?.total ?? 0) + Math.abs(v) })
    }
    // rows keep the order the API gave (by key); columns too, unless there are too many to read
    const keep = (m: typeof xs, cap: number) => {
      const all = [...m.entries()]
      if (all.length <= cap) return all
      const top = new Set([...all].sort((a, b) => b[1].total - a[1].total).slice(0, cap).map((e) => e[0]))
      return all.filter((e) => top.has(e[0]))
    }
    const x = keep(xs, HEAT_MAX.x), y = keep(ys, HEAT_MAX.y)
    return { cell, x, y, every: [...xs.entries()], allX: xs.size, allY: ys.size, get: (xl: string, yl: string) => cell.get(`${xl}\u0000${yl}`) ?? 0 }
  }, [s, p.g2, text])

  const heatValue = useCallback((x: number, y: number) => (two ? two.get(two.x[x][0], two.y[y][0]) : 0), [two])
  const xLabels = useMemo(() => two?.x.map((e) => e[0]) ?? [], [two])
  const yLabels = useMemo(() => two?.y.map((e) => e[0]) ?? [], [two])
  // parts: at most four colours, so the smallest are folded into one gray "Other"
  const stack = useMemo(() => {
    if (!two) return null
    const ranked = [...two.every].sort((a, b) => b[1].total - a[1].total)
    const top = new Set(ranked.slice(0, ranked.length > 4 ? 3 : 4).map((e) => e[0]))
    // the largest parts are named, in the order of their own scale (1, 2, 3, not by size); the rest are folded
    const named = two.every.filter((e) => top.has(e[0]))
    const folded = ranked.filter((e) => !top.has(e[0]))
    const parts: (Part & { key?: unknown })[] = named.map(([name, v]) => ({ name: `${p.g2!.name}: ${name}`, key: v.key, values: two.y.map(([yl]) => two.get(name, yl)) }))
    if (folded.length) parts.push({ name: `Other (${folded.length})`, rest: true, values: two.y.map(([yl]) => folded.reduce((a, [xl]) => a + two.get(xl, yl), 0)) })
    return parts
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [two, p.g2?.name])

  if (res.error) return <ErrorNote error={res.error} />
  if (!s) return <Spinner label="Counting" />
  if (s.rows.length === 0) return <div className="db-empty"><strong>No records match.</strong></div>

  const additive = p.measure.value === 'count' || p.measure.value === 'sum'
  const forms: { value: Form; label: string }[] = p.g2
    ? [{ value: 'heat', label: 'Grid' }, ...(additive ? [{ value: 'stacked' as Form, label: 'Stacked bars' }] : [])]
    : [{ value: 'bars', label: 'Bars' }, { value: 'columns', label: 'Columns' }, ...(ordered ? [{ value: 'line' as Form, label: 'Line' }] : [])]
  const auto: Form = p.g2 ? 'heat' : timeFirst && (one?.data.length ?? 0) > 1 ? 'line' : ordered && (one?.data.length ?? 0) <= 16 ? 'columns' : 'bars'
  const form = forms.find((f) => f.value === params.get('form'))?.value ?? auto
  const title = `${p.measure.needs === 'none' ? 'Records' : `${p.measure.label} ${p.column?.name}`} by ${group.join(' and ')}`
  const pickOne = one && !isDate(0) ? (i: number) => { const to = target([one.rows[i].keys[0]]); if (to) go(to) } : undefined
  const note = (
    <>
      {!p.g2 && s.truncated && <>Showing {fmtInt(s.rows.length)} of {fmtInt(s.groups)} groups{query.order === 'value' ? ', largest first' : ''}. </>}
      {p.g2 && s.truncated && <>The table has {fmtInt(s.groups)} combinations; only the first {fmtInt(s.rows.length)} were read. </>}
      {two && (two.allX > two.x.length || two.allY > two.y.length) && <>The grid shows the {two.x.length} × {two.y.length} largest groups of {two.allX} × {two.allY}; the table below has the same ones. </>}
      {p.dated && <>Dates are grouped by {p.bucket}{p.india ? ' in India time (IST)' : ''}{p.bucket === 'week' ? '; weeks start on Monday' : ''}. </>}
      {p.q && <>Only records containing “{p.q}”. </>}
    </>
  )

  return (
    <ChartCard wide open={s.rows.length <= 12} title={title}
      sub={<>{t.name}{t.description ? `: ${t.description}` : ''}. <Link to={filteredPath(t.name, [], p.q || undefined)}>Open the table</Link></>}
      note={note}
      table={one ? {
        head: [group[0], what],
        rows: one.rows.map((r, i) => { const to = target([r.keys[0]]); return [to ? <Link to={to}>{one.data[i].label}</Link> : one.data[i].label, fmtNum(one.data[i].value)] }),
      } : two ? {
        head: [`${group[0]} \\ ${group[1]}`, ...two.x.map((e) => e[0])],
        rows: two.y.map(([yl, yv]) => [yl, ...two.x.map(([xl, xv]) => {
          const v = two.cell.get(`${xl}\u0000${yl}`)
          if (v === undefined) return ''
          const to = target([yv.key, xv.key])
          return to ? <Link to={to}>{fmtNum(v)}</Link> : fmtNum(v)
        })]),
      } : undefined}>
      <div className="db-chart-tools">
        <Segmented label="Chart form" value={form} options={forms} onChange={(v) => set({ form: v === auto ? null : v })} />
      </div>
      <div className={res.loading ? 'db-results stale' : 'db-results'}>
        {one && form === 'line' ? <Line data={one.data} measure={what} onPick={pickOne} />
          : one ? <Bars data={one.data} layout={form === 'columns' ? 'columns' : 'rows'} measure={what} onPick={pickOne} />
            : two && form === 'stacked' && stack ? (
              <Stacked labels={yLabels} parts={stack} measure={what}
                onPick={(i, k) => { const part = stack[k]; if (part.rest) return; const to = target([two.y[i][1].key, part.key]); if (to) go(to) }} />
            ) : two ? (
              <Heat xLabels={xLabels} yLabels={yLabels} value={heatValue} measure={what} xName={group[1]}
                onPick={(x, y) => { const to = target([two.y[y][1].key, two.x[x][1].key]); if (to) go(to) }} />
            ) : null}
      </div>
    </ChartCard>
  )
}
