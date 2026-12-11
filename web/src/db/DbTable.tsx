// Table browser: grid, JSON and schema views of one table, with filters, search, sort, column choice,
// paging and download. Everything the view depends on lives in the address, so a view is a shareable link.
import { useEffect, useMemo, useState, type FormEvent, type MouseEvent } from 'react'
import { Link, useNavigate, useOutletContext, useParams, useSearchParams } from 'react-router-dom'
import { db, recordPath, tablePath, type DbColumn, type DbRows, type DbTable, type RowsQuery } from '../api/db'
import { ErrorNote, fmtInt, Json, linkTargets, Popover, Segmented, Spinner, useLoad, useTitle, Value, type DbOutlet } from './shared'

type View = 'grid' | 'json' | 'schema'
const VIEWS: { value: View; label: string }[] = [{ value: 'grid', label: 'Grid' }, { value: 'json', label: 'JSON' }, { value: 'schema', label: 'Schema' }]
const PAGE_SIZES = [25, 50, 100, 500]

const OP_LABEL: Record<string, string> = {
  eq: '=', ne: '≠', gt: '>', gte: '≥', lt: '<', lte: '≤', contains: 'contains', starts: 'starts with',
  in: 'is one of', null: 'is empty', notnull: 'has a value',
}
const OPS_BY_CATEGORY: Record<string, string[]> = {
  number: ['eq', 'ne', 'gt', 'gte', 'lt', 'lte', 'in', 'null', 'notnull'],
  datetime: ['gte', 'lte', 'gt', 'lt', 'eq', 'null', 'notnull'],
  text: ['contains', 'eq', 'ne', 'starts', 'in', 'null', 'notnull'],
  boolean: ['eq', 'null', 'notnull'],
}
const OPS_OTHER = ['contains', 'null', 'notnull']
const NO_VALUE = new Set(['null', 'notnull'])

// ---------------------------------------------------------------- the view, kept in the address
type ViewState = { view: View; q: string; sort: string; filters: string[]; cols: string[] | null; limit: number; offset: number }

function useViewState(): [ViewState, (patch: Partial<ViewState>, opts?: { replace?: boolean }) => void] {
  const [sp, setSp] = useSearchParams()
  const state = useMemo<ViewState>(() => {
    const view = sp.get('view')
    const limit = Number(sp.get('limit'))
    const offset = Number(sp.get('offset'))
    return {
      view: view === 'json' || view === 'schema' ? view : 'grid',
      q: sp.get('q') ?? '',
      sort: sp.get('sort') ?? '',
      filters: sp.getAll('filter'),
      cols: sp.get('cols') ? sp.get('cols')!.split(',').filter(Boolean) : null,
      limit: PAGE_SIZES.includes(limit) ? limit : 50,
      offset: Number.isInteger(offset) && offset > 0 ? offset : 0,
    }
  }, [sp])
  const set = (patch: Partial<ViewState>, opts?: { replace?: boolean }) => {
    const next = { ...state, ...patch }
    // anything that changes which rows match starts again at the first page
    if (!('offset' in patch) && ('q' in patch || 'filters' in patch || 'sort' in patch || 'limit' in patch)) next.offset = 0
    const p = new URLSearchParams()
    if (next.view !== 'grid') p.set('view', next.view)
    if (next.q) p.set('q', next.q)
    if (next.sort) p.set('sort', next.sort)
    for (const f of next.filters) p.append('filter', f)
    if (next.cols?.length) p.set('cols', next.cols.join(','))
    if (next.limit !== 50) p.set('limit', String(next.limit))
    if (next.offset) p.set('offset', String(next.offset))
    setSp(p, { replace: opts?.replace })
  }
  return [state, set]
}

function parseFilter(f: string): { column: string; op: string; value: string } {
  const i = f.indexOf(':')
  const rest = i < 0 ? '' : f.slice(i + 1)
  const j = rest.indexOf(':')
  return { column: i < 0 ? f : f.slice(0, i), op: j < 0 ? rest : rest.slice(0, j), value: j < 0 ? '' : rest.slice(j + 1) }
}

// ---------------------------------------------------------------- page
export default function DbTablePage() {
  const { table = '' } = useParams()
  const { tables } = useOutletContext<DbOutlet>()
  const summary = tables.find((t) => t.name === table)
  useTitle(table)
  if (!summary) {
    return (
      <div className="db-page">
        <div className="db-note bad" role="alert"><strong>There is no table “{table}”.</strong><span><Link to="/db">Back to all tables</Link></span></div>
      </div>
    )
  }
  return <TableScreen key={table} name={table} rowsTotal={summary.rows} description={summary.description ?? null} />
}

function TableScreen({ name, rowsTotal, description }: { name: string; rowsTotal: number; description: string | null }) {
  const [state, set] = useViewState()
  const schema = useLoad(`schema:${name}`, () => db.table(name))
  const query: RowsQuery = { limit: state.limit, offset: state.offset, sort: state.sort, q: state.q, filters: state.filters, columns: state.cols ?? undefined }
  const wantRows = state.view !== 'schema'
  const rows = useLoad(wantRows ? `rows:${name}:${JSON.stringify(query)}` : 'none', () => (wantRows ? db.rows(name, query) : Promise.resolve(null)))
  const narrowed = state.filters.length > 0 || state.q !== ''
  const t = schema.data

  return (
    <div className="db-page db-table-page">
      <header className="db-head">
        <div>
          <h1>{name}</h1>
          <p className="db-sub">
            {rows.data && narrowed ? <>{fmtInt(rows.data.total)} of {fmtInt(rowsTotal)} records</> : <>{fmtInt(rowsTotal)} records</>}
            {description && <> · {description}</>}
          </p>
        </div>
        <div className="db-head-tools">
          <Segmented label="View" value={state.view} options={VIEWS} onChange={(view) => set({ view })} />
          {wantRows && (
            <Popover label="Download" align="right">
              {() => (
                <div className="db-menu">
                  <a href={db.exportUrl(name, query, 'csv')} download>CSV (spreadsheet)</a>
                  <a href={db.exportUrl(name, query, 'json')} download>JSON</a>
                  <p>The whole view with its filters, not only this page. At most 10,000 rows.</p>
                </div>
              )}
            </Popover>
          )}
        </div>
      </header>

      {schema.error ? <ErrorNote error={schema.error} /> : !t ? <Spinner /> : state.view === 'schema' ? <SchemaView t={t} /> : (
        <>
          <Toolbar t={t} state={state} set={set} />
          {rows.error ? <ErrorNote error={rows.error} />
            : !rows.data ? <Spinner />
              : rows.data.rows.length === 0 ? (
                <div className="db-empty">
                  {narrowed ? <><p>No records match.</p><button type="button" className="db-btn" onClick={() => set({ filters: [], q: '' })}>Clear filters</button></>
                    : state.offset > 0 ? <><p>There is nothing on this page.</p><button type="button" className="db-btn" onClick={() => set({ offset: 0 })}>First page</button></>
                      : <p>This table has no records yet.</p>}
                </div>
              ) : (
                <div className={rows.loading ? 'db-results stale' : 'db-results'}>
                  {state.view === 'grid' ? <Grid t={t} data={rows.data} sort={state.sort} onSort={(sort) => set({ sort })} />
                    : <Documents t={t} data={rows.data} />}
                </div>
              )}
          {rows.data && rows.data.total > 0 && <Pager total={rows.data.total} state={state} set={set} shown={rows.data.rows.length} />}
        </>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- toolbar: filters, search, columns
function Toolbar({ t, state, set }: { t: DbTable; state: ViewState; set: (p: Partial<ViewState>, o?: { replace?: boolean }) => void }) {
  const [text, setText] = useState(state.q)
  useEffect(() => { setText(state.q) }, [state.q])
  useEffect(() => {
    if (text === state.q) return
    const id = setTimeout(() => set({ q: text }, { replace: true }), 300)        // search as you type, after a pause
    return () => clearTimeout(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])
  const all = t.columns.map((c) => c.name)
  const shown = state.cols ?? all
  const toggle = (c: string) => {
    const next = all.filter((x) => (x === c ? !shown.includes(x) : shown.includes(x)))
    if (next.length) set({ cols: next.length === all.length ? null : next })
  }
  return (
    <div className="db-toolbar">
      <div className="db-filters">
        {state.filters.map((f, i) => {
          const p = parseFilter(f)
          return (
            <span className="db-chip" key={`${f}/${i}`}>
              <span><b>{p.column}</b> {OP_LABEL[p.op] ?? p.op}{NO_VALUE.has(p.op) ? '' : <> <i>{p.value}</i></>}</span>
              <button type="button" aria-label={`Remove filter ${p.column}`} onClick={() => set({ filters: state.filters.filter((_, k) => k !== i) })}>×</button>
            </span>
          )
        })}
        <Popover label="Add filter">
          {(close) => <FilterForm t={t} onAdd={(f) => { set({ filters: [...state.filters, f] }); close() }} />}
        </Popover>
        {(state.filters.length > 1 || (state.filters.length > 0 && state.q)) && (
          <button type="button" className="db-link" onClick={() => set({ filters: [], q: '' })}>Clear all</button>
        )}
      </div>
      <div className="db-toolbar-right">
        <input type="search" className="db-input" placeholder={`Search in ${t.name}`} aria-label={`Search in ${t.name}`} value={text} onChange={(e) => setText(e.target.value)} maxLength={200} />
        <Popover label="Columns" align="right" badge={state.cols ? state.cols.length : undefined}>
          {() => (
            <div className="db-checks">
              {t.columns.map((c) => (
                <label key={c.name}><input type="checkbox" checked={shown.includes(c.name)} onChange={() => toggle(c.name)} /> {c.name}</label>
              ))}
              {state.cols && <button type="button" className="db-link" onClick={() => set({ cols: null })}>Show all</button>}
            </div>
          )}
        </Popover>
      </div>
    </div>
  )
}

function FilterForm({ t, onAdd }: { t: DbTable; onAdd: (filter: string) => void }) {
  const [column, setColumn] = useState(t.columns[0]?.name ?? '')
  const col = t.columns.find((c) => c.name === column)
  const ops = OPS_BY_CATEGORY[col?.category ?? ''] ?? OPS_OTHER
  const [op, setOp] = useState(ops[0])
  const [value, setValue] = useState('')
  const profile = useLoad(`profile:${t.name}`, () => db.profile(t.name))        // frequent values, offered as suggestions
  const active = ops.includes(op) ? op : ops[0]
  const isBool = col?.category === 'boolean' && active === 'eq'
  const needsValue = !NO_VALUE.has(active)
  const suggestions = profile.data?.columns.find((c) => c.name === column)?.top ?? []
  const submit = (e: FormEvent) => {
    e.preventDefault()
    const v = isBool ? (value === 'false' ? 'false' : 'true') : value.trim()
    if (needsValue && !v) return
    onAdd(needsValue ? `${column}:${active}:${v}` : `${column}:${active}`)
  }
  return (
    <form className="db-filter-form" onSubmit={submit}>
      <label>Column
        <select value={column} onChange={(e) => { setColumn(e.target.value); setValue('') }}>
          {t.columns.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
        </select>
      </label>
      <label>Condition
        <select value={active} onChange={(e) => setOp(e.target.value)}>
          {ops.map((o) => <option key={o} value={o}>{OP_LABEL[o]}</option>)}
        </select>
      </label>
      {needsValue && (
        <label>{active === 'in' ? 'Values, separated by commas' : 'Value'}
          {isBool ? (
            <select value={value === 'false' ? 'false' : 'true'} onChange={(e) => setValue(e.target.value)}><option value="true">true</option><option value="false">false</option></select>
          ) : (
            <>
              <input autoFocus value={value} onChange={(e) => setValue(e.target.value)} list="db-filter-values"
                placeholder={col?.category === 'datetime' ? '2026-12-09' : col?.category === 'number' ? 'a number' : ''} />
              <datalist id="db-filter-values">{suggestions.map((s) => <option key={String(s.value)} value={String(s.value)} />)}</datalist>
            </>
          )}
        </label>
      )}
      {col?.description && <p className="db-hint">{col.description}</p>}
      <button type="submit" className="db-btn primary">Add filter</button>
    </form>
  )
}

// ---------------------------------------------------------------- grid
function nextSort(sort: string, column: string, add: boolean): string {
  const keys = sort.split(',').filter(Boolean)
  const at = keys.findIndex((k) => k.replace(/^-/, '') === column)
  const cur = at < 0 ? null : keys[at].startsWith('-') ? 'desc' : 'asc'
  const next = cur === null ? column : cur === 'asc' ? `-${column}` : null        // none -> up -> down -> none
  if (!add) return next ?? ''
  if (at < 0) return [...keys, column].join(',')
  return (next ? keys.map((k, i) => (i === at ? next : k)) : keys.filter((_, i) => i !== at)).join(',')
}

function Grid({ t, data, sort, onSort }: { t: DbTable; data: DbRows; sort: string; onSort: (s: string) => void }) {
  const go = useNavigate()
  const targets = useMemo(() => linkTargets(t), [t])
  const cols = data.columns.map((n) => t.columns.find((c) => c.name === n) ?? ({ name: n, type: '', nullable: true, category: 'other' } as DbColumn))
  const keys = sort.split(',').filter(Boolean)
  const dir = (c: string) => (keys.includes(c) ? 'ascending' : keys.includes(`-${c}`) ? 'descending' : 'none')
  const firstPk = t.primary_key[0]
  const open = (e: MouseEvent, pk: string | null) => {
    if (!pk || (e.target as HTMLElement).closest('a, button') || window.getSelection()?.toString()) return
    go(recordPath(t.name, pk))
  }
  return (
    <div className="db-grid-wrap">
      <table className="db-grid">
        <thead>
          <tr>
            {cols.map((c) => {
              const d = dir(c.name)
              return (
                <th key={c.name} aria-sort={d} className={c.category === 'number' ? 'num' : undefined}>
                  <button type="button" title={`${c.type}${c.description ? ` · ${c.description}` : ''}\nClick to sort; Shift-click to sort by several columns`}
                    onClick={(e) => onSort(nextSort(sort, c.name, e.shiftKey))}>
                    <span className="cn">{c.name}{t.primary_key.includes(c.name) && <span className="key" title="Primary key">{" "}key</span>}</span>
                    <span className="arrow" aria-hidden="true">{d === 'ascending' ? '↑' : d === 'descending' ? '↓' : ''}</span>
                  </button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((r, i) => (
            <tr key={r._pk ?? i} onClick={(e) => open(e, r._pk)} className={r._pk ? 'can-open' : undefined}>
              {cols.map((c) => (
                <td key={c.name} className={c.category === 'number' ? 'num' : c.category === 'json' ? 'json' : undefined}>
                  <Value value={r[c.name]} column={c}
                    target={targets[c.name] && !(t.primary_key.length === 1 && c.name === firstPk) ? targets[c.name] : undefined}
                    self={r._pk && c.name === firstPk ? recordPath(t.name, r._pk) : undefined} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Documents({ t, data }: { t: DbTable; data: DbRows }) {
  return (
    <div className="db-docs">
      {data.rows.map((r, i) => {
        const { _pk, ...doc } = r
        const label = data.label_column ? doc[data.label_column] : null
        return (
          <article key={_pk ?? i} className="db-doc">
            <header>
              {_pk ? <Link to={recordPath(t.name, _pk)}>{_pk}</Link> : <span>row {data.offset + i + 1}</span>}
              {typeof label === 'string' && <span>{label}</span>}
            </header>
            <Json value={doc} />
          </article>
        )
      })}
    </div>
  )
}

function Pager({ total, shown, state, set }: { total: number; shown: number; state: ViewState; set: (p: Partial<ViewState>) => void }) {
  const from = shown ? state.offset + 1 : 0
  const to = state.offset + shown
  return (
    <footer className="db-pager">
      <span>{fmtInt(from)}–{fmtInt(to)} of {fmtInt(total)}</span>
      <label>Rows per page
        <select value={state.limit} onChange={(e) => set({ limit: Number(e.target.value) })}>
          {PAGE_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </label>
      <div className="db-pager-buttons">
        <button type="button" className="db-btn" disabled={state.offset === 0} onClick={() => set({ offset: Math.max(0, state.offset - state.limit) })}>Previous</button>
        <button type="button" className="db-btn" disabled={to >= total} onClick={() => set({ offset: state.offset + state.limit })}>Next</button>
      </div>
    </footer>
  )
}

// ---------------------------------------------------------------- schema view
function SchemaView({ t }: { t: DbTable }) {
  const targets = linkTargets(t)
  return (
    <div className="db-schema">
      <section>
        <h2>Columns</h2>
        <div className="db-grid-wrap">
          <table className="db-grid plain">
            <thead><tr><th>Column</th><th>Type</th><th>Required</th><th>Default</th><th>Links to</th><th>Meaning</th></tr></thead>
            <tbody>
              {t.columns.map((c) => (
                <tr key={c.name}>
                  <td><code>{c.name}</code>{t.primary_key.includes(c.name) && <span className="key"> key</span>}</td>
                  <td><code>{c.type}</code></td>
                  <td>{c.nullable ? 'no' : 'yes'}</td>
                  <td>{c.default ? <code>{c.default}</code> : <span className="v-null">none</span>}</td>
                  <td>{targets[c.name] ? <Link to={tablePath(targets[c.name])}>{targets[c.name]}</Link> : ''}</td>
                  <td className="wrap">{c.description ?? ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {t.referenced_by.length > 0 && (
        <section>
          <h2>Referred to by</h2>
          <ul className="db-list">
            {t.referenced_by.map((r) => <li key={r.name}><Link to={tablePath(r.table)}>{r.table}</Link><span><code>{r.columns.join(', ')}</code> points to <code>{r.ref_columns.join(', ')}</code></span></li>)}
          </ul>
        </section>
      )}
      {t.checks.length > 0 && (
        <section>
          <h2>Rules every record must pass</h2>
          <ul className="db-rules">{t.checks.map((c) => <li key={c.name}><code>{c.definition}</code></li>)}</ul>
        </section>
      )}
      {t.indexes.length > 0 && (
        <section>
          <h2>Indexes</h2>
          <ul className="db-rules">{t.indexes.map((x) => <li key={x.name}><code>{x.definition}</code></li>)}</ul>
        </section>
      )}
    </div>
  )
}
