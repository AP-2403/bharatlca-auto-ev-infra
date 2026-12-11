// The change history (/db/activity): every write recorded in audit_log, newest first.
// Click a person, an action or a kind of record to see only those; open an entry to see what changed.
import { Link, useSearchParams } from 'react-router-dom'
import { db, recordPath, type ActivityQuery, type DbAuditEntry } from '../api/db'
import { ErrorNote, fmtInt, fmtWhen, Json, Spinner, useLoad, useTitle } from './shared'

const FILTERS = [
  ['actor', 'by'],
  ['action', 'action'],
  ['object_type', 'kind'],
  ['object_id', 'record'],
] as const
type FilterKey = (typeof FILTERS)[number][0]
const PAGE = 50

export default function DbActivity() {
  useTitle('Change history')
  const [params, setParams] = useSearchParams()
  const offset = Math.max(0, Number(params.get('offset')) || 0)
  const q: ActivityQuery = { limit: PAGE, offset }
  for (const [k] of FILTERS) { const v = params.get(k); if (v) q[k] = v }
  const res = useLoad(`activity:${params}`, () => db.activity(q))

  const set = (k: FilterKey | 'offset', v: string | null) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    if (k !== 'offset') next.delete('offset')
    setParams(next)
  }
  const active = FILTERS.filter(([k]) => params.get(k))
  const total = res.data?.total ?? 0

  return (
    <div className="db-page">
      <div className="db-head">
        <div>
          <h1>Change history</h1>
          <p className="db-sub">Every sign-off, rejection and edit, with who made it and when. Entries are never edited or removed.</p>
        </div>
      </div>

      {active.length > 0 && (
        <div className="db-filters" aria-label="Showing only">
          {active.map(([k, label]) => (
            <span key={k} className="db-chip on">
              {label}: <strong>{k === 'action' ? params.get(k)!.replaceAll('_', ' ') : params.get(k)}</strong>
              <button type="button" aria-label={`Remove ${label} filter`} onClick={() => set(k, null)}>×</button>
            </span>
          ))}
          <button type="button" className="db-btn ghost" onClick={() => setParams({})}>Clear</button>
        </div>
      )}

      {res.error ? <ErrorNote error={res.error} />
        : !res.data ? <Spinner />
          : res.data.entries.length === 0 ? (
            <div className="db-empty"><strong>{active.length ? 'No changes match.' : 'No changes recorded yet.'}</strong></div>
          ) : (
            <>
              <ol className="db-feed">
                {res.data.entries.map((e) => <Entry key={e.id} e={e} pick={set} />)}
              </ol>
              <div className="db-pager">
                <span>{fmtInt(offset + 1)}–{fmtInt(Math.min(offset + PAGE, total))} of {fmtInt(total)}</span>
                <div className="db-pager-buttons">
                  <button type="button" className="db-btn" disabled={offset === 0} onClick={() => set('offset', offset - PAGE > 0 ? String(offset - PAGE) : null)}>Newer</button>
                  <button type="button" className="db-btn" disabled={offset + PAGE >= total} onClick={() => set('offset', String(offset + PAGE))}>Older</button>
                </div>
              </div>
            </>
          )}
    </div>
  )
}

function Entry({ e, pick }: { e: DbAuditEntry; pick: (k: FilterKey, v: string) => void }) {
  const targets = e.targets ?? []
  const changed = e.before != null && e.after != null ? changedKeys(e.before, e.after) : []
  const recorded = e.before == null && e.after != null ? changedKeys({}, e.after) : []
  const tone = /reject|delete|remove/.test(e.action) ? 'bad' : /sign|approve|accept/.test(e.action) ? 'good' : ''
  return (
    <li className={`db-feed-item ${tone}`}>
      <span className="db-feed-dot" aria-hidden="true" />
      <div>
        <div className="db-feed-line">
          <button type="button" className="db-linklike strong" onClick={() => pick('actor', e.actor)} title="Only this person">{e.actor}</button>
          <button type="button" className="db-tag act" onClick={() => pick('action', e.action)} title="Only this action">{e.action.replaceAll('_', ' ')}</button>
          <button type="button" className="db-linklike" onClick={() => pick('object_type', e.object_type)} title="Only this kind of record">{e.object_type}</button>
          {targets.length > 0
            ? targets.slice(0, 4).map((t) => <Link key={`${t.table}/${t.pk}`} to={recordPath(t.table, t.pk)}>{t.label ?? t.pk}</Link>)
            : <code title="This record no longer exists or is not shown here">{e.object_id}</code>}
          {targets.length > 4 && <span className="db-muted">and {targets.length - 4} more</span>}
        </div>
        {(e.before != null || e.after != null) && (
          <details className="db-feed-detail">
            <summary>{changed.length ? `Changed ${list(changed)}` : recorded.length ? `Recorded ${list(recorded)}` : 'Details'}</summary>
            <div className="db-diff">
              {e.before != null && <div><h3>Before</h3><Json value={e.before} /></div>}
              {e.after != null && <div><h3>After</h3><Json value={e.after} /></div>}
            </div>
          </details>
        )}
      </div>
      <time dateTime={e.at} className="db-muted db-feed-time">{fmtWhen(e.at)}</time>
    </li>
  )
}

const list = (keys: string[]) => keys.slice(0, 4).join(', ') + (keys.length > 4 ? '…' : '')

/** Keys whose value differs between before and after (top level only). */
function changedKeys(before: unknown, after: unknown): string[] {
  const obj = (v: unknown) => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : {})
  const b = obj(before), a = obj(after)
  return [...new Set([...Object.keys(b), ...Object.keys(a)])].filter((k) => JSON.stringify(b[k]) !== JSON.stringify(a[k]))
}
