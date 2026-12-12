// Shared pieces of the database app: data loading, value rendering, small controls.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ApiError } from '../api/client'
import { recordPath, type DbColumn, type DbTable, type DbTableSummary } from '../api/db'

// ---------------------------------------------------------------- loading
export type Loaded<T> = { data: T | null; error: ApiError | Error | null; loading: boolean }

/** Run `load` when `key` changes. The previous result stays on screen while the next one loads (no flicker),
 *  and a slow earlier answer can never overwrite a later one. */
export function useLoad<T>(key: string, load: () => Promise<T>): Loaded<T> {
  const [state, setState] = useState<Loaded<T> & { key: string | null }>({ data: null, error: null, loading: true, key: null })
  const fn = useRef(load)
  fn.current = load
  useEffect(() => {
    let live = true
    setState((s) => ({ ...s, loading: true }))
    fn.current().then(
      (data) => { if (live) setState({ data, error: null, loading: false, key }) },
      (error: Error) => { if (live) setState({ data: null, error, loading: false, key }) },
    )
    return () => { live = false }
  }, [key])
  // a result that belongs to another key (the user moved on) is not shown as if it were this one
  return state.key === key || state.loading ? state : { data: null, error: null, loading: true }
}

export function useTitle(title: string) {
  useEffect(() => {
    const before = document.title
    document.title = `${title} · BharatLCA database`
    return () => { document.title = before }
  }, [title])
}

/** A plain heading for a failed request, by its HTTP status: no codes are shown to people. */
export function errorTitle(error: Error): string {
  if (!(error instanceof ApiError)) return 'Cannot reach the API.'
  const s = error.status
  if (s === 503) return 'The database is not available right now.'
  if (s === 401) return 'Please sign in again.'
  if (s === 403) return 'Your account cannot do this.'
  if (s === 404) return 'That could not be found.'
  if (s === 413) return 'That is too large to send.'
  if (s === 429) return 'Too many requests just now. Wait a moment, then try again.'
  if (s >= 500) return 'Something went wrong on the server. Try again in a moment.'
  return 'That could not be done.'
}

/** A failed request: a plain heading and the server's own words under it. A screen that knows better words passes
 *  `title` and `text`; the server's words then stay available under "Details". */
export function ErrorNote({ error, title, text }: { error: Error; title?: string; text?: string }) {
  const unreachable = !(error instanceof ApiError)
  const body = text ?? (unreachable ? 'Check that the API is running, then reload.' : error.message)
  const more = !unreachable && !!text && !!error.message && error.message !== text
  return (
    <div className="db-note bad" role="alert">
      <strong>{title ?? errorTitle(error)}</strong>
      <span>{body}</span>
      {more && <details className="db-note-more"><summary>Details</summary><code>{error.message}</code></details>}
    </div>
  )
}

export function Spinner({ label = 'Loading' }: { label?: string }) {
  return <div className="db-loading" role="status">{label}…</div>
}

// ---------------------------------------------------------------- values
export const fmtInt = (n: number) => n.toLocaleString('en-IN')

export function fmtWhen(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('en-IN', { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/** Text of a value for a title attribute or a one-line cell. */
export function plain(v: unknown): string {
  if (v === null || v === undefined) return 'null'
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

/** Group keys and frequent values longer than this arrive cut short with "…" (api/dbexplorer.py: _jsonable(v, 200)). */
export const KEY_MAX_CHARS = 200

/** The table-browser filter (column:op:value) that selects exactly the rows whose `column` holds `key`, or null when
 *  no exact filter can be written for it, so the caller offers no click-through instead of a wrong one:
 *  - text longer than KEY_MAX_CHARS: the API sent only its start, which matches no row;
 *  - JSON (`category` 'json'): written as JSON text, which PostgreSQL compares as JSON, unless a string inside it
 *    was cut short; arrays and other values the filter's text form cannot carry are not offered. */
export function exactFilter(column: string, key: unknown, category?: string): string | null {
  if (key === null || key === undefined) return `${column}:null`
  if (category === 'json') return cutShort(key) ? null : `${column}:eq:${JSON.stringify(key)}`
  if (category === 'array' || typeof key === 'object') return null
  if (typeof key === 'string' && key.length > KEY_MAX_CHARS) return null
  return `${column}:eq:${String(key)}`
}

function cutShort(v: unknown): boolean {
  if (typeof v === 'string') return v.length > KEY_MAX_CHARS
  if (Array.isArray(v)) return v.some(cutShort)
  if (v && typeof v === 'object') return Object.values(v).some(cutShort)       // keys are never cut
  return false
}

/** A date bucket from /db/stats as text. The API rounds dates in India time and sends the bucket's start as
 *  "2026-04-01T00:00:00+05:30" (A-DB-06), so its calendar date is read from the text itself: parsing it as a
 *  moment would move it to the viewer's own time zone and could show the day before. */
export function bucketLabel(iso: string, bucket: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  if (!m) return iso
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])))
  const f = (o: Intl.DateTimeFormatOptions) => d.toLocaleDateString('en-IN', { timeZone: 'UTC', ...o })
  if (bucket === 'year') return f({ year: 'numeric' })
  if (bucket === 'quarter') return `Q${Math.floor(d.getUTCMonth() / 3) + 1} ${d.getUTCFullYear()}`
  if (bucket === 'month') return f({ month: 'short', year: 'numeric' })
  return `${bucket === 'week' ? 'week of ' : ''}${f({ day: 'numeric', month: 'short', year: 'numeric' })}`
}

/** column name -> the table its foreign key points to (single-column links, which is every link here). */
export function linkTargets(t: Pick<DbTable, 'foreign_keys'>): Record<string, string> {
  const out: Record<string, string> = {}
  for (const fk of t.foreign_keys) if (fk.columns.length === 1) out[fk.columns[0]] = fk.table
  return out
}

type ValueProps = {
  value: unknown
  column?: DbColumn
  /** table this column links to, when it is a foreign key */
  target?: string
  /** address of the row itself, for the primary-key cell */
  self?: string
  /** show long text and JSON in full (record page) instead of one clipped line (grid) */
  full?: boolean
}

export function Value({ value, column, target, self, full }: ValueProps) {
  if (value === null || value === undefined) return <span className="v-null">null</span>
  if (target) return <Link className="v-link" to={recordPath(target, String(value))} title={`Open ${target} ${plain(value)}`}>{plain(value)}<span aria-hidden="true"> →</span></Link>
  if (self) return <Link className="v-self" to={self}>{plain(value)}</Link>
  if (typeof value === 'boolean') return <span className={value ? 'v-bool yes' : 'v-bool'}>{String(value)}</span>
  if (typeof value === 'number') return <span className="v-num">{String(value)}</span>
  if (typeof value === 'object') {
    return full ? <Json value={value} /> : <code className="v-json" title={JSON.stringify(value, null, 1)}>{JSON.stringify(value)}</code>
  }
  const text = String(value)
  if (column?.category === 'datetime') return <time className="v-num" dateTime={text} title={text}>{fmtWhen(text)}</time>
  if (/^https?:\/\/\S+$/.test(text)) return <a className="v-url" href={text} target="_blank" rel="noreferrer">{text}</a>
  return full ? <span className="v-text">{text}</span> : <span title={text.length > 40 ? text : undefined}>{text}</span>
}

/** Pretty-printed JSON with keys, strings, numbers and null told apart. */
export function Json({ value }: { value: unknown }) {
  return <pre className="db-json"><JsonNode v={value} depth={0} /></pre>
}

function JsonNode({ v, depth }: { v: unknown; depth: number }): ReactNode {
  const pad = '  '.repeat(depth + 1)
  const end = '  '.repeat(depth)
  if (v === null || v === undefined) return <span className="j-null">null</span>
  if (typeof v === 'string') return <span className="j-str">{JSON.stringify(v)}</span>
  if (typeof v === 'number' || typeof v === 'boolean') return <span className="j-num">{String(v)}</span>
  if (Array.isArray(v)) {
    if (!v.length) return '[]'
    return <>{'[\n'}{v.map((x, i) => <span key={i}>{pad}<JsonNode v={x} depth={depth + 1} />{i < v.length - 1 ? ',' : ''}{'\n'}</span>)}{end}{']'}</>
  }
  const entries = Object.entries(v as Record<string, unknown>)
  if (!entries.length) return '{}'
  return (
    <>{'{\n'}{entries.map(([k, x], i) => (
      <span key={k}>{pad}<span className="j-key">{JSON.stringify(k)}</span>: <JsonNode v={x} depth={depth + 1} />{i < entries.length - 1 ? ',' : ''}{'\n'}</span>
    ))}{end}{'}'}</>
  )
}

// ---------------------------------------------------------------- controls
/** A button that opens a small panel under it. Closes on Escape, on a click outside, and when `close()` is called. */
export function Popover({ label, children, align = 'left', badge }: {
  label: ReactNode
  children: (close: () => void) => ReactNode
  align?: 'left' | 'right'
  badge?: number
}) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const out = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', out)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', out); document.removeEventListener('keydown', esc) }
  }, [open])
  return (
    <div className="db-pop" ref={box}>
      <button type="button" className="db-btn" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {label}{badge ? <span className="db-count">{badge}</span> : null}<span aria-hidden="true" className="caret">▾</span>
      </button>
      {open && <div className={`db-pop-panel ${align}`}>{children(() => setOpen(false))}</div>}
    </div>
  )
}

export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T
  options: { value: T; label: string }[]
  onChange: (v: T) => void
  label: string
}) {
  return (
    <div className="db-seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  )
}

export type DbOutlet = { tables: DbTableSummary[] }
