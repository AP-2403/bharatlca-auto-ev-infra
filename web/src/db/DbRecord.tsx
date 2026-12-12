// One record: its fields, the records it links to, the records that refer to it, where its value came from,
// and its history in the audit log.
import { useState } from 'react'
import { Link, useOutletContext, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { db, recordPath, searchPath, tablePath, type DbRecord, type DbTable } from '../api/db'
import { atLeast } from '../auth/access'
import { useAuth } from '../auth/useAuth'
import { Button, ErrorNote, Loading, NotFound, PageShell, Segmented } from '../components'
import { useLoad, useTitle } from '../hooks'
import { fmtInt, fmtWhen } from '../lib/format'
import { actionLabel, actorOf, linkTargets, optionList } from './read'
import { Json, Value, type DbOutlet } from './shared'

type Mode = 'fields' | 'json'
const MODES: { value: Mode; label: string }[] = [{ value: 'fields', label: 'Fields' }, { value: 'json', label: 'JSON' }]

export default function DbRecordPage() {
  const params = useParams()
  const table = params.table ?? ''
  const pk = params['*'] ?? ''
  const { tables } = useOutletContext<DbOutlet>()
  const known = tables.some((t) => t.name === table)
  const schema = useLoad(known ? `schema:${table}` : null, (signal) => db.table(table, signal))
  const rec = useLoad(known ? `record:${table}/${pk}` : null, (signal) => db.record(table, pk, signal))
  const [mode, setMode] = useState<Mode>('fields')
  const error = rec.error ?? schema.error
  const missing = !known || (error instanceof ApiError && error.status === 404)
  useTitle(missing ? 'Page not found' : `${pk} · ${table}`)

  if (!known) {
    return (
      <NotFound title={`There is no table called “${table}”`} text="It may have been renamed, or the address may be mistyped."
        actions={<Button variant="primary" to="/db">Back to the database</Button>} />
    )
  }
  if (missing) {
    return (
      <NotFound title={`No ${table} called “${pk}”`} text="It may have been renamed or removed."
        actions={<>
          <Button variant="primary" to={tablePath(table)}>Back to {table}</Button>
          <Button to={searchPath(pk)}>Search for “{pk}”</Button>
        </>} />
    )
  }
  const crumbs = <><Link to="/db">Database</Link><span aria-hidden="true">/</span><Link to={tablePath(table)}>{table}</Link><span aria-hidden="true">/</span><span>{pk}</span></>
  const r = rec.data
  const t = schema.data
  if (error || !r || !t) {
    return (
      <div className="page page--wide page--start db-page">
        <nav className="crumbs" aria-label="You are here">{crumbs}</nav>
        {error ? <ErrorNote error={error} onRetry={() => { rec.reload(); schema.reload() }} /> : <Loading label="Loading the record" />}
      </div>
    )
  }
  return (
    <PageShell title={r.label ?? `${table} ${r.pk}`} tabTitle={`${pk} · ${table}`} width="wide" align="start" className="db-page"
      crumbs={crumbs}
      intro={r.label ? <code>{r.pk}</code> : undefined}
      actions={<Segmented label="Show as" value={mode} options={MODES} onChange={setMode} />}>
      <div className="db-record">
        <div className="db-record-main">
          {mode === 'json' ? <div className="db-json-card"><Json value={r.record} /></div> : <Fields t={t} r={r} />}
          <ReferredBy t={t} r={r} />
        </div>
        <aside className="db-record-side" aria-label="Source and history">
          <Source r={r} />
          <History r={r} />
        </aside>
      </div>
    </PageShell>
  )
}

/** A column's meaning under its value. A comment that lists numbered options becomes a short list with the
 *  record's own option marked (the stored comment is not changed). */
function Describe({ text, value }: { text: string; value: unknown }) {
  const list = optionList(text)
  if (!list) return <p className="hint">{text}</p>
  return (
    <div className="hint db-options">
      <p>{list.intro}</p>
      <ol>
        {list.items.map((it) => (
          <li key={it.n} className={String(value) === it.n ? 'is-current' : undefined} aria-current={String(value) === it.n ? 'true' : undefined}>
            <span className="db-option-n">{it.n}</span> {it.text}
          </li>
        ))}
      </ol>
    </div>
  )
}

function Fields({ t, r }: { t: DbTable; r: DbRecord }) {
  const targets = linkTargets(t)
  const linkLabel = Object.fromEntries(r.links.filter((l) => l.columns.length === 1).map((l) => [l.columns[0], l.label]))
  return (
    <table className="db-fields">
      <caption className="sr-only">Fields of this record</caption>
      <tbody>
        {t.columns.filter((c) => c.name in r.record).map((c) => {
          const v = r.record[c.name]
          const option = c.description ? optionList(c.description)?.items.find((it) => it.n === String(v)) : undefined
          return (
            <tr key={c.name}>
              <th scope="row">
                <code>{c.name}</code>
                <span className="type">{c.type}</span>
              </th>
              <td>
                <Value value={v} column={c} target={targets[c.name]} full />
                {linkLabel[c.name] && <span className="text-muted"> {linkLabel[c.name]}</span>}
                {option && <span className="text-muted"> · {option.text}</span>}
                {c.description && <Describe text={c.description} value={v} />}
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function ReferredBy({ t, r }: { t: DbTable; r: DbRecord }) {
  if (!r.referenced_by.length) return null
  return (
    <section className="db-section">
      <h2 className="db-section-title">Used by</h2>
      {r.referenced_by.map((ref) => {
        // the full list is the other table filtered to this record
        const key = t.referenced_by.find((x) => x.table === ref.table && x.columns.join() === ref.columns.join())?.ref_columns ?? t.primary_key
        const value = key.length === 1 ? r.record[key[0]] : null
        const all = value !== null && value !== undefined && ref.columns.length === 1
          ? `${tablePath(ref.table)}?${new URLSearchParams({ filter: `${ref.columns[0]}:eq:${String(value)}` })}` : null
        return (
          <div className="db-ref" key={`${ref.table}.${ref.columns.join()}`}>
            <h3>{fmtInt(ref.count)} in <Link to={tablePath(ref.table)}>{ref.table}</Link> <span className="text-muted">through {ref.columns.join(', ')}</span></h3>
            <ul>
              {ref.rows.map((x) => x.pk && (
                <li key={x.pk}><Link to={recordPath(ref.table, x.pk)}>{x.label ?? `${ref.table} ${x.pk}`}</Link></li>
              ))}
            </ul>
            {all && ref.count > ref.rows.length && <Link className="db-more" to={all}>See all {fmtInt(ref.count)}</Link>}
          </div>
        )
      })}
    </section>
  )
}

/** Where the value came from: the provenance record this record points to (or is), and its source document. */
function Source({ r }: { r: DbRecord }) {
  const provPk = r.table === 'provenance' ? r.pk : r.links.find((l) => l.table === 'provenance')?.pk ?? null
  const srcDirect = r.table === 'provenance' ? null : r.links.find((l) => l.table === 'source')?.pk ?? null
  const prov = useLoad(provPk && r.table !== 'provenance' ? `prov:${provPk}` : null, (signal) => db.record('provenance', provPk!, signal))
  const p = r.table === 'provenance' ? r : prov.data
  const srcPk = p?.links.find((l) => l.table === 'source')?.pk ?? srcDirect
  const src = useLoad(srcPk ? `src:${srcPk}` : null, (signal) => db.record('source', srcPk!, signal))
  if (!provPk && !srcPk) return null
  const pv = p?.record
  const s = src.data?.record
  const text = (v: unknown) => (typeof v === 'string' || typeof v === 'number' ? String(v) : null)
  return (
    <section className="card card--flat db-side-card">
      <h2 className="db-section-title">Source</h2>
      {prov.loading || src.loading ? <Loading inline label="Loading the source" /> : null}
      {(prov.error || src.error) && <ErrorNote error={prov.error ?? src.error} onRetry={() => { prov.reload(); src.reload() }} />}
      {s && srcPk && (
        <p className="src-title">
          <Link to={recordPath('source', srcPk)}>{text(s.title) ?? srcPk}</Link>
          <span className="text-muted">{[text(s.publisher), text(s.year), text(s.licence)].filter(Boolean).join(' · ')}</span>
          {text(s.url) && <a href={text(s.url)!} target="_blank" rel="noreferrer">Open the original</a>}
        </p>
      )}
      {pv && (
        <dl>
          {text(pv.page) && <><dt>Page</dt><dd>{text(pv.page)}{text(pv.table_ref) ? `, ${text(pv.table_ref)}` : ''}</dd></>}
          {text(pv.quoted_span) && <><dt>Quoted text</dt><dd><q>{text(pv.quoted_span)}</q></dd></>}
          <dt>Read by</dt><dd>{text(pv.extractor)}{text(pv.extractor_version) ? ` (${text(pv.extractor_version)})` : ''}</dd>
          <dt>Approved by</dt>
          <dd>{text(pv.approver) ? `${text(pv.approver)}${text(pv.approved_at) ? `, ${fmtWhen(text(pv.approved_at)!)}` : ''}` : <span className="text-muted">Not signed off yet</span>}</dd>
        </dl>
      )}
      {provPk && r.table !== 'provenance' && <Link className="db-more" to={recordPath('provenance', provPk)}>Open the provenance record</Link>}
    </section>
  )
}

function History({ r }: { r: DbRecord }) {
  const names = atLeast(useAuth().user?.role, 'editor')
  return (
    <section className="card card--flat db-side-card">
      <h2 className="db-section-title">History</h2>
      {r.history.length === 0 ? <p className="text-muted">No changes are recorded for this record.</p> : (
        <ol className="db-history">
          {r.history.map((h) => (
            <li key={h.id}>
              <time dateTime={h.at}>{fmtWhen(h.at)}</time>
              <span><strong>{actorOf(h.actor, h.action, names).label}</strong> · {actionLabel(h.action).toLowerCase()}</span>
            </li>
          ))}
        </ol>
      )}
      {r.history.length > 0 && r.pk && <Link className="db-more" to={`/db/activity?${new URLSearchParams({ object_id: r.pk })}`}>See it in Data changes <span aria-hidden="true">→</span></Link>}
    </section>
  )
}
