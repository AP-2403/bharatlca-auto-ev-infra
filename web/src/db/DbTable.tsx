// Table browser: grid, JSON and schema views of one table, with filters, search, sort, column choice,
// paging and download. Everything the view depends on lives in the address, so a view is a shareable link.
import { useEffect, useMemo, useRef, useState, type FormEvent, type MouseEvent } from 'react'
import { Link, useNavigate, useOutletContext, useParams, useSearchParams } from 'react-router-dom'
import { db, recordPath, searchPath, tablePath, type DbColumn, type DbRows, type DbTable, type RowsQuery } from '../api/db'
import { Button, Checkbox, EmptyNote, ErrorNote, Field, Loading, NotFound, PageShell, Popover, Segmented, Select, TextInput } from '../components'
import { useLoad } from '../hooks'
import { fmtCount, fmtInt } from '../lib/format'
import { currentPrefs } from '../settings/prefs'
import { linkTargets } from './read'
import { ruleText } from './ruleText'
import { Json, Value, type DbOutlet } from './shared'

type View = 'grid' | 'json' | 'schema'
const VIEWS: { value: View; label: string }[] = [{ value: 'grid', label: 'Grid' }, { value: 'json', label: 'JSON' }, { value: 'schema', label: 'Schema' }]
/** Rows per page on offer; the first page shows the person's own choice (settings/prefs.ts page_size), 50 unless set. */
const PAGE_SIZES = [25, 50, 100, 200, 500]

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
  const size = currentPrefs().page_size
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
      limit: PAGE_SIZES.includes(limit) ? limit : size,
      offset: Number.isInteger(offset) && offset > 0 ? offset : 0,
    }
  }, [sp, size])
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
    if (next.limit !== size) p.set('limit', String(next.limit))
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
  if (!summary) {
    return (
      <NotFound title={`There is no table called “${table}”`} text="It may have been renamed, or the address may be mistyped."
        actions={<>
          <Button variant="primary" to="/db">Back to the database</Button>
          {table && <Button to={searchPath(table)}>Search for “{table}”</Button>}
        </>} />
    )
  }
  return <TableScreen key={table} name={table} rowsTotal={summary.rows} description={summary.description ?? null} />
}

function TableScreen({ name, rowsTotal, description }: { name: string; rowsTotal: number; description: string | null }) {
  const [state, set] = useViewState()
  const schema = useLoad(`schema:${name}`, (signal) => db.table(name, signal))
  const query: RowsQuery = { limit: state.limit, offset: state.offset, sort: state.sort, q: state.q, filters: state.filters, columns: state.cols ?? undefined }
  const empty = rowsTotal === 0
  const wantRows = state.view !== 'schema' && !empty
  const rows = useLoad(wantRows ? `rows:${name}:${JSON.stringify(query)}` : null, (signal) => db.rows(name, query, signal))
  const narrowed = state.filters.length > 0 || state.q !== ''
  const t = schema.data

  return (
    <PageShell title={name} width="wide" align="start" className="db-page db-table-page"
      intro={<>
        {rows.data && narrowed ? <>{fmtInt(rows.data.total)} of {fmtCount(rowsTotal, 'record')}</> : fmtCount(rowsTotal, 'record')}
        {description && <> · {description}</>}
      </>}
      actions={<>
        <Segmented label="View" value={state.view} options={VIEWS} onChange={(view) => set({ view })} />
        {wantRows && (
          <Popover label="Download" align="right" panelLabel="Download this view">
            {() => (
              <div className="menu">
                <a className="menu__item" href={db.exportUrl(name, query, 'csv')} download>CSV (spreadsheet)</a>
                <a className="menu__item" href={db.exportUrl(name, query, 'json')} download>JSON</a>
                <p className="hint">The whole view with its filters, not only this page. At most {fmtInt(10000)} rows.</p>
              </div>
            )}
          </Popover>
        )}
      </>}>
      {schema.error ? <ErrorNote error={schema.error} onRetry={schema.reload} />
        : !t ? <Loading label="Loading the table" />
          : state.view === 'schema' ? <SchemaView t={t} />
            : empty ? (
              <EmptyNote boxed title="Nothing here yet"
                hint={<>This table has no records yet.{description ? <> It will hold: {lowerFirst(description)}</> : null}</>}
                action={<Button onClick={() => set({ view: 'schema' })}>See its columns</Button>} />
            ) : (
              <>
                <Toolbar t={t} state={state} set={set} />
                {rows.error ? <ErrorNote error={rows.error} onRetry={rows.reload} />
                  : !rows.data ? <Loading label="Loading records" />
                    : rows.data.rows.length === 0 ? (
                      narrowed
                        ? <EmptyNote boxed title="No records match" hint="Change or remove a filter to see more." action={<Button onClick={() => set({ filters: [], q: '' })}>Clear filters</Button>} />
                        : <EmptyNote boxed title="Nothing on this page" hint="The records end before this page." action={<Button onClick={() => set({ offset: 0 })}>First page</Button>} />
                    ) : (
                      <div className={rows.stale ? 'db-results is-stale' : 'db-results'}>
                        {state.view === 'grid' ? <Grid t={t} data={rows.data} sort={state.sort} onSort={(sort) => set({ sort })} />
                          : <Documents t={t} data={rows.data} />}
                      </div>
                    )}
                {rows.data && rows.data.total > 0 && <Pager total={rows.data.total} state={state} set={set} shown={rows.data.rows.length} />}
              </>
            )}
    </PageShell>
  )
}

const lowerFirst = (s: string) => (s ? s[0].toLowerCase() + s.slice(1) : s)

// ---------------------------------------------------------------- toolbar: filters, search, columns
function Toolbar({ t, state, set }: { t: DbTable; state: ViewState; set: (p: Partial<ViewState>, o?: { replace?: boolean }) => void }) {
  const [text, setText] = useState(state.q)
  // the address changed from outside (back button, Clear filters): the box follows it
  const [seen, setSeen] = useState(state.q)
  if (seen !== state.q) { setSeen(state.q); setText(state.q) }
  // the timer uses the newest `set`: it builds the address from the view as it is when the search applies, so a
  // filter, sort or page chosen during the pause is kept instead of being overwritten by the older view
  const setNow = useRef(set)
  useEffect(() => { setNow.current = set })
  useEffect(() => {
    if (text === state.q) return
    const id = setTimeout(() => setNow.current({ q: text }, { replace: true }), 300)        // search as you type, after a pause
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
            <span className="chip chip--removable db-filter" key={`${f}/${i}`}>
              <span><b>{p.column}</b> {OP_LABEL[p.op] ?? p.op}{NO_VALUE.has(p.op) ? '' : <> <i>{p.value}</i></>}</span>
              <button type="button" className="chip__x" aria-label={`Remove the filter on ${p.column}`} onClick={() => set({ filters: state.filters.filter((_, k) => k !== i) })}>×</button>
            </span>
          )
        })}
        <Popover label="Add filter" panelLabel="Add a filter">
          {(close) => <FilterForm t={t} onAdd={(f) => { set({ filters: [...state.filters, f] }); close() }} />}
        </Popover>
        <Popover label="Columns" align="right" badge={state.cols ? state.cols.length : undefined} panelLabel="Columns shown">
          {() => (
            <div className="db-checks">
              {t.columns.map((c) => <Checkbox key={c.name} checked={shown.includes(c.name)} onChange={() => toggle(c.name)} label={<code>{c.name}</code>} />)}
              {state.cols && <Button variant="ghost" size="sm" onClick={() => set({ cols: null })}>Show all</Button>}
            </div>
          )}
        </Popover>
        {(state.filters.length > 1 || (state.filters.length > 0 && state.q)) && (
          <Button variant="ghost" size="sm" onClick={() => set({ filters: [], q: '' })}>Clear all</Button>
        )}
      </div>
      <div className="db-toolbar-right">
        <TextInput type="search" width="md" placeholder={`Search in ${t.name}`} aria-label={`Search in ${t.name}`} value={text} onChange={setText} maxLength={200} />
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
  const profile = useLoad(`profile:${t.name}`, (signal) => db.profile(t.name, signal))        // frequent values, offered as suggestions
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
    <form className="db-filter-form stack stack--sm" onSubmit={submit}>
      <Field label="Column" help={col?.description ?? undefined} quietHelp>
        <Select value={column} onChange={(v) => { setColumn(v); setValue('') }} options={t.columns.map((c) => ({ value: c.name, label: c.name }))} />
      </Field>
      <Field label="Condition">
        <Select value={active} onChange={setOp} options={ops.map((o) => ({ value: o, label: OP_LABEL[o] }))} />
      </Field>
      {needsValue && (
        <Field label={active === 'in' ? 'Values, separated by commas' : 'Value'}>
          {isBool ? (
            <Select value={value === 'false' ? 'false' : 'true'} onChange={setValue} options={[{ value: 'true', label: 'true' }, { value: 'false', label: 'false' }]} />
          ) : (
            <TextInput autoFocus value={value} onChange={setValue} list="db-filter-values"
              placeholder={col?.category === 'datetime' ? '2026-12-09' : col?.category === 'number' ? 'A number' : ''} />
          )}
        </Field>
      )}
      {!isBool && <datalist id="db-filter-values">{suggestions.map((s) => <option key={String(s.value)} value={String(s.value)} />)}</datalist>}
      <Button type="submit" variant="primary">Add filter</Button>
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
        <caption className="sr-only">Records of {t.name}. Sort by a column with its heading; open a record with the link in its first column.</caption>
        <thead>
          <tr>
            {cols.map((c) => {
              const d = dir(c.name)
              return (
                <th key={c.name} aria-sort={d} className={c.category === 'number' ? 'num' : undefined}>
                  <button type="button" title={`${c.type}${c.description ? ` · ${c.description}` : ''}\nClick to sort; Shift-click to sort by several columns`}
                    onClick={(e) => onSort(nextSort(sort, c.name, e.shiftKey))}>
                    <span className="cn">{c.name}{t.primary_key.includes(c.name) && <KeyMark />}</span>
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
              {_pk ? <Link to={recordPath(t.name, _pk)}>{_pk}</Link> : <span>Row {fmtInt(data.offset + i + 1)}</span>}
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
      <Field label="Rows per page" className="db-pager-size">
        <Select width="auto" value={String(state.limit)} onChange={(v) => set({ limit: Number(v) })} options={PAGE_SIZES.map((n) => ({ value: String(n), label: String(n) }))} />
      </Field>
      <div className="cluster">
        <Button size="sm" disabled={state.offset === 0} onClick={() => set({ offset: Math.max(0, state.offset - state.limit) })}>Previous</Button>
        <Button size="sm" disabled={to >= total} onClick={() => set({ offset: state.offset + state.limit })}>Next</Button>
      </div>
    </footer>
  )
}

/** Marks the column that names each record (the primary key): a small quiet label on the same line. */
function KeyMark() {
  return <span className="db-key" title="Primary key: names each record">key</span>
}

// ---------------------------------------------------------------- schema view
function SchemaView({ t }: { t: DbTable }) {
  const targets = linkTargets(t)
  return (
    <div className="db-schema">
      <section>
        <h2 className="db-section-title">Columns</h2>
        <div className="db-grid-wrap">
          <table className="db-grid plain">
            <caption className="sr-only">Columns of {t.name}: type, whether a value is required, its default, the table it links to and what it means</caption>
            <thead><tr><th scope="col">Column</th><th scope="col">Type</th><th scope="col">Required</th><th scope="col">Default</th><th scope="col">Links to</th><th scope="col">Meaning</th></tr></thead>
            <tbody>
              {t.columns.map((c) => (
                <tr key={c.name}>
                  <td className="nowrap"><code>{c.name}</code>{t.primary_key.includes(c.name) && <KeyMark />}</td>
                  <td><code>{c.type}</code></td>
                  <td>{c.nullable ? 'No' : 'Yes'}</td>
                  <td>{c.default ? <code>{c.default}</code> : <span className="v-null" title="No default">–</span>}</td>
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
          <h2 className="db-section-title">Referred to by</h2>
          <ul className="db-list">
            {t.referenced_by.map((r) => <li key={r.name}><Link to={tablePath(r.table)}>{r.table}</Link><span><code>{r.columns.join(', ')}</code> points to <code>{r.ref_columns.join(', ')}</code></span></li>)}
          </ul>
        </section>
      )}
      {t.checks.length > 0 && (
        <section>
          <h2 className="db-section-title">Rules every record must pass</h2>
          <ul className="db-rules">{t.checks.map((c) => {
            const r = ruleText(c.definition)                  // plain words; the database's own wording is the tooltip
            return <li key={c.name} title={r.plain ? c.definition : undefined}>{r.plain ? r.text : <code>{r.text}</code>}</li>
          })}</ul>
        </section>
      )}
      {t.indexes.length > 0 && (
        <section>
          <h2 className="db-section-title">Indexes</h2>
          <ul className="db-rules">{t.indexes.map((x) => <li key={x.name}><code>{x.definition}</code></li>)}</ul>
        </section>
      )}
    </div>
  )
}
