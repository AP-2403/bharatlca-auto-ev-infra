// Data changes (/db/activity): every write recorded in audit_log, newest first, in plain words.
// Pick who, what or which kind of record to see only those; open an entry to see exactly what was stored.
// Names of people are shown to accounts that add or review data only (read.ts actorOf).
import { Link, useSearchParams } from 'react-router-dom'
import { db, recordPath, tablePath, type ActivityQuery, type DbAuditEntry } from '../api/db'
import { atLeast } from '../auth/access'
import { useAuth } from '../auth/useAuth'
import { Button, EmptyNote, ErrorNote, Loading, PageShell } from '../components'
import { useLoad } from '../hooks'
import { fmtInt, fmtSig, fmtWhen } from '../lib/format'
import { actionLabel, actionTone, actorOf, keyLabel, kindLabel } from './read'
import { Json } from './shared'

const FILTERS = [
  ['actor', 'Who'],
  ['action', 'What'],
  ['object_type', 'Kind'],
  ['object_id', 'Record'],
] as const
type FilterKey = (typeof FILTERS)[number][0]
const PAGE = 50

export default function DbActivity() {
  const [params, setParams] = useSearchParams()
  const names = atLeast(useAuth().user?.role, 'editor')
  const offset = Math.max(0, Number(params.get('offset')) || 0)
  const q: ActivityQuery = { limit: PAGE, offset }
  for (const [k] of FILTERS) { const v = params.get(k); if (v) q[k] = v }
  const res = useLoad(`activity:${params}`, (signal) => db.activity(q, signal))

  const set = (k: FilterKey | 'offset', v: string | null) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    if (k !== 'offset') next.delete('offset')
    setParams(next)
  }
  const active = FILTERS.filter(([k]) => params.get(k))
  const shownValue = (k: FilterKey, v: string) =>
    k === 'action' ? actionLabel(v) : k === 'object_type' ? kindLabel(v) : k === 'actor' ? actorOf(v, '', names).label : v
  const total = res.data?.total ?? 0
  const entries = res.data?.entries ?? []

  return (
    <PageShell title="Data changes" width="wide" align="start" className="db-page"
      intro="Every sign-off, rejection and import, with when it happened. Entries are never edited or removed.">
      {active.length > 0 && (
        <div className="cluster db-active-filters" role="group" aria-label="Showing only">
          {active.map(([k, label]) => (
            <span key={k} className="chip chip--on chip--removable">
              {label}: {shownValue(k, params.get(k)!)}
              <button type="button" className="chip__x" aria-label={`Remove the ${label.toLowerCase()} filter`} onClick={() => set(k, null)}>×</button>
            </span>
          ))}
          <Button variant="ghost" size="sm" onClick={() => setParams({})}>Show everything</Button>
        </div>
      )}

      {res.error ? <ErrorNote error={res.error} onRetry={res.reload} />
        : !res.data ? <Loading label="Loading the changes" />
          : entries.length === 0 ? (
            active.length
              ? <EmptyNote boxed title="No changes match" hint="Remove a filter to see more." action={<Button onClick={() => setParams({})}>Show everything</Button>} />
              : <EmptyNote boxed title="No changes recorded yet" hint="Imports, sign-offs and reviews appear here as they happen." />
          ) : (
            <div className={res.stale ? 'is-stale' : undefined}>
              <ol className="db-feed">
                {entries.map((e) => <Entry key={e.id} e={e} pick={set} names={names} />)}
              </ol>
              <div className="db-pager">
                <span>{fmtInt(offset + 1)}–{fmtInt(Math.min(offset + PAGE, total))} of {fmtInt(total)}</span>
                <div className="cluster">
                  <Button size="sm" disabled={offset === 0} onClick={() => set('offset', offset - PAGE > 0 ? String(offset - PAGE) : null)}>Newer</Button>
                  <Button size="sm" disabled={offset + PAGE >= total} onClick={() => set('offset', String(offset + PAGE))}>Older</Button>
                </div>
              </div>
            </div>
          )}
      <p className="ref-line">The same entries, as stored: the <Link to={tablePath('audit_log')}>audit_log</Link> table.</p>
    </PageShell>
  )
}

function Entry({ e, pick, names }: { e: DbAuditEntry; pick: (k: FilterKey, v: string) => void; names: boolean }) {
  const targets = e.targets ?? []
  const who = actorOf(e.actor, e.action, names)
  const summary = describe(e)
  return (
    <li className={`db-feed-item ${actionTone(e.action)}`}>
      <span className="db-feed-dot" aria-hidden="true" />
      <div className="db-feed-body">
        <p className="db-feed-line">
          {who.hidden
            ? <span className="db-feed-who">{who.label}</span>
            : <button type="button" className="link db-feed-who" onClick={() => pick('actor', e.actor)} title={who.machine ? `${e.actor} · show only these` : 'Show only this person'}>{who.label}</button>}
          {' '}
          <button type="button" className="link link--quiet" onClick={() => pick('action', e.action)} title="Show only this kind of change">{actionLabel(e.action).toLowerCase()}</button>
          {targets.length > 0 && <>{': '}{targets.slice(0, 4).map((t, i) => (
            <span key={`${t.table}/${t.pk}`}>{i > 0 && ', '}<Link to={recordPath(t.table, t.pk)}>{t.label ?? t.pk}</Link></span>
          ))}</>}
          {targets.length > 4 && <span className="text-muted"> and {fmtInt(targets.length - 4)} more</span>}
          {targets.length === 0 && e.object_id && <span className="text-muted" title="This record is no longer stored, or is not shown here">: {e.object_id}</span>}
        </p>
        <p className="db-feed-meta">
          <button type="button" className="link link--quiet" onClick={() => pick('object_type', e.object_type)} title="Show only this kind of record">{kindLabel(e.object_type)}</button>
          {summary && <span> · {summary}</span>}
        </p>
        {(e.before != null || e.after != null) && (
          <details className="disclosure db-feed-detail">
            <summary>What was stored</summary>
            <div className="db-diff">
              {e.before != null && <div><h3>Before</h3><Json value={e.before} /></div>}
              {e.after != null && <div><h3>After</h3><Json value={e.after} /></div>}
            </div>
          </details>
        )}
      </div>
      <time dateTime={e.at} className="text-muted db-feed-time">{fmtWhen(e.at)}</time>
    </li>
  )
}

/** One short line on what changed: the fields that differ ("status now approved"), or the values recorded
 *  ("values approved: 12, lines: 4"). The exact record stays under "What was stored". */
function describe(e: DbAuditEntry): string {
  const obj = (v: unknown) => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : {})
  const b = obj(e.before), a = obj(e.after)
  const val = (v: unknown) => (typeof v === 'number' ? (Number.isInteger(v) ? fmtInt(v) : fmtSig(v, 3)) : String(v).replaceAll('_', ' '))
  if (e.before != null && e.after != null) {
    const keys = [...new Set([...Object.keys(b), ...Object.keys(a)])].filter((k) => JSON.stringify(b[k]) !== JSON.stringify(a[k]))
    const one = (k: string) => (typeof a[k] === 'string' || typeof a[k] === 'number' ? `${keyLabel(k)} now ${val(a[k])}` : keyLabel(k))
    return keys.length ? keys.slice(0, 3).map(one).join(', ') + (keys.length > 3 ? '…' : '') : ''
  }
  const facts = Object.entries(a).filter(([, v]) => typeof v === 'number' || (typeof v === 'string' && v.trim() !== '' && v.length <= 40))
  return facts.slice(0, 3).map(([k, v]) => `${keyLabel(k)}: ${val(v)}`).join(', ')
}
