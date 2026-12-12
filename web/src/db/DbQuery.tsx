// Query console (/db/query): write one read-only SQL query, run it, read the result as a table, a chart or JSON.
// The server decides what may run (api/dbexplorer.py: one SELECT, read-only login, 5 s limit); this screen only
// sends the text and shows what comes back, including the place of an error in the query.
// The query lives in the address (?sql=…), so a result can be shared as a link; the text being written is also kept
// in this browser tab, so a sign-in that ends mid-work does not lose it.
// An account (not a guest) can also save queries by name (/me/queries) and open them again from the Saved panel or
// from Settings (?saved=<id> loads one without running it). The row limit starts at the person's own default
// (settings/prefs.ts query_limit).
import { useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { me, type SavedQuery } from '../api/account'
import { db, type DbQueryError, type DbQueryResult, type DbSchemaMap, type QueryOutcome } from '../api/db'
import { useAuth } from '../auth/useAuth'
import { Button, EmptyNote, ErrorNote, Field, Loading, Msg, PageShell, Segmented, Select, TextInput } from '../components'
import { useAction, useLoad } from '../hooks'
import { fmtCount, fmtInt, fmtWhen, plain } from '../lib/format'
import { fmtCell, fmtValue, keyText, nameLike } from './chartText'
import { Bars, ChartCard, Line, type Datum } from './DbChart'
import { Json, Value } from './shared'
import './work.css'

const STARTER = `SELECT id, name, tech_route, year
FROM process
ORDER BY name
LIMIT 50`
const LIMITS = [100, 500, 1000]
const HISTORY_KEY = 'bharatlca.db.queries'
const DRAFT_KEY = 'bharatlca.db.query-draft'
const HISTORY_MAX = 30
/** Longer queries are not put in the address: very long links are cut by mail and chat programs. */
const LINK_MAX = 4000

type Past = { sql: string; at: string; ok: boolean; rows?: number; ms?: number }
type Run = ({ sql: string; outcome: QueryOutcome } | { sql: string; failed: Error }) & { n: number }
type View = 'table' | 'chart' | 'json'
type Side = 'examples' | 'tables' | 'history' | 'saved'

function readHistory(): Past[] {
  try {
    const v = JSON.parse(localStorage.getItem(HISTORY_KEY) ?? '[]') as unknown
    return Array.isArray(v) ? (v as Past[]).filter((p) => p && typeof p.sql === 'string' && typeof p.at === 'string').slice(0, HISTORY_MAX) : []
  } catch { return [] }
}
function writeHistory(list: Past[]) {
  try { localStorage.setItem(HISTORY_KEY, JSON.stringify(list)) } catch { /* private mode or full: history is a convenience */ }
}
function readDraft(): string | null {
  try { return sessionStorage.getItem(DRAFT_KEY) } catch { return null }
}
function writeDraft(sql: string) {
  try { sessionStorage.setItem(DRAFT_KEY, sql) } catch { /* storage blocked: the address still holds what was run */ }
}

export default function DbQuery() {
  const [params, setParams] = useSearchParams()
  const info = useLoad('info', (signal) => db.info(signal))
  const examples = useLoad('query-examples', (signal) => db.examples(signal))
  const schema = useLoad('schema', (signal) => db.schema(signal))

  const { isAccount, prefs, loading: authLoading } = useAuth()
  const [savedN, setSavedN] = useState(0)
  const saved = useLoad(isAccount ? `saved-queries-${savedN}` : null, () => me.queries())
  const limits = useMemo(() => [...new Set([...LIMITS, prefs.query_limit])].sort((a, b) => a - b).map(String), [prefs.query_limit])

  const [sql, setSqlState] = useState(() => params.get('sql') ?? readDraft() ?? STARTER)
  const setSql = useCallback((s: string) => { setSqlState(s); writeDraft(s) }, [])
  // the person's default (it arrives with their account, or changes in Settings) until they pick another here
  const [limitPick, setLimitPick] = useState<string | null>(null)
  const limit = limitPick ?? String(prefs.query_limit)
  const [run, setRun] = useState<Run | null>(null)
  const [busy, setBusy] = useState(false)
  const [view, setView] = useState<View>('table')
  const [side, setSide] = useState<Side>('examples')
  const [past, setPast] = useState<Past[]>(readHistory)
  const [jump, setJump] = useState<{ at: number; n: number } | null>(null)
  const live = useRef<AbortController | null>(null)
  const editor = useRef<EditorHandle>(null)

  const execute = useCallback(async (text: string, rows = Number(limit)) => {
    if (!text.trim()) return
    live.current?.abort()
    const ctl = new AbortController()
    live.current = ctl
    setBusy(true)
    try {
      const outcome = await db.query(text, rows, ctl.signal)
      if (ctl.signal.aborted) return
      setRun({ sql: text, outcome, n: Date.now() })
      const entry: Past = outcome.ok
        ? { sql: text, at: new Date().toISOString(), ok: true, rows: outcome.result.row_count, ms: outcome.result.elapsed_ms }
        : { sql: text, at: new Date().toISOString(), ok: false }
      setPast((list) => { const next = [entry, ...list.filter((p) => p.sql !== text)].slice(0, HISTORY_MAX); writeHistory(next); return next })
    } catch (e) {
      if (ctl.signal.aborted) return
      setRun({ sql: text, failed: e instanceof Error ? e : new Error(String(e)), n: Date.now() })
    } finally {
      if (live.current === ctl) { live.current = null; setBusy(false) }
    }
  }, [limit])

  /** Run what is in the editor and put it in the address. */
  const submit = (text = sql) => {
    if (!text.trim()) return
    const next = new URLSearchParams(params)
    if (text.length <= LINK_MAX) next.set('sql', text)
    else next.delete('sql')
    next.delete('example')
    setParams(next, { replace: true })
    void execute(text)
  }
  const load = (text: string, andRun: boolean) => {
    setSql(text)
    if (andRun) submit(text)
    else editor.current?.focus()
  }
  const cancel = () => { live.current?.abort(); live.current = null; setBusy(false) }

  // a shared link runs on arrival: ?sql=… or ?example=<id>. Safe to do unasked, since the console can only read.
  // (A saved query or an example arrives with its list, so this follows those loads: it syncs with them.)
  const arrived = useRef(false)
  useEffect(() => {
    if (arrived.current) return
    const shared = params.get('sql')
    // oxlint-disable-next-line react-hooks/set-state-in-effect -- the address is the outside system this follows
    if (shared) { arrived.current = true; void execute(shared); return }
    const savedId = Number(params.get('saved'))
    if (savedId) {
      if (authLoading) return                       // not yet known whether this is an account
      const q = saved.data?.find((x) => x.id === savedId)
      if (q) { arrived.current = true; setSql(q.sql); editor.current?.focus() }
      else if (saved.data || saved.error || !isAccount) arrived.current = true
      return
    }
    const id = params.get('example')
    if (!id) { arrived.current = true; return }
    const ex = examples.data?.find((e) => e.id === id)
    if (ex) { arrived.current = true; setSql(ex.sql); void execute(ex.sql) }
    else if (examples.data || examples.error) arrived.current = true
  }, [params, examples.data, examples.error, execute, saved.data, saved.error, isAccount, authLoading, setSql])
  // leaving the page stops a running query. (In development React mounts twice: the shared link must then run again.)
  useEffect(() => () => { live.current?.abort(); arrived.current = false }, [])

  const error = run && 'outcome' in run && !run.outcome.ok ? run.outcome.error : null
  // the position belongs to the text that was run: once the query is edited it no longer points at anything
  const errorAt = error && run?.sql === sql && typeof error.position === 'number' ? error.position : null
  const result = run && 'outcome' in run && run.outcome.ok ? run.outcome.result : null
  const q = info.data?.query

  return (
    <PageShell title="Query" width="wide" align="start" className="dbw dbq"
      intro={<>Ask the database directly in SQL. It can only read: one SELECT at a time{q && <>, stopped after {q.timeout_s} seconds, up to {fmtInt(q.max_rows)} rows</>}.</>}>
      <div className="dbq-layout">
        <div className="dbq-editor">
          <SqlEditor ref={editor} value={sql} onChange={setSql} onRun={() => submit()} errorAt={errorAt} jump={jump} maxLength={q?.max_chars} />
          <div className="dbq-bar">
            <div className="dbq-bar__run">
              {busy
                ? <Button onClick={cancel}>Stop</Button>
                : <Button variant="primary" onClick={() => submit()} disabled={!sql.trim()}>Run</Button>}
              <label className="dbw-inline">
                <span>Rows</span>
                <Select width="auto" value={limit} onChange={setLimitPick} options={limits.map((n) => ({ value: n, label: `up to ${fmtInt(Number(n))}` }))} />
              </label>
              {busy && <Loading inline label="Running" />}
            </div>
            <div className="dbq-bar__more">
              {isAccount && <SaveQuery sql={sql} list={saved.data ?? []} onSaved={() => { setSavedN((x) => x + 1); setSide('saved') }} />}
              <CopyLink sql={sql} />
              <Button onClick={() => { setSql(''); editor.current?.focus() }} disabled={!sql}>Clear</Button>
            </div>
          </div>
        </div>

        <div className={busy ? 'dbq-results is-stale' : 'dbq-results'} aria-live="polite">
          {!run ? <p className="text-muted dbq-idle">Run the query, or pick one of the examples.</p>
            : 'failed' in run ? <ErrorNote error={run.failed} onRetry={() => void execute(run.sql)} />
              : error ? <QueryError e={error} canJump={errorAt !== null} onJump={() => setJump({ at: errorAt!, n: Date.now() })} />
                : result ? <Result key={run.n} r={result} view={view} setView={setView} /> : null}
        </div>

        <aside className="card dbq-side" aria-label="Examples, tables and history">
          <Segmented label="Side panel" size="sm" value={side} onChange={setSide}
            options={[{ value: 'examples', label: 'Examples' }, { value: 'tables', label: 'Tables' }, { value: 'history', label: 'History' },
              ...(isAccount ? [{ value: 'saved' as Side, label: 'Saved' }] : [])]} />
          <div className="dbq-side__body">
            {side === 'examples' ? (
              examples.error ? <ErrorNote error={examples.error} onRetry={examples.reload} /> : !examples.data ? <Loading inline label="Loading the examples" /> : (
                <ul className="dbq-list">
                  {examples.data.map((ex) => (
                    <li key={ex.id}>
                      <button type="button" onClick={() => load(ex.sql, true)} title="Load and run">
                        <strong>{ex.title}</strong>
                        <span>{ex.description}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )
            ) : side === 'tables' ? (
              schema.error ? <ErrorNote error={schema.error} onRetry={schema.reload} /> : !schema.data ? <Loading inline label="Loading the tables" /> : (
                <TableList schema={schema.data} onInsert={(s) => editor.current?.insert(s)} onOpen={(name) => load(`SELECT *\nFROM ${ident(name)}\nLIMIT 100`, true)} />
              )
            ) : side === 'saved' ? (
              saved.error ? <ErrorNote error={saved.error} onRetry={saved.reload} /> : !saved.data ? <Loading inline label="Loading your queries" /> : saved.data.length === 0
                ? <EmptyNote title="No saved queries yet" hint="Queries you save with Save are kept here, on your account, on every device." /> : (
                  <>
                    <p className="hint">{fmtCount(saved.data.length, 'saved query', 'saved queries')}, on your account.</p>
                    <ul className="dbq-list">
                      {saved.data.map((s) => (
                        <li key={s.id}>
                          <button type="button" onClick={() => load(s.sql, false)} title="Load into the editor">
                            <strong>{s.name}</strong>
                            <code>{s.sql.replace(/\s+/g, ' ').slice(0, 140)}</code>
                          </button>
                        </li>
                      ))}
                    </ul>
                    <Button variant="ghost" size="sm" to="/settings/console">Rename or delete in Settings</Button>
                  </>
                )
            ) : past.length === 0 ? <EmptyNote title="No history yet" hint="Queries you run are kept here, in this browser only." /> : (
              <>
                <p className="hint">The last {fmtCount(past.length, 'query', 'queries')} run in this browser.</p>
                <ul className="dbq-list">
                  {past.map((h) => (
                    <li key={h.at + h.sql}>
                      <button type="button" onClick={() => load(h.sql, false)} title="Load into the editor">
                        <code>{h.sql.replace(/\s+/g, ' ').slice(0, 140)}</code>
                        <span>{fmtWhen(h.at)} · {h.ok ? `${fmtCount(h.rows ?? 0, 'row')} · ${fmtValue(h.ms ?? 0)} ms` : 'failed'}</span>
                      </button>
                    </li>
                  ))}
                </ul>
                <Button variant="ghost" size="sm" onClick={() => { setPast([]); writeHistory([]) }}>Clear history</Button>
              </>
            )}
          </div>
        </aside>
      </div>
    </PageShell>
  )
}

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)
/** A name as SQL accepts it: quoted only when it has to be. */
const ident = (name: string) => (/^[a-z_][a-z0-9_]*$/.test(name) ? name : `"${name.replaceAll('"', '""')}"`)

/** Save the query in the editor under a name, on the account. A name already used replaces that query's text. */
function SaveQuery({ sql, list, onSaved }: { sql: string; list: SavedQuery[]; onSaved: () => void }) {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const act = useAction()
  const same = list.find((q) => q.name.trim().toLowerCase() === name.trim().toLowerCase())
  const save = async () => {
    const n = name.trim()
    if (!n) return
    const done = await act.run('save', async () => {
      if (same) await me.updateQuery(same.id, { name: same.name, sql })
      else await me.saveQuery({ name: n, sql })
      return true
    }, same ? 'Replaced.' : 'Saved.')
    if (done) { setOpen(false); setName(''); onSaved() }
  }
  if (!open) {
    return (
      <>
        {act.ok && <Msg ok={act.ok} className="msg--inline" />}
        <Button onClick={() => { setOpen(true); act.clear() }} disabled={!sql.trim()} title="Keep this query on your account">Save</Button>
      </>
    )
  }
  return (
    <form className="dbq-save" onSubmit={(e) => { e.preventDefault(); void save() }}>
      <Field label="Name" help={same ? 'A saved query has this name: saving replaces it.' : undefined}>
        <TextInput value={name} onChange={setName} maxLength={80} autoFocus placeholder="e.g. Grid factors 2030" />
      </Field>
      <div className="dbq-save__buttons">
        <Button type="submit" variant="primary" busy={act.busy === 'save'} disabled={!name.trim()}>{same ? 'Replace' : 'Save'}</Button>
        <Button variant="ghost" onClick={() => { setOpen(false); act.clear() }}>Cancel</Button>
      </div>
      <Msg bad={act.bad} />
    </form>
  )
}

function CopyLink({ sql }: { sql: string }) {
  const [done, setDone] = useState<'' | 'Link copied' | 'Could not copy'>('')
  useEffect(() => { if (!done) return; const id = setTimeout(() => setDone(''), 1800); return () => clearTimeout(id) }, [done])
  const copy = async () => {
    const url = `${location.origin}/db/query?${new URLSearchParams({ sql })}`
    try { await navigator.clipboard.writeText(url); setDone('Link copied') } catch { setDone('Could not copy') }
  }
  return (
    <Button onClick={() => void copy()} disabled={!sql.trim() || sql.length > LINK_MAX}
      title={sql.length > LINK_MAX ? 'This query is too long for a link' : 'A link that opens this query and runs it'}>
      <span aria-live="polite">{done || 'Copy link'}</span>
    </Button>
  )
}

// ---------------------------------------------------------------- error
/** The database's own words are the point here (the person is writing SQL), so they are shown as they come. */
function QueryError({ e, canJump, onJump }: { e: DbQueryError; canJump: boolean; onJump: () => void }) {
  return (
    <div className="msg msg--danger" role="alert">
      <strong>{e.detail}</strong>
      {e.hint && <span>Hint: {e.hint}</span>}
      {typeof e.line === 'number' && (
        <span>
          Line {e.line}, column {e.column}.{' '}
          {canJump && <button type="button" className="link" onClick={onJump}>Show it in the query</button>}
        </span>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- tables panel
function TableList({ schema, onInsert, onOpen }: { schema: DbSchemaMap; onInsert: (s: string) => void; onOpen: (name: string) => void }) {
  return (
    <div className="dbq-tables">
      <p className="hint">Press a name to put it into the query.</p>
      {schema.tables.map((t) => (
        <details key={t.name}>
          <summary>
            <span className="dbq-tables__name">{t.name}</span>
            <span className="text-muted">{fmtInt(t.rows)}</span>
          </summary>
          <div className="dbq-tables__tools">
            <button type="button" className="link" onClick={() => onInsert(ident(t.name))}>Insert name</button>
            <button type="button" className="link" onClick={() => onOpen(t.name)}>Show 100 rows</button>
          </div>
          <ul>
            {t.columns.map((c) => (
              <li key={c.name}>
                <button type="button" onClick={() => onInsert(ident(c.name))} title={c.description ?? `Insert ${c.name}`}>{c.name}</button>
                <span className="text-muted">{c.type}{t.primary_key.includes(c.name) ? ' · key' : ''}{t.foreign_keys.filter((f) => f.columns.includes(c.name)).map((f) => ` → ${f.table}`).join('')}</span>
              </li>
            ))}
          </ul>
        </details>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- result
function download(name: string, type: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** CSV as spreadsheets read it. Text that starts like a formula gets a leading quote so it is not run as one
 *  (the same rule as the API's own export). */
function toCsv(r: DbQueryResult): string {
  const cell = (v: unknown): string => {
    if (v === null || v === undefined) return ''
    let s = typeof v === 'object' ? JSON.stringify(v) : String(v)
    if (typeof v !== 'number' && /^[=+\-@\t\r]/.test(s)) s = `'${s}`
    return /[",\r\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s
  }
  return [r.columns.map((c) => cell(c.name)).join(','), ...r.rows.map((row) => row.map(cell).join(','))].join('\r\n') + '\r\n'
}

/** Rows as objects. Two columns with one name would overwrite each other, so later ones get a number. */
function toObjects(r: DbQueryResult): Record<string, unknown>[] {
  const seen = new Map<string, number>()
  const names = r.columns.map((c) => {
    const n = (seen.get(c.name) ?? 0) + 1
    seen.set(c.name, n)
    return n === 1 ? c.name : `${c.name}_${n}`
  })
  return r.rows.map((row) => Object.fromEntries(row.map((v, i) => [names[i], v])))
}

const NUMERIC = /^(int2|int4|int8|float4|float8|numeric|oid|money)$/
const isNumberCol = (r: DbQueryResult, i: number) =>
  NUMERIC.test(r.columns[i].type) || (r.rows.length > 0 && r.rows.every((row) => row[i] === null || typeof row[i] === 'number') && r.rows.some((row) => typeof row[i] === 'number'))

function Result({ r, view, setView }: { r: DbQueryResult; view: View; setView: (v: View) => void }) {
  const numeric = useMemo(() => r.columns.map((_, i) => isNumberCol(r, i)), [r])
  const chartable = numeric.some(Boolean) && r.columns.length >= 2 && r.rows.length > 0
  const shown: View = view === 'chart' && !chartable ? 'table' : view
  return (
    <>
      <div className="dbq-result-bar">
        <div className="dbq-result-bar__view">
          <Segmented label="Show the result as" size="sm" value={shown} onChange={setView}
            options={[{ value: 'table', label: 'Table' }, ...(chartable ? [{ value: 'chart' as View, label: 'Chart' }] : []), { value: 'json', label: 'JSON' }]} />
          <span className="text-muted">{fmtCount(r.row_count, 'row')} · {fmtCount(r.columns.length, 'column')} · {fmtValue(r.elapsed_ms)} ms</span>
        </div>
        <div className="dbq-result-bar__get">
          <Button size="sm" disabled={!r.rows.length} onClick={() => download('query.csv', 'text/csv;charset=utf-8', `﻿${toCsv(r)}`)}>Download CSV</Button>
          <Button size="sm" disabled={!r.rows.length} onClick={() => download('query.json', 'application/json', JSON.stringify(toObjects(r), null, 1))}>Download JSON</Button>
        </div>
      </div>
      {r.truncated && <Msg tone="info">Only the first {fmtInt(r.limit)} rows are shown; the query has more. Add a WHERE or a LIMIT to see a different part.</Msg>}
      {r.rows.length === 0 ? <EmptyNote boxed title="The query ran and returned no rows." hint="Loosen the WHERE conditions to see more." />
        : shown === 'json' ? <div className="dbq-json"><Json value={toObjects(r).slice(0, 200)} />{r.rows.length > 200 && <p className="hint">The first 200 rows are shown here; the JSON download has all {fmtInt(r.rows.length)}.</p>}</div>
          // a new result shape starts a new chart: column choices of the last result may not exist in this one
          : shown === 'chart' ? <ResultChart key={`${r.columns.map((c) => c.name).join('|')}/${numeric.join('')}`} r={r} numeric={numeric} />
            : <ResultGrid r={r} numeric={numeric} />}
    </>
  )
}

/** The rows as a grid. Each new result is a new grid (its key), so a sort never carries over to other columns. */
function ResultGrid({ r, numeric }: { r: DbQueryResult; numeric: boolean[] }) {
  const [sort, setSort] = useState<{ col: number; desc: boolean } | null>(null)
  const rows = useMemo(() => {
    if (!sort) return r.rows
    const { col, desc } = sort
    const cmp = (a: unknown, b: unknown): number => {
      if (a === null || a === undefined) return b === null || b === undefined ? 0 : 1 // empty values last, both ways
      if (b === null || b === undefined) return -1
      const d = typeof a === 'number' && typeof b === 'number' ? a - b : plain(a).localeCompare(plain(b), undefined, { numeric: true, sensitivity: 'base' })
      return desc ? -d : d
    }
    return [...r.rows].sort((x, y) => cmp(x[col], y[col]))
  }, [r, sort])
  return (
    <div className="db-grid-wrap dbq-grid">
      <table className="db-grid">
        <caption className="sr-only">Result of the query</caption>
        <thead>
          <tr>
            <th className="rn" aria-label="Row number" />
            {r.columns.map((c, i) => (
              <th key={i} className={numeric[i] ? 'num' : undefined} aria-sort={sort?.col === i ? (sort.desc ? 'descending' : 'ascending') : undefined}>
                <button type="button" title={`${c.type} · press to sort`}
                  onClick={() => setSort((s) => (s?.col !== i ? { col: i, desc: false } : s.desc ? null : { col: i, desc: true }))}>
                  <span>{c.name}</span>
                  <span aria-hidden="true">{sort?.col === i ? (sort.desc ? '↓' : '↑') : ''}</span>
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, k) => (
            <tr key={k}>
              <td className="rn">{k + 1}</td>
              {row.map((v, i) => (
                <td key={i} className={numeric[i] ? 'num' : undefined}>
                  {typeof v === 'number'
                    ? (nameLike(r.columns[i]?.name ?? '') ? <span className="v-num">{String(v)}</span> : <span className="v-num" title={String(v)}>{fmtCell(v)}</span>)
                    : <Value value={v} />}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Chart of a result: one column names the bars or points, one number column is measured. */
function ResultChart({ r, numeric }: { r: DbQueryResult; numeric: boolean[] }) {
  const firstNum = numeric.indexOf(true)
  const firstText = numeric.indexOf(false)
  const [labelCol, setLabelCol] = useState(firstText >= 0 ? firstText : firstNum === 0 ? 1 : 0)
  const [valueCol, setValueCol] = useState(() => { const others = numeric.map((n, i) => (n && i !== (firstText >= 0 ? firstText : 0) ? i : -1)).filter((i) => i >= 0); return others[0] ?? firstNum })
  const [form, setForm] = useState<'bars' | 'columns' | 'line'>('bars')
  const CAP = 60
  const data = useMemo<Datum[]>(() => r.rows
    .map((row) => ({ label: keyText(row[labelCol]), value: typeof row[valueCol] === 'number' ? (row[valueCol] as number) : Number(row[valueCol]) }))
    .filter((d) => Number.isFinite(d.value)), [r, labelCol, valueCol])
  const shown = useMemo(() => data.slice(0, CAP), [data])
  const measure = r.columns[valueCol].name
  const pick = (label: string, value: number, set: (n: number) => void, only?: boolean[]) => (
    <label className="dbw-inline">
      <span>{label}</span>
      <Select width="auto" value={String(value)} onChange={(v) => set(Number(v))}
        options={r.columns.flatMap((c, i) => (only && !only[i] ? [] : [{ value: String(i), label: c.name }]))} />
    </label>
  )
  return (
    <ChartCard wide title={`${measure} by ${r.columns[labelCol].name}`}
      sub="Drawn from the rows of this result, in the order the query returned them."
      tools={<>
        {pick('Labels', labelCol, setLabelCol)}
        {pick('Values', valueCol, setValueCol, numeric)}
        <Segmented label="Chart form" size="sm" value={form} onChange={setForm} options={[{ value: 'bars', label: 'Bars' }, { value: 'columns', label: 'Columns' }, { value: 'line', label: 'Line' }]} />
      </>}
      note={data.length > CAP ? `The chart shows the first ${CAP} of ${fmtInt(data.length)} rows. Sort and LIMIT in the query to choose which.` : data.length < r.rows.length ? `${fmtCount(r.rows.length - data.length, 'row')} with no number in ${measure} ${r.rows.length - data.length === 1 ? 'is' : 'are'} left out.` : undefined}
      table={{ head: [r.columns[labelCol].name, measure], rows: shown.map((d) => [d.label, fmtValue(d.value)]) }}>
      {shown.length === 0 ? <EmptyNote title={`No row has a number in ${measure}.`} />
        : form === 'line' ? <Line data={shown} measure={measure} />
          : <Bars data={shown} layout={form === 'columns' ? 'columns' : 'rows'} measure={measure} />}
    </ChartCard>
  )
}

// ---------------------------------------------------------------- editor
const KEYWORDS = new Set(('select from where group by order having limit offset join left right full inner outer cross on as and or not in is null like ilike ' +
  'between exists case when then else end distinct union all intersect except with recursive values table asc desc nulls first last using over partition ' +
  'filter within lateral true false cast interval any some array').split(' '))
const TOKEN = /(--[^\n]*|\/\*[\s\S]*?(?:\*\/|$))|('(?:[^']|'')*'?)|("(?:[^"]|"")*"?)|(\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b)|([A-Za-z_][A-Za-z0-9_$]*)|(\s+)|([\s\S])/gi

/** The query as coloured pieces. `errorAt` (a character offset) marks the piece the database stopped at. */
function highlight(text: string, errorAt: number | null): React.ReactNode[] {
  const out: React.ReactNode[] = []
  let m: RegExpExecArray | null
  TOKEN.lastIndex = 0
  while ((m = TOKEN.exec(text))) {
    const s = m[0], at = m.index
    const cls = m[1] ? 'c' : m[2] ? 's' : m[3] ? 'i' : m[4] ? 'n' : m[5] ? (KEYWORDS.has(s.toLowerCase()) ? 'k' : m[5] && text[at + s.length] === '(' ? 'f' : '') : ''
    const bad = errorAt !== null && !m[6] && errorAt >= at && errorAt < at + s.length
    out.push(cls || bad ? <span key={at} className={`${cls}${bad ? ' bad' : ''}`}>{s}</span> : s)
    if (m.index === TOKEN.lastIndex) TOKEN.lastIndex++
  }
  // an error at the very end of the text (an unfinished query) has no piece to mark
  if (errorAt !== null && errorAt >= text.length) out.push(<span key="end" className="bad end"> </span>)
  return out
}

type EditorHandle = { focus: () => void; insert: (s: string) => void }
/** The editor grows with the query between these many lines, then scrolls. */
const LINES = { min: 4, max: 14 }

/** A text area with a coloured copy of the same text drawn behind it. Both use one font, one line height and no
 *  wrapping, so the letters sit exactly on top of each other; the copy scrolls with the text area. */
function SqlEditor({ ref, value, onChange, onRun, errorAt, jump, maxLength }: {
  ref: React.Ref<EditorHandle>
  value: string
  onChange: (s: string) => void
  onRun: () => void
  errorAt: number | null
  /** move the cursor to this offset (a new object each time it is asked for) */
  jump: { at: number; n: number } | null
  maxLength?: number
}) {
  const area = useRef<HTMLTextAreaElement>(null)
  const back = useRef<HTMLPreElement>(null)
  const escaped = useRef(false)
  const caret = useRef<number | null>(null)
  const lines = value.split('\n').length

  /** Replace the selection, keeping the browser's undo history where it allows. */
  const insert = useCallback((s: string) => {
    const el = area.current
    if (!el) return
    el.focus()
    if (!document.execCommand?.('insertText', false, s)) {
      const a = el.selectionStart, b = el.selectionEnd
      caret.current = a + s.length
      onChange(el.value.slice(0, a) + s + el.value.slice(b))
    }
  }, [onChange])

  useImperativeHandle(ref, () => ({ focus: () => area.current?.focus(), insert }), [insert])

  useLayoutEffect(() => {
    if (caret.current !== null && area.current) { area.current.setSelectionRange(caret.current, caret.current); caret.current = null }
  }, [value])

  useEffect(() => {
    const el = area.current
    if (!jump || !el) return
    el.focus()
    const end = Math.min(el.value.length, jump.at + Math.max(1, (/^[A-Za-z0-9_$]+/.exec(el.value.slice(jump.at))?.[0].length ?? 1)))
    el.setSelectionRange(Math.min(jump.at, el.value.length), end)
  }, [jump])

  const sync = () => { if (back.current && area.current) { back.current.scrollTop = area.current.scrollTop; back.current.scrollLeft = area.current.scrollLeft } }
  const key = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); onRun(); return }
    // Tab indents, as in any editor. Escape first, then Tab, leaves the editor, so the keyboard is never trapped.
    if (e.key === 'Escape') { escaped.current = true; return }
    if (e.key === 'Tab' && !e.shiftKey && !e.altKey && !e.metaKey && !e.ctrlKey && !escaped.current) { e.preventDefault(); insert('  ') }
    if (e.key !== 'Shift') escaped.current = false
  }
  return (
    <div className="dbq-sql" style={{ '--lines': Math.min(LINES.max, Math.max(LINES.min, lines)) } as React.CSSProperties}>
      <pre ref={back} aria-hidden="true">{highlight(value, errorAt)}{'\n'}</pre>
      <textarea ref={area} value={value} onChange={(e) => onChange(e.target.value)} onScroll={sync} onKeyDown={key}
        spellCheck={false} autoCapitalize="off" autoCorrect="off" autoComplete="off" wrap="off" maxLength={maxLength}
        placeholder="SELECT … FROM … (one query at a time; it can only read)"
        aria-label="SQL query" aria-describedby="dbq-sql-help" />
      <p id="dbq-sql-help" className="dbq-sql__help">
        {isMac ? '⌘' : 'Ctrl'} + Enter runs the query. Tab indents; press Esc, then Tab, to leave the editor.
      </p>
    </div>
  )
}
