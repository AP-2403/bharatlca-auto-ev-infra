// Schema diagram (/db/schema): every table as a box, every link as an arrow from the column that holds the
// reference to the table it refers to. Drawn from /db/schema, which reads the live database catalogue, so it
// cannot go out of date. Tables that others rest on stand on the left; boxes can be dragged, and the picture can
// be moved and zoomed. The list of links under the diagram says the same thing in words.
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from 'react'
import { Link } from 'react-router-dom'
import { db, tablePath, type DbRelation, type DbSchemaMap, type DbTable } from '../api/db'
import { ErrorNote, fmtInt, Segmented, Spinner, useLoad, useTitle } from './shared'
import { readMoved, savePositions, type Detail, type Pt } from './schemaPositions'

type Box = Pt & { w: number; h: number; rows: { name: string; type: string; pk: boolean; fk: string | null }[]; more: number }
type View = { x: number; y: number; k: number }

const W = 204, HEAD = 34, ROW = 22, GAP_X = 72, GAP_Y = 24, PAD = 20

/** What a box lists at each level of detail. */
function rowsOf(t: DbTable, detail: Detail): Pick<Box, 'rows' | 'more'> {
  const fk = new Map(t.foreign_keys.flatMap((f) => f.columns.map((c) => [c, f.table] as const)))
  const all = t.columns.map((c) => ({ name: c.name, type: c.type, pk: t.primary_key.includes(c.name), fk: fk.get(c.name) ?? null }))
  const rows = detail === 'all' ? all : detail === 'keys' ? all.filter((r) => r.pk || r.fk) : []
  return { rows, more: all.length - rows.length }
}
const heightOf = (b: Pick<Box, 'rows' | 'more'>, detail: Detail) => HEAD + b.rows.length * ROW + (detail !== 'all' && b.more > 0 ? ROW : 0) + 6

/** Columns of the picture: a table stands one column to the right of the furthest table it refers to. Within a
 *  column, tables are ordered to sit near the ones they link to (a few passes of the usual averaging). */
function layout(s: DbSchemaMap, detail: Detail): Record<string, Box> {
  const names = s.tables.map((t) => t.name)
  const out = new Map(names.map((n) => [n, new Set<string>()]))
  for (const r of s.relations) if (r.from_table !== r.to_table && out.has(r.from_table) && out.has(r.to_table)) out.get(r.from_table)!.add(r.to_table)
  const rank = new Map<string, number>()
  const visit = (n: string, path: Set<string>): number => {
    if (rank.has(n)) return rank.get(n)!
    if (path.has(n)) return 0 // a loop of references: break it here
    path.add(n)
    let r = 0
    for (const to of out.get(n)!) r = Math.max(r, visit(to, path) + 1)
    path.delete(n)
    rank.set(n, r)
    return r
  }
  names.forEach((n) => visit(n, new Set()))
  const linked = new Set(s.relations.flatMap((r) => [r.from_table, r.to_table]))
  const lone = names.filter((n) => !linked.has(n))

  const cols: string[][] = []
  for (const n of names) if (linked.has(n)) (cols[rank.get(n)!] ??= []).push(n)
  for (let i = 0; i < cols.length; i++) cols[i] ??= []
  if (!cols.length) cols.push([])
  const near = new Map(names.map((n) => [n, [] as string[]]))
  for (const r of s.relations) if (r.from_table !== r.to_table && near.has(r.from_table) && near.has(r.to_table)) { near.get(r.from_table)!.push(r.to_table); near.get(r.to_table)!.push(r.from_table) }
  const at = new Map<string, number>()
  const place = () => cols.forEach((c) => c.forEach((n, i) => at.set(n, c.length > 1 ? i / (c.length - 1) : 0.5)))
  place()
  for (let pass = 0; pass < 6; pass++) {
    const order = pass % 2 ? [...cols.keys()].reverse() : [...cols.keys()]
    for (const ci of order) {
      const mean = (n: string) => { const ns = near.get(n)!; return ns.length ? ns.reduce((a, m) => a + at.get(m)!, 0) / ns.length : at.get(n)! }
      const m = new Map(cols[ci].map((n) => [n, mean(n)]))
      cols[ci].sort((a, b) => m.get(a)! - m.get(b)! || a.localeCompare(b))
      place()
    }
  }

  const byName = new Map(s.tables.map((t) => [t.name, t]))
  const sized = new Map(names.map((n) => { const r = rowsOf(byName.get(n)!, detail); return [n, { ...r, h: heightOf(r, detail) }] }))
  const high = (c: string[]) => c.reduce((a, n) => a + sized.get(n)!.h, 0) + Math.max(0, c.length - 1) * GAP_Y
  // a table with no link at all goes under the shortest column, so it does not widen the picture
  for (const n of lone) cols.reduce((a, c) => (high(c) < high(a) ? c : a)).push(n)
  const colH = cols.map(high)
  const tall = Math.max(0, ...colH)
  const boxes: Record<string, Box> = {}
  cols.forEach((c, ci) => {
    let y = PAD + (tall - colH[ci]) / 2
    for (const n of c) {
      const z = sized.get(n)!
      boxes[n] = { x: PAD + ci * (W + GAP_X), y, w: W, h: z.h, rows: z.rows, more: z.more }
      y += z.h + GAP_Y
    }
  })
  return boxes
}

export default function DbSchema() {
  useTitle('Schema')
  const res = useLoad('schema', db.schema)
  if (res.error) return <div className="db-page"><ErrorNote error={res.error} /></div>
  if (!res.data) return <div className="db-page"><Spinner label="Reading the schema" /></div>
  return <Diagram s={res.data} />
}

function Diagram({ s }: { s: DbSchemaMap }) {
  // the level and the boxes moved at that level change together, so a drag is never saved under another level
  const [pos, setPos] = useState<{ detail: Detail; moved: Record<string, Pt> }>(() => ({ detail: 'keys', moved: readMoved('keys') }))
  const { detail, moved } = pos
  const setMoved = (f: (m: Record<string, Pt>) => Record<string, Pt>) => setPos((p) => ({ ...p, moved: f(p.moved) }))
  const [sel, setSel] = useState<string | null>(null)
  const [hover, setHover] = useState<string | null>(null)
  const [view, setView] = useState<View>({ x: 0, y: 0, k: 1 })
  const frame = useRef<HTMLDivElement>(null)
  const fitted = useRef(false)

  const base = useMemo(() => layout(s, detail), [s, detail])
  const boxes = useMemo(() => {
    const b: Record<string, Box> = {}
    for (const [n, box] of Object.entries(base)) b[n] = moved[n] ? { ...box, ...moved[n] } : box
    return b
  }, [base, moved])
  const extent = useMemo(() => {
    const all = Object.values(boxes)
    const x0 = Math.min(...all.map((b) => b.x)) - PAD, y0 = Math.min(...all.map((b) => b.y)) - PAD
    return { x: x0, y: y0, w: Math.max(...all.map((b) => b.x + b.w)) + PAD - x0, h: Math.max(...all.map((b) => b.y + b.h)) + PAD - y0 }
  }, [boxes])

  const fit = useCallback(() => {
    const el = frame.current
    if (!el || !extent.w) return
    const k = Math.min(1.2, Math.max(0.2, Math.min(el.clientWidth / extent.w, el.clientHeight / extent.h))) // 0.2: the whole diagram fits a phone
    setView({ k, x: (el.clientWidth - extent.w * k) / 2 - extent.x * k, y: (el.clientHeight - extent.h * k) / 2 - extent.y * k })
  }, [extent])
  useEffect(() => { if (!fitted.current && frame.current?.clientWidth) { fitted.current = true; fit() } }, [fit])

  const zoom = useCallback((factor: number, cx?: number, cy?: number) => {
    setView((v) => {
      const el = frame.current
      const px = cx ?? (el ? el.clientWidth / 2 : 0), py = cy ?? (el ? el.clientHeight / 2 : 0)
      const k = Math.min(2.5, Math.max(0.2, v.k * factor))
      // keep the point under the pointer where it is
      return { k, x: px - ((px - v.x) / v.k) * k, y: py - ((py - v.y) / v.k) * k }
    })
  }, [])
  // pinch, or the wheel with Ctrl/⌘, zooms; a plain wheel still scrolls the page
  useEffect(() => {
    const el = frame.current
    if (!el) return
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return
      e.preventDefault()
      const r = el.getBoundingClientRect()
      zoom(Math.exp(-e.deltaY * 0.01), e.clientX - r.left, e.clientY - r.top)
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => el.removeEventListener('wheel', wheel)
  }, [zoom])

  // one drag at a time: the background (moves the picture) or a box (moves the table)
  const drag = useRef<{ id: number; table: string | null; sx: number; sy: number; ox: number; oy: number; far: boolean } | null>(null)
  const down = (e: RPointerEvent, table: string | null) => {
    if (e.button !== 0) return
    e.stopPropagation()
    const o = table ? boxes[table] : view
    drag.current = { id: e.pointerId, table, sx: e.clientX, sy: e.clientY, ox: o.x, oy: o.y, far: false }
    frame.current?.setPointerCapture(e.pointerId)
  }
  const move = (e: RPointerEvent) => {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    const dx = e.clientX - d.sx, dy = e.clientY - d.sy
    if (!d.far && Math.hypot(dx, dy) < 4) return
    d.far = true
    if (d.table) setMoved((m) => ({ ...m, [d.table!]: { x: d.ox + dx / view.k, y: d.oy + dy / view.k } }))
    else setView((v) => ({ ...v, x: d.ox + dx, y: d.oy + dy }))
  }
  const up = (e: RPointerEvent) => {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    drag.current = null
    frame.current?.releasePointerCapture(e.pointerId)
    if (!d.far) setSel(d.table === sel ? null : d.table) // a click, not a drag
  }
  // saved a moment after the last move, not on every pixel of a drag; at once when the level changes or the page closes
  const latest = useRef(pos)
  useEffect(() => {
    latest.current = pos
    const id = setTimeout(() => savePositions(pos.detail, pos.moved), 300)
    return () => clearTimeout(id)
  }, [pos])
  useEffect(() => () => savePositions(latest.current.detail, latest.current.moved), [])
  const changeDetail = (d: Detail) => {
    if (d === detail) return
    savePositions(detail, moved)
    setPos({ detail: d, moved: readMoved(d) })
    fitted.current = false
  }

  const focus = hover ?? sel
  const lit = useMemo(() => {
    if (!focus) return null
    const set = new Set([focus])
    for (const r of s.relations) { if (r.from_table === focus) set.add(r.to_table); if (r.to_table === focus) set.add(r.from_table) }
    return set
  }, [focus, s])
  const picked = sel ? s.tables.find((t) => t.name === sel) : null
  const hasMoved = Object.keys(moved).length > 0

  return (
    <div className="db-page db-schema-page">
      <div className="db-head">
        <div>
          <h1>Schema</h1>
          <p className="db-sub">
            {s.tables.length} tables and {s.relations.length} links, read from the live database. An arrow runs from a column to the table it refers to; the tables everything rests on stand on the left. Click a table for details.
          </p>
        </div>
        <div className="db-head-tools">
          <Segmented label="Columns shown" value={detail} onChange={changeDetail}
            options={[{ value: 'none', label: 'Names' }, { value: 'keys', label: 'Keys' }, { value: 'all', label: 'All columns' }]} />
          <div className="db-seg" role="group" aria-label="Zoom">
            <button type="button" onClick={() => zoom(1 / 1.25)} aria-label="Zoom out">−</button>
            <button type="button" onClick={fit}>Fit</button>
            <button type="button" onClick={() => zoom(1.25)} aria-label="Zoom in">+</button>
          </div>
          <button type="button" className="db-btn" disabled={!hasMoved} onClick={() => { setMoved(() => ({})); fitted.current = false }}>Reset layout</button>
        </div>
      </div>

      <div className="db-er-wrap">
        <div className="db-er" ref={frame} onPointerDown={(e) => down(e, null)} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
          <svg width="100%" height="100%" role="img" aria-label={`Diagram of ${s.tables.length} tables and the ${s.relations.length} links between them. The same links are listed below the diagram.`}>
            <defs>
              <marker id="er-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" className="er-head" /></marker>
              <marker id="er-arrow-on" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" className="er-head on" /></marker>
            </defs>
            <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
              {s.relations.map((r) => {
                const on = !!focus && (r.from_table === focus || r.to_table === focus)
                return <path key={r.name} d={edge(r, boxes)} className={`er-edge${on ? ' on' : focus ? ' dim' : ''}`} markerEnd={`url(#er-arrow${on ? '-on' : ''})`} />
              })}
              {s.tables.map((t) => {
                const b = boxes[t.name]
                const cls = `er-box${sel === t.name ? ' sel' : ''}${lit && !lit.has(t.name) ? ' dim' : ''}${t.rows ? '' : ' empty'}`
                return (
                  <g key={t.name} className={cls} transform={`translate(${b.x} ${b.y})`} tabIndex={0} role="button"
                    aria-label={`${t.name}, ${t.rows} records${t.foreign_keys.length ? `, refers to ${[...new Set(t.foreign_keys.map((f) => f.table))].join(', ')}` : ''}`}
                    aria-pressed={sel === t.name}
                    onPointerDown={(e) => down(e, t.name)} onPointerEnter={() => setHover(t.name)} onPointerLeave={() => setHover(null)}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setSel(sel === t.name ? null : t.name) } }}>
                    <rect className="er-body" width={b.w} height={b.h} rx={8} />
                    <path className="er-top" d={`M0 ${HEAD}V8a8 8 0 0 1 8-8H${b.w - 8}a8 8 0 0 1 8 8V${HEAD}z`} />
                    <text className="er-name" x={12} y={22}>{t.name}</text>
                    <text className="er-count" x={b.w - 12} y={22} textAnchor="end">{fmtInt(t.rows)}</text>
                    {b.rows.map((c, i) => (
                      <g key={c.name} transform={`translate(0 ${HEAD + i * ROW})`}>
                        <text className={`er-col${c.pk ? ' pk' : ''}`} x={12} y={16}>{clip(c.name, c.fk ? 15 : 19)}</text>
                        <text className="er-type" x={b.w - 12} y={16} textAnchor="end">{c.pk ? 'key' : c.fk ? `→ ${clip(c.fk, 10)}` : clip(c.type, 9)}</text>
                      </g>
                    ))}
                    {detail !== 'all' && b.more > 0 && <text className="er-more" x={12} y={HEAD + b.rows.length * ROW + 16}>{detail === 'none' ? `${b.more} columns` : `+ ${b.more} more`}</text>}
                  </g>
                )
              })}
            </g>
          </svg>
          <p className="db-er-help">Drag to move or rearrange. Pinch or {isMac ? '⌘' : 'Ctrl'} + scroll to zoom.</p>
        </div>

        {picked && (
          <aside className="db-panel db-er-side" aria-label={`Table ${picked.name}`}>
            <button type="button" className="db-er-close" onClick={() => setSel(null)} aria-label="Close">×</button>
            <TableCard t={picked} relations={s.relations} onPick={setSel} />
          </aside>
        )}
      </div>

      <section>
        <h2>All links</h2>
        <div className="db-grid-wrap">
          <table className="db-grid plain">
            <thead><tr><th>From</th><th>Column</th><th>Refers to</th><th>Column</th></tr></thead>
            <tbody>
              {[...s.relations].sort((a, b) => a.from_table.localeCompare(b.from_table) || a.from_columns.join().localeCompare(b.from_columns.join())).map((r) => (
                <tr key={r.name}>
                  <td><Link to={tablePath(r.from_table)}>{r.from_table}</Link></td>
                  <td><code>{r.from_columns.join(', ')}</code></td>
                  <td><Link to={tablePath(r.to_table)}>{r.to_table}</Link></td>
                  <td><code>{r.to_columns.join(', ')}</code></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)
const clip = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s)

/** Path of one link: from the row of the referring column (or the box, when that row is not listed) to the
 *  nearer side of the table it refers to. */
function edge(r: DbRelation, boxes: Record<string, Box>): string {
  const a = boxes[r.from_table], b = boxes[r.to_table]
  if (!a || !b) return ''
  const rowY = (box: Box, col: string | undefined) => {
    const i = col ? box.rows.findIndex((c) => c.name === col) : -1
    return box.y + (i >= 0 ? HEAD + i * ROW + ROW / 2 : HEAD / 2)
  }
  const y1 = rowY(a, r.from_columns[0]), y2 = rowY(b, r.to_columns[0])
  if (r.from_table === r.to_table) { // a table that refers to itself: a loop on its right side
    const x = a.x + a.w
    return `M${x} ${y1}C${x + 46} ${y1} ${x + 46} ${y2} ${x} ${y2}`
  }
  const aMid = a.x + a.w / 2, bMid = b.x + b.w / 2
  if (Math.abs(aMid - bMid) < W * 0.75) { // one above the other: go round the same side
    const right = aMid <= bMid
    const x1 = right ? a.x + a.w : a.x, x2 = right ? b.x + b.w : b.x
    const out = (right ? 1 : -1) * 52
    return `M${x1} ${y1}C${x1 + out} ${y1} ${x2 + out} ${y2} ${x2} ${y2}`
  }
  const leftward = bMid < aMid
  const x1 = leftward ? a.x : a.x + a.w, x2 = leftward ? b.x + b.w : b.x
  const bend = Math.max(36, Math.abs(x2 - x1) / 2) * (leftward ? -1 : 1)
  return `M${x1} ${y1}C${x1 + bend} ${y1} ${x2 - bend} ${y2} ${x2} ${y2}`
}

function TableCard({ t, relations, onPick }: { t: DbTable; relations: DbRelation[]; onPick: (name: string) => void }) {
  const out = relations.filter((r) => r.from_table === t.name)
  const into = relations.filter((r) => r.to_table === t.name)
  const jump = (name: string) => <button type="button" className="db-link" onClick={() => onPick(name)}>{name}</button>
  return (
    <>
      <h2>{t.kind}</h2>
      <p className="db-graph-name"><code>{t.name}</code></p>
      {t.description && <p>{t.description}</p>}
      <p className="db-muted">{fmtInt(t.rows)} {t.rows === 1 ? 'record' : 'records'} · {t.columns.length} columns{t.primary_key.length ? <> · key <code>{t.primary_key.join(', ')}</code></> : null}</p>
      <div className="db-graph-actions">
        <Link className="db-btn primary" to={tablePath(t.name)}>Open table</Link>
        <Link className="db-btn" to={`${tablePath(t.name)}?view=schema`}>Columns and rules</Link>
        <Link className="db-btn" to={`/db/query?${new URLSearchParams({ sql: `SELECT *\nFROM ${t.name}\nLIMIT 100` })}`}>Query it</Link>
      </div>
      {out.length > 0 && (
        <>
          <h3>Refers to</h3>
          <ul className="db-list plain">{out.map((r) => <li key={r.name}><span><code>{r.from_columns.join(', ')}</code> → {jump(r.to_table)}</span></li>)}</ul>
        </>
      )}
      {into.length > 0 && (
        <>
          <h3>Referred to by</h3>
          <ul className="db-list plain">{into.map((r) => <li key={r.name}><span>{jump(r.from_table)} <code>.{r.from_columns.join(', ')}</code></span></li>)}</ul>
        </>
      )}
      {out.length + into.length === 0 && <p className="db-muted">This table has no links to other tables.</p>}
    </>
  )
}
