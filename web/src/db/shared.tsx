// Pieces only the database app has: how a stored value is shown (Value, Json) and the outlet the frame hands to its
// screens. Loading, titles, errors, spinners, choices and number formats come from the shared kit (../components,
// ../hooks, ../lib/format); exact chart filters and link targets live in ./read.
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { recordPath, type DbColumn, type DbTableSummary } from '../api/db'
import { fmtExact, fmtWhen, MISSING, plain } from '../lib/format'
import { nameLike } from './chartText'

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
  if (value === null || value === undefined) return <span className="v-null" title="No value">{MISSING}<span className="sr-only"> (no value)</span></span>
  if (target) return <Link className="v-link" to={recordPath(target, String(value))} title={`Open ${target} ${plain(value)}`}>{plain(value)}<span aria-hidden="true"> →</span></Link>
  if (self) return <Link className="v-self" to={self}>{plain(value)}</Link>
  if (typeof value === 'boolean') return <span className={value ? 'v-bool yes' : 'v-bool'}>{String(value)}</span>
  if (typeof value === 'number') {
    // an amount is grouped (12,34,567.25) with every decimal kept; an id, code or year is shown as stored
    const raw = String(value)
    if (!column || nameLike(column.name)) return <span className="v-num">{raw}</span>
    const shown = fmtExact(value)
    return <span className="v-num" title={shown === raw ? undefined : raw}>{shown}</span>
  }
  if (typeof value === 'object') {
    return full ? <Json value={value} /> : <code className="v-json" title={JSON.stringify(value, null, 1)}>{JSON.stringify(value)}</code>
  }
  const text = String(value)
  if (column?.category === 'datetime') return <time className="v-num" dateTime={text} title={text}>{fmtWhen(text)}</time>
  if (/^https?:\/\/\S+$/.test(text)) return <a className="v-url" href={text} target="_blank" rel="noreferrer">{text}</a>
  // a cell shows one line; the whole text is in the tooltip when the cell may cut it short
  return full ? <span className="v-text">{text}</span> : <span title={text.length > 24 ? text : undefined}>{text}</span>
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

export type DbOutlet = { tables: DbTableSummary[] }

