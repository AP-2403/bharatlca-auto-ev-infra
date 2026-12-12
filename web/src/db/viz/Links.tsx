// Charts > Record links: start from one record and follow its links a few steps out, drawn as a graph.
import ReactECharts from 'echarts-for-react'
import { useCallback, useMemo, useState } from 'react'
import { Link, useOutletContext, useSearchParams } from 'react-router-dom'
import { db, filteredPath, recordPath, tablePath, type DbGraph } from '../../api/db'
import { Button, Card, ErrorNote, Field, Loading, Segmented, Select } from '../../components'
import { useChartTheme, useLoad, useNarrow } from '../../hooks'
import { fmtCount, fmtInt } from '../../lib/format'
import { tooltipBase } from '../chartText'
import { TwinTable } from '../DbChart'
import type { DbOutlet } from '../shared'

const DEPTHS = [{ value: '1', label: '1 step' }, { value: '2', label: '2 steps' }, { value: '3', label: '3 steps' }]
/** A record that many others point at gets no arrow heads: a ring of arrows around it reads as a gear, not as links. */
const ARROWS_MAX = 8

export default function Links() {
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

  const loaded = useLoad(table ? `viz-records:${table}` : null, (signal) => db.rows(table, { limit: 500 }, signal))
  // while the next table's records load, useLoad still holds the previous table's: they must not choose the
  // start record, or the graph is asked for the new table with a record of the old one
  const list = loaded.data?.table === table ? loaded.data : null
  const label = list?.label_column
  const pk = params.get('pk') ?? list?.rows[0]?._pk ?? ''
  const graph = useLoad(table && pk ? `viz-graph:${table}/${pk}/${depth}` : null, (signal) => db.graph(table, String(pk), Number(depth), 20, signal))
  const [sel, setSel] = useState<string | null>(null)

  const records = [
    // a record reached by "Start from here" may lie beyond the first 500 of its table
    ...(list && pk && !list.rows.some((r) => String(r._pk) === String(pk)) ? [{ value: String(pk), label: String(pk) }] : []),
    ...(list?.rows ?? []).map((r) => ({ value: String(r._pk), label: label && r[label] != null ? String(r[label]) : String(r._pk) })),
  ]

  return (
    <>
      <div className="dbv-controls">
        <Field label="Start from">
          <Select value={table} onChange={(v) => { setSel(null); set({ table: v, pk: null }) }} options={withRows.map((t) => ({ value: t.name, label: t.name }))} />
        </Field>
        <Field label="Record">
          <Select value={String(pk)} onChange={(v) => { setSel(null); set({ pk: v }) }} disabled={!list} options={records} />
        </Field>
        <div className="field">
          <span className="field__label" aria-hidden="true">How far to follow links</span>
          <Segmented label="How far to follow links" value={depth} options={DEPTHS} onChange={(v) => { setSel(null); set({ depth: v }) }} />
        </div>
      </div>
      {list && list.total > list.rows.length && <p className="hint">The list shows the first {fmtInt(list.rows.length)} of {fmtInt(list.total)} {table} records. Open any record and use “Linked records” to start from it.</p>}
      {loaded.error ? <ErrorNote error={loaded.error} onRetry={loaded.reload} />
        : graph.error ? <ErrorNote error={graph.error} onRetry={graph.reload} />
          : !graph.data ? <Loading page label="Following links" />
            : <GraphView g={graph.data} sel={sel} onSel={setSel} onStart={(t, p) => { setSel(null); set({ table: t, pk: p }) }} stale={graph.loading} />}
    </>
  )
}

function GraphView({ g, sel, onSel, onStart, stale }: {
  g: DbGraph
  sel: string | null
  onSel: (id: string | null) => void
  onStart: (table: string, pk: string) => void
  stale: boolean
}) {
  const t = useChartTheme()
  const narrow = useNarrow()
  const byId = useMemo(() => new Map(g.nodes.map((n) => [n.id, n])), [g])
  const title = useCallback((id: string) => { const n = byId.get(id); return n ? n.label ?? `${n.table} ${n.pk ?? ''}` : id }, [byId])
  // one hue: the start is the strongest step, each step away is a lighter one
  const tone = useCallback((depth: number) => t.ramp[Math.max(1, t.ramp.length - 1 - depth * 2)], [t])

  const option = useMemo(() => {
    const into = new Map<string, number>()
    for (const e of g.edges) into.set(e.target, (into.get(e.target) ?? 0) + 1)
    const n = g.nodes.length
    // labels: the start always, the first ring while it is small, the rest when pointed at
    // a phone has room for the start record's name only; the rest show on a press
    const labelled = (depth: number) => depth === 0 || (!narrow && ((depth === 1 && n <= 40) || n <= 16))
    return {
      // drawn in one step: a graph that grows in from nothing is unreadable while it moves, and redraws on every resize
      animation: false,
      tooltip: {
        ...tooltipBase(t), trigger: 'item' as const,
        formatter: (p: { dataType: string; data: { id?: string; source?: string; target?: string; column?: string } }) => {
          const box = document.createElement('div')
          box.className = 'chart-tip'
          const a = document.createElement('div'); a.className = 'chart-tip__title'
          const b = document.createElement('div'); b.className = 'chart-tip__row'
          if (p.dataType === 'edge') {
            a.textContent = `${title(p.data.source ?? '')} → ${title(p.data.target ?? '')}`
            b.textContent = `through ${p.data.column}`
          } else {
            const node = byId.get(p.data.id ?? '')
            a.textContent = title(p.data.id ?? '')
            b.textContent = node ? `${node.table}${node.depth === 0 ? ' · start' : ` · ${node.depth} ${node.depth === 1 ? 'step' : 'steps'} away`}` : ''
          }
          box.append(a, b)
          return box
        },
      },
      series: [{
        type: 'graph' as const, layout: 'force' as const, roam: true, draggable: true, cursor: 'pointer',
        // fewer records get more room each, so a small graph fills the frame and a large one still fits it; on a phone
        // the frame is a third as wide, so records keep closer together and the graph stays inside it
        force: {
          initLayout: 'circular' as const,
          repulsion: (n > 120 ? 120 : n > 40 ? 220 : n > 12 ? 320 : 480) * (narrow ? 0.45 : 1),
          edgeLength: (n > 12 ? [60, 160] : [90, 210]).map((l) => l * (narrow ? 0.55 : 1)),
          gravity: narrow ? 0.18 : 0.08, friction: 0.25, layoutAnimation: false,
        },
        data: g.nodes.map((node) => ({
          id: node.id, name: node.id, symbolSize: node.depth === 0 ? 28 : node.expanded ? 16 : 11,
          itemStyle: { color: tone(node.depth), borderColor: t.surface, borderWidth: 2 },
          label: {
            show: labelled(node.depth), position: 'right' as const, color: t.text, fontSize: 12, fontFamily: t.fontFamily,
            backgroundColor: t.surface, padding: [1, 4], borderRadius: 4,
            formatter: () => { const s = title(node.id), max = narrow ? 18 : 30; return s.length > max ? `${s.slice(0, max - 1)}…` : s },
          },
          emphasis: { label: { show: true } },
        })),
        links: g.edges.map((e) => ({
          source: e.source, target: e.target, column: e.column,
          ...((into.get(e.target) ?? 0) > ARROWS_MAX ? { symbol: ['none', 'none'] } : {}),
        })),
        edgeSymbol: ['none', 'arrow'], edgeSymbolSize: 6,
        lineStyle: { color: t.muted, opacity: 0.45, width: 1, curveness: 0.06 },
        emphasis: { focus: 'adjacency' as const, lineStyle: { width: 2, opacity: 0.9 } },
        labelLayout: { hideOverlap: true },
      }],
    }
  }, [g, t, byId, title, tone, narrow])

  const counts = useMemo(() => {
    const m = new Map<string, number>()
    for (const node of g.nodes) m.set(node.table, (m.get(node.table) ?? 0) + 1)
    return [...m.entries()].sort((a, b) => b[1] - a[1])
  }, [g])
  const picked = sel ? byId.get(sel) : undefined
  const depths = [...new Set(g.nodes.map((node) => node.depth))].sort((a, b) => a - b)
  const events = useMemo(() => ({ click: (p: { dataType: string; data: { id?: string } }) => { if (p.dataType === 'node' && p.data.id) onSel(p.data.id) } }), [onSel])

  return (
    <div className={`dbv-graph${stale ? ' is-stale' : ''}`}>
      <section className="card db-chart" aria-labelledby="dbv-graph-h">
        <header className="db-chart__head">
          <h3 className="db-chart__title" id="dbv-graph-h">{title(g.root)}</h3>
          <p className="db-chart__sub">{fmtCount(g.nodes.length, 'record')}, {fmtCount(g.edges.length, 'link')}. An arrow points from the record that holds a reference to the record it refers to. Drag to move, pinch or scroll to zoom, press a record for details.</p>
        </header>
        <ul className="dbv-legend" aria-label="Colour: distance from the start">
          {depths.map((d) => <li key={d}><i style={{ background: tone(d) }} />{d === 0 ? 'Start' : `${d} ${d === 1 ? 'step' : 'steps'} away`}</li>)}
        </ul>
        <div role="img" aria-label={`A graph of ${fmtCount(g.nodes.length, 'record')} linked to ${title(g.root)}; the same records are in the table below.`}>
          <ReactECharts option={option} notMerge style={{ height: narrow ? 420 : 520 }} onEvents={events} />
        </div>
        {g.truncated && <p className="hint">The graph stops at {fmtInt(g.nodes.length)} records. Follow fewer steps, or start from a record further in.</p>}
        <details className="disclosure db-chart__table">
          <summary>Show as a table</summary>
          <TwinTable caption="Records in the graph" table={{
            head: ['Record', 'Table', 'Steps away'],
            rows: g.nodes.map((node) => [node.pk ? <Link to={recordPath(node.table, node.pk)}>{title(node.id)}</Link> : title(node.id), node.table, node.depth]),
          }} />
        </details>
      </section>
      <Card className="dbv-graph__side" title={picked ? 'Selected record' : 'In this graph'} level={3}>
        {picked ? (
          <>
            <p className="dbv-graph__name">{title(picked.id)}</p>
            <p className="text-muted">{picked.table}{picked.pk && <> · <code>{picked.pk}</code></>}</p>
            {picked.pk && (
              <div className="cluster">
                <Button variant="primary" size="sm" to={recordPath(picked.table, picked.pk)}>Open record</Button>
                {picked.id !== g.root && <Button size="sm" onClick={() => onStart(picked.table, picked.pk!)}>Start from here</Button>}
              </div>
            )}
            {Object.entries(picked.more).map(([key, n]) => {
              const [tb, col] = key.split('.')
              return (
                <p key={key} className="hint">
                  {fmtInt(n)} more {tb} {n === 1 ? 'record links' : 'records link'} here and {n === 1 ? 'is' : 'are'} not drawn.{' '}
                  {picked.pk && col && <Link to={filteredPath(tb, [`${col}:eq:${picked.pk}`])}>Open them</Link>}
                </p>
              )
            })}
            <Button variant="ghost" size="sm" onClick={() => onSel(null)}>Back to the summary</Button>
          </>
        ) : (
          <>
            <ul className="dbv-counts">
              {counts.map(([name, n]) => <li key={name}><Link to={tablePath(name)}>{name}</Link><span className="text-muted">{fmtInt(n)}</span></li>)}
            </ul>
            <p className="hint">Press a record in the graph to see it here.</p>
          </>
        )}
      </Card>
    </div>
  )
}
