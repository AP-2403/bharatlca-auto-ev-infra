// Charts > Chart builder: any table, grouped by one or two columns, counted or measured. The choices live in the
// address, so a chart can be shared as a link. Columns are offered and titled in plain words (chartText.columnLabel).
import { useCallback, useMemo, useState } from 'react'
import { Link, useNavigate, useOutletContext, useSearchParams } from 'react-router-dom'
import { db, filteredPath, type DbColumn, type DbTable, type StatsQuery } from '../../api/db'
import { EmptyNote, ErrorNote, Field, Loading, Segmented, Select, TextInput } from '../../components'
import { useLoad } from '../../hooks'
import { bucketLabel, fmtInt } from '../../lib/format'
import { columnLabel, fmtValue, keyText } from '../chartText'
import { Bars, ChartCard, Heat, Line, Stacked, type Datum, type Part } from '../DbChart'
import type { DbOutlet } from '../shared'
import { eq, narrowed, num } from './common'

const MEASURES: { value: NonNullable<StatsQuery['measure']>; label: string; needs: 'none' | 'any' | 'number' }[] = [
  { value: 'count', label: 'Number of records', needs: 'none' },
  { value: 'count_distinct', label: 'Number of different values of', needs: 'any' },
  { value: 'sum', label: 'Sum of', needs: 'number' },
  { value: 'avg', label: 'Average of', needs: 'number' },
  { value: 'min', label: 'Smallest', needs: 'number' },
  { value: 'max', label: 'Largest', needs: 'number' },
]
const BUCKETS = ['day', 'week', 'month', 'quarter', 'year'] as const
const BUCKET_LABEL: Record<string, string> = { day: 'Day', week: 'Week', month: 'Month', quarter: 'Quarter', year: 'Year' }
const TOPS = ['10', '25', '50', '100']
type Form = 'bars' | 'columns' | 'line' | 'heat' | 'stacked'
const HEAT_MAX = { x: 24, y: 30 }

/** Choices for a list of columns: their plain names, with the column's own name added where two read alike. */
function columnOptions(cols: DbColumn[]) {
  const seen = new Map<string, number>()
  for (const c of cols) seen.set(columnLabel(c.name), (seen.get(columnLabel(c.name)) ?? 0) + 1)
  return cols.map((c) => ({ value: c.name, label: seen.get(columnLabel(c.name))! > 1 ? `${columnLabel(c.name)} (${c.name})` : columnLabel(c.name) }))
}

export default function Builder() {
  const { tables } = useOutletContext<DbOutlet>()
  const [params, setParams] = useSearchParams()
  const withRows = useMemo(() => tables.filter((t) => t.rows > 0), [tables])
  const table = withRows.find((t) => t.name === params.get('table'))?.name ?? (withRows.find((t) => t.name === 'process') ?? withRows[0])?.name ?? ''
  const loaded = useLoad(table ? `viz-table:${table}` : null, (signal) => db.table(table, signal))
  // the previous table's definition, kept while the next loads, would chart the old table once more: not used
  const def = loaded.data?.name === table ? loaded.data : null
  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(patch)) { if (v === null || v === '') next.delete(k); else next.set(k, v) }
    setParams(next, { replace: true })
  }
  const [text, setText] = useState(params.get('q') ?? '')

  return (
    <>
      <div className="dbv-controls">
        <Field label="Table">
          <Select value={table} onChange={(v) => { setText(''); setParams({ tab: 'builder', table: v }, { replace: true }) }}
            options={withRows.map((t) => ({ value: t.name, label: `${t.name} (${fmtInt(t.rows)})` }))} />
        </Field>
        {def && <BuilderControls t={def} params={params} set={set} text={text} setText={setText} />}
      </div>
      {loaded.error ? <ErrorNote error={loaded.error} onRetry={loaded.reload} /> : !def ? <Loading label="Reading the table" /> : <BuilderChart t={def} params={params} set={set} />}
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
      <Field label="Group by">
        <Select value={p.g1?.name ?? ''} onChange={(v) => set({ by: v, form: null })} options={columnOptions(p.groupable)} />
      </Field>
      <Field label="Then by">
        <Select value={p.g2?.name ?? ''} onChange={(v) => set({ then: v || null, form: null })}
          options={[{ value: '', label: 'Nothing' }, ...columnOptions(p.groupable.filter((c) => c.name !== p.g1?.name))]} />
      </Field>
      <Field label="Measure">
        <Select value={p.measure.value} onChange={(v) => set({ measure: v === 'count' ? null : v, of: null })}
          options={MEASURES.map((m) => ({ value: m.value, label: `${m.label}${m.needs === 'none' ? '' : ' …'}`, disabled: m.needs === 'number' && p.numbers.length === 0 }))} />
      </Field>
      {p.measure.needs !== 'none' && (
        <Field label="Column">
          <Select value={p.column?.name ?? ''} onChange={(v) => set({ of: v })} options={columnOptions(pool)} />
        </Field>
      )}
      {p.dated && (
        <Field label={`Dates by${p.india ? ' (India time)' : ''}`} help={p.india ? 'Days, weeks and months are counted in India time (IST, UTC+05:30).' : undefined} quietHelp>
          <Select value={p.bucket ?? 'month'} onChange={(v) => set({ bucket: v })} options={BUCKETS.map((b) => ({ value: b, label: BUCKET_LABEL[b] }))} />
        </Field>
      )}
      {!p.g2 && (
        <Field label="Show">
          <Select value={p.top} onChange={(v) => set({ top: v === '25' ? null : v })} options={TOPS.map((n) => ({ value: n, label: `The top ${n}` }))} />
        </Field>
      )}
      <form className="dbv-controls__search" onSubmit={(e) => { e.preventDefault(); set({ q: text.trim() || null }) }}>
        <Field label="Only records containing">
          <TextInput type="search" value={text} onChange={setText} onBlur={() => text.trim() !== p.q && set({ q: text.trim() || null })} placeholder="Any text" maxLength={200} />
        </Field>
      </form>
    </>
  )
}

function BuilderChart({ t, params, set }: { t: DbTable; params: URLSearchParams; set: (patch: Record<string, string | null>) => void }) {
  const go = useNavigate()
  const p = useMemo(() => plan(t, params), [t, params])
  const [group, names] = useMemo(() => {
    const g = [p.g1?.name, p.g2?.name].filter((s): s is string => !!s)
    return [g, g.map(columnLabel)] as const
  }, [p])
  const timeFirst = p.g1?.category === 'datetime'
  const ordered = timeFirst || p.g1?.category === 'number' || p.g1?.category === 'boolean'
  const query: StatsQuery = {
    table: t.name, group_by: group, measure: p.measure.value, column: p.column?.name, bucket: p.bucket, q: p.q || undefined,
    order: p.g2 || ordered ? 'key' : 'value', limit: p.g2 ? 1000 : timeFirst ? 366 : Number(p.top),
  }
  const res = useLoad(group.length ? `viz-build:${JSON.stringify(query)}` : null, (signal) => db.stats(query, signal))
  const s = res.data

  const g1Date = p.g1?.category === 'datetime'
  const g2Date = p.g2?.category === 'datetime'
  const bucket = p.bucket
  const isDate = (i: number) => (i === 0 ? g1Date : g2Date)
  const text = useCallback(
    (k: unknown, i: number) => ((i === 0 ? g1Date : g2Date) && typeof k === 'string' && bucket ? bucketLabel(k, bucket) : keyText(k)),
    [g1Date, g2Date, bucket],
  )
  const what = p.measure.needs === 'none' ? 'records' : `${p.measure.label.toLowerCase()} ${columnLabel(p.column?.name ?? '').toLowerCase()}`
  /** records of one group: an exact filter per key. None for a date bucket (a range, which the table browser's
   *  filters cannot express), nor for a key that has no exact filter (exactFilter: cut-short text, some JSON). */
  const target = (keys: unknown[]): string | null => {
    if (keys.some((_, i) => isDate(i))) return null
    return narrowed(t.name, keys.map((k, i) => eq(group[i], k, (i === 0 ? p.g1 : p.g2)?.category)), p.q || undefined)
  }

  const g2 = p.g2
  const one = useMemo(() => {
    if (!s || g2) return null
    const rows = s.rows.filter((r) => Number.isFinite(num(r.value)))
    return { rows, data: rows.map((r) => ({ label: text(r.keys[0], 0), value: num(r.value) })) as Datum[] }
  }, [s, g2, text])

  const two = useMemo(() => {
    if (!s || !g2) return null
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
  }, [s, g2, text])

  const heatValue = useCallback((x: number, y: number) => (two ? two.get(two.x[x][0], two.y[y][0]) : 0), [two])
  const xLabels = useMemo(() => two?.x.map((e) => e[0]) ?? [], [two])
  const yLabels = useMemo(() => two?.y.map((e) => e[0]) ?? [], [two])
  // parts: at most four colours, so the smallest are folded into one gray "Other"
  const thenName = names[1]
  const stack = useMemo(() => {
    if (!two || !thenName) return null
    const ranked = [...two.every].sort((a, b) => b[1].total - a[1].total)
    const top = new Set(ranked.slice(0, ranked.length > 4 ? 3 : 4).map((e) => e[0]))
    // the largest parts are named, in the order of their own scale (1, 2, 3, not by size); the rest are folded
    const named = two.every.filter((e) => top.has(e[0]))
    const folded = ranked.filter((e) => !top.has(e[0]))
    const parts: (Part & { key?: unknown })[] = named.map(([name, v]) => ({ name: `${thenName}: ${name}`, key: v.key, values: two.y.map(([yl]) => two.get(name, yl)) }))
    if (folded.length) parts.push({ name: `Other (${folded.length})`, rest: true, values: two.y.map(([yl]) => folded.reduce((a, [xl]) => a + two.get(xl, yl), 0)) })
    return parts
  }, [two, thenName])

  if (res.error) return <ErrorNote error={res.error} onRetry={res.reload} />
  if (!s) return <Loading label="Counting" />
  if (s.rows.length === 0) return <EmptyNote boxed title="No records match." hint={p.q ? 'Try other words in “Only records containing”, or clear it.' : undefined} />

  const additive = p.measure.value === 'count' || p.measure.value === 'sum'
  const forms: { value: Form; label: string }[] = p.g2
    ? [{ value: 'heat', label: 'Grid' }, ...(additive ? [{ value: 'stacked' as Form, label: 'Stacked bars' }] : [])]
    : [{ value: 'bars', label: 'Bars' }, { value: 'columns', label: 'Columns' }, ...(ordered ? [{ value: 'line' as Form, label: 'Line' }] : [])]
  const auto: Form = p.g2 ? 'heat' : timeFirst && (one?.data.length ?? 0) > 1 ? 'line' : ordered && (one?.data.length ?? 0) <= 16 ? 'columns' : 'bars'
  const form = forms.find((f) => f.value === params.get('form'))?.value ?? auto
  const title = `${p.measure.needs === 'none' ? 'Records' : `${p.measure.label} ${columnLabel(p.column?.name ?? '').toLowerCase()}`} by ${names.map((n) => n.toLowerCase()).join(' and ')}`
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
      tools={<Segmented label="Chart form" size="sm" value={form} options={forms} onChange={(v) => set({ form: v === auto ? null : v })} />}
      note={note}
      table={one ? {
        head: [names[0], what.charAt(0).toUpperCase() + what.slice(1)],
        rows: one.rows.map((r, i) => { const to = target([r.keys[0]]); return [to ? <Link to={to}>{one.data[i].label}</Link> : one.data[i].label, fmtValue(one.data[i].value)] }),
      } : two ? {
        head: [`${names[0]} \\ ${names[1]}`, ...two.x.map((e) => e[0])],
        rows: two.y.map(([yl, yv]) => [yl, ...two.x.map(([xl, xv]) => {
          const v = two.cell.get(`${xl}\u0000${yl}`)
          if (v === undefined) return ''
          const to = target([yv.key, xv.key])
          return to ? <Link key={xl} to={to}>{fmtValue(v)}</Link> : fmtValue(v)
        })]),
      } : undefined}>
      <div className={res.loading ? 'is-stale' : undefined}>
        {one && form === 'line' ? <Line data={one.data} measure={what} onPick={pickOne} />
          : one ? <Bars data={one.data} layout={form === 'columns' ? 'columns' : 'rows'} measure={what} onPick={pickOne} />
            : two && form === 'stacked' && stack ? (
              <Stacked labels={yLabels} parts={stack} measure={what}
                onPick={(i, k) => { const part = stack[k]; if (part.rest) return; const to = target([two.y[i][1].key, part.key]); if (to) go(to) }} />
            ) : two ? (
              <Heat xLabels={xLabels} yLabels={yLabels} value={heatValue} measure={what} xName={names[1]?.toLowerCase()}
                onPick={(x, y) => { const to = target([two.y[y][1].key, two.x[x][1].key]); if (to) go(to) }} />
            ) : null}
      </div>
    </ChartCard>
  )
}
