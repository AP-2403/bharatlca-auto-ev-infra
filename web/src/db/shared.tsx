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

export function ErrorNote({ error }: { error: Error }) {
  const status = error instanceof ApiError ? error.status : 0
  const setup = status === 503
  const unreachable = !(error instanceof ApiError)
  return (
    <div className="db-note bad" role="alert">
      <strong>{setup ? 'The database is not available right now.' : unreachable ? 'Cannot reach the API.' : `Request failed (${status}).`}</strong>
      <span>{unreachable ? 'Check that the API is running, then reload.' : error.message}</span>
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
