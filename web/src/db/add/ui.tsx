// Pieces shared by Add data and Pending changes: the list of checks, status chips, the steps.
import type { Schemas } from '../../api/client'
import { fmtWhen } from '../shared'
import { checkTitle, plainMessage, STATUS } from './labels'

export type Submission = Schemas['Submission']

/** Pass and fail as a list, failures first. Messages come from the server, in the form's own words (plainMessage:
 *  rows counted from 1, fields named as the form names them); the server's text is the tooltip. */
export function CheckList({ checks }: { checks: Schemas['CheckResult'][] }) {
  const sorted = [...checks].sort((a, b) => Number(a.passed) - Number(b.passed))
  const failed = checks.filter((c) => !c.passed).length
  return (
    <div className="db-checklist">
      <p className={`db-check-sum ${failed ? 'bad' : 'ok'}`} role="status">
        {failed ? `${failed} of ${checks.length} check${checks.length === 1 ? '' : 's'} need${failed === 1 ? 's' : ''} attention`
          : `All ${checks.length} check${checks.length === 1 ? '' : 's'} passed`}
      </p>
      <ul>
        {sorted.map((c, i) => (
          <li key={i} className={c.passed ? 'ok' : 'bad'}>
            <span className="mark" aria-hidden="true">{c.passed ? '✓' : '!'}</span>
            <span>
              <strong>{checkTitle(c.check)}</strong>
              <span className="db-sr">{c.passed ? ' (passed)' : ' (failed)'}</span>
              {c.message && <span className="msg" title={plainMessage(c) !== c.message ? c.message : undefined}>{plainMessage(c)}</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function StatusChip({ status, version }: { status: string; version?: string | null }) {
  const s = STATUS[status] ?? { label: status, tone: 'wait' as const }
  return <span className={`db-status ${s.tone}`}>{s.label}{status === 'released' && version ? ` in ${version}` : ''}</span>
}

// Round 1 PDF §5: the five logged steps of adding a dataset.
const STEPS: { action: string; label: string }[] = [
  { action: '1_template_submitted', label: 'Submitted' },
  { action: '2_checks_run', label: 'Automatic checks' },
  { action: '3_dq_scored', label: 'Data-quality score' },
  { action: '4_approved', label: 'Reviewed by another admin' },
  { action: '5_released', label: 'Published in a release' },
]

export function Timeline({ s }: { s: Submission }) {
  const done = new Map((s.steps ?? []).map((x) => [x.action, x]))
  const rejected = done.get('4_rejected')
  return (
    <ol className="db-timeline">
      {STEPS.map((st) => {
        const d = done.get(st.action) ?? (st.action === '4_approved' ? rejected : undefined)
        const failed = (st.action === '2_checks_run' && s.status === 'checks_failed') || (st.action === '4_approved' && !!rejected)
        const state = d ? (failed ? 'bad' : 'ok') : 'todo'
        return (
          <li key={st.action} className={state}>
            <span className="dot" aria-hidden="true">{state === 'ok' ? '✓' : state === 'bad' ? '!' : ''}</span>
            <span>
              <strong>{st.action === '4_approved' && rejected ? 'Rejected by another admin' : st.label}</strong>
              {d ? <span className="db-muted"> {d.actor === 'system' ? 'automatic' : d.actor} · <time dateTime={d.at}>{fmtWhen(d.at)}</time></span>
                : <span className="db-muted"> not yet</span>}
            </span>
          </li>
        )
      })}
    </ol>
  )
}
