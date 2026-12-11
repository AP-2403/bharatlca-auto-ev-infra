// One record: its fields, the records it links to, the records that refer to it, where its value came from,
// and its history in the audit log.
import { useState } from 'react'
import { Link, useOutletContext, useParams } from 'react-router-dom'
import { db, recordPath, tablePath, type DbRecord, type DbTable } from '../api/db'
import { ErrorNote, fmtInt, fmtWhen, Json, linkTargets, Segmented, Spinner, useLoad, useTitle, Value, type DbOutlet } from './shared'

type Mode = 'fields' | 'json'
const MODES: { value: Mode; label: string }[] = [{ value: 'fields', label: 'Fields' }, { value: 'json', label: 'JSON' }]

export default function DbRecordPage() {
  const params = useParams()
  const table = params.table ?? ''
  const pk = params['*'] ?? ''
  const { tables } = useOutletContext<DbOutlet>()
  useTitle(`${pk} · ${table}`)
  const known = tables.some((t) => t.name === table)
  const schema = useLoad(`schema:${table}`, () => (known ? db.table(table) : Promise.resolve(null)))
  const rec = useLoad(`record:${table}/${pk}`, () => (known ? db.record(table, pk) : Promise.resolve(null)))
  const [mode, setMode] = useState<Mode>('fields')

  if (!known) {
    return <div className="db-page"><div className="db-note bad" role="alert"><strong>There is no table “{table}”.</strong><span><Link to="/db">Back to all tables</Link></span></div></div>
  }
  const error = rec.error ?? schema.error
  const r = rec.data
  const t = schema.data
  return (
    <div className="db-page">
      <nav className="db-crumbs" aria-label="Where you are">
        <Link to="/db">Database</Link><span aria-hidden="true">/</span><Link to={tablePath(table)}>{table}</Link><span aria-hidden="true">/</span><span>{pk}</span>
      </nav>
      {error ? (
        <>
          <ErrorNote error={error} />
          <p><Link to={tablePath(table)}>Back to {table}</Link></p>
        </>
      ) : !r || !t ? <Spinner /> : (
        <>
          <header className="db-head">
            <div>
              <h1>{r.label ?? `${table} ${r.pk}`}</h1>
              {r.label && <p className="db-sub"><code>{r.pk}</code></p>}
            </div>
            <div className="db-head-tools">
              <Segmented label="Show as" value={mode} options={MODES} onChange={setMode} />
            </div>
          </header>
          <div className="db-record">
            <div className="db-record-main">
              {mode === 'json' ? <Json value={r.record} /> : <Fields t={t} r={r} />}
              <ReferredBy t={t} r={r} />
            </div>
            <aside className="db-record-side">
              <Source r={r} />
              <History r={r} />
            </aside>
          </div>
        </>
      )}
    </div>
  )
}

function Fields({ t, r }: { t: DbTable; r: DbRecord }) {
  const targets = linkTargets(t)
  const linkLabel = Object.fromEntries(r.links.filter((l) => l.columns.length === 1).map((l) => [l.columns[0], l.label]))
  return (
    <table className="db-fields">
      <tbody>
        {t.columns.filter((c) => c.name in r.record).map((c) => (
          <tr key={c.name}>
            <th scope="row">
              <code>{c.name}</code>
              <span className="type">{c.type}</span>
            </th>
            <td>
              <Value value={r.record[c.name]} column={c} target={targets[c.name]} full />
              {linkLabel[c.name] && <span className="db-muted"> {linkLabel[c.name]}</span>}
              {c.description && <p className="db-hint">{c.description}</p>}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function ReferredBy({ t, r }: { t: DbTable; r: DbRecord }) {
  if (!r.referenced_by.length) return null
  return (
    <section>
      <h2>Used by</h2>
      {r.referenced_by.map((ref) => {
        // the full list is the other table filtered to this record
        const key = t.referenced_by.find((x) => x.table === ref.table && x.columns.join() === ref.columns.join())?.ref_columns ?? t.primary_key
        const value = key.length === 1 ? r.record[key[0]] : null
        const all = value !== null && value !== undefined && ref.columns.length === 1
          ? `${tablePath(ref.table)}?${new URLSearchParams({ filter: `${ref.columns[0]}:eq:${String(value)}` })}` : null
        return (
          <div className="db-ref" key={`${ref.table}.${ref.columns.join()}`}>
            <h3>{fmtInt(ref.count)} in <Link to={tablePath(ref.table)}>{ref.table}</Link> <span className="db-muted">through {ref.columns.join(', ')}</span></h3>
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
  const prov = useLoad(`prov:${provPk}`, () => (provPk && r.table !== 'provenance' ? db.record('provenance', provPk) : Promise.resolve(null)))
  const p = r.table === 'provenance' ? r : prov.data
  const srcPk = p?.links.find((l) => l.table === 'source')?.pk ?? srcDirect
  const src = useLoad(`src:${srcPk}`, () => (srcPk ? db.record('source', srcPk) : Promise.resolve(null)))
  if (!provPk && !srcPk) return null
  const pv = p?.record
  const s = src.data?.record
  const text = (v: unknown) => (typeof v === 'string' || typeof v === 'number' ? String(v) : null)
  return (
    <section className="db-panel">
      <h2>Source</h2>
      {(provPk && !p && prov.loading) || (srcPk && !s && src.loading) ? <p className="db-muted">Loading…</p> : null}
      {s && srcPk && (
        <p className="src-title">
          <Link to={recordPath('source', srcPk)}>{text(s.title) ?? srcPk}</Link>
          <span className="db-muted">{[text(s.publisher), text(s.year), text(s.licence)].filter(Boolean).join(' · ')}</span>
          {text(s.url) && <a href={text(s.url)!} target="_blank" rel="noreferrer">Open the original</a>}
        </p>
      )}
      {pv && (
        <dl>
          {text(pv.page) && <><dt>Page</dt><dd>{text(pv.page)}{text(pv.table_ref) ? `, ${text(pv.table_ref)}` : ''}</dd></>}
          {text(pv.quoted_span) && <><dt>Quoted text</dt><dd><q>{text(pv.quoted_span)}</q></dd></>}
          <dt>Read by</dt><dd>{text(pv.extractor)}{text(pv.extractor_version) ? ` (${text(pv.extractor_version)})` : ''}</dd>
          <dt>Approved by</dt>
          <dd>{text(pv.approver) ? `${text(pv.approver)}${text(pv.approved_at) ? `, ${fmtWhen(text(pv.approved_at)!)}` : ''}` : <span className="db-muted">not signed off yet</span>}</dd>
        </dl>
      )}
      {provPk && r.table !== 'provenance' && <Link className="db-more" to={recordPath('provenance', provPk)}>Open the provenance record</Link>}
    </section>
  )
}

function History({ r }: { r: DbRecord }) {
  return (
    <section className="db-panel">
      <h2>History</h2>
      {r.history.length === 0 ? <p className="db-muted">No changes are recorded for this record.</p> : (
        <ol className="db-history">
          {r.history.map((h) => (
            <li key={h.id}>
              <time dateTime={h.at}>{fmtWhen(h.at)}</time>
              <span><strong>{h.actor}</strong> · {h.action.replaceAll('_', ' ')}</span>
            </li>
          ))}
        </ol>
      )}
      {r.history.length > 0 && r.pk && <Link className="db-link small" to={`/db/activity?${new URLSearchParams({ object_id: r.pk })}`}>Open in change history →</Link>}
    </section>
  )
}
