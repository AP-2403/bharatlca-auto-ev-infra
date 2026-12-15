// Pieces shared by Add data and Submissions: the list of checks, the status badge, the steps.
import type { Schemas } from '../../api/client'
import { Badge, type BadgeTone } from '../../components'
import { fmtCount, fmtWhen } from '../../lib/format'
import { checkTitle, flagCount, isFlag, plainMessage, STATUS } from './labels'

export type Submission = Schemas['Submission']

/** Pass and fail as a list, failures first. Messages come from the server, in the form's own words (plainMessage:
 *  rows counted from 1, fields named as the form names them); the server's text is the tooltip. */
export function CheckList({ checks }: { checks: Schemas['CheckResult'][] }) {
  const sorted = [...checks].sort((a, b) => Number(a.passed) - Number(b.passed))
  const flagged = flagCount(checks)
  const failed = checks.filter((c) => !c.passed).length - flagged
  return (
    <div className="dbw-checks">
      <p className={`dbw-checks__sum ${failed ? 'is-bad' : flagged ? 'is-flag' : 'is-ok'}`} role="status">
        {failed ? `${failed} of ${fmtCount(checks.length, 'check')} need${failed === 1 ? 's' : ''} attention`
          : flagged ? `Nothing refused. ${fmtCount(flagged, 'check')} ask${flagged === 1 ? 's' : ''} the reviewer for a note`
            : `All ${fmtCount(checks.length, 'check')} passed`}
      </p>
      <ul>
        {sorted.map((c, i) => (
          <li key={i} className={c.passed ? 'is-ok' : isFlag(c) ? 'is-flag' : 'is-bad'}>
            <span className="dbw-checks__mark" aria-hidden="true">{c.passed ? '✓' : isFlag(c) ? '?' : '!'}</span>
            <span>
              <strong>{checkTitle(c.check)}</strong>
              <span className="sr-only">{c.passed ? ' (passed)' : isFlag(c) ? ' (for the reviewer)' : ' (failed)'}</span>
              {c.message && <span className="dbw-checks__text" title={plainMessage(c) !== c.message ? c.message : undefined}>{plainMessage(c)}</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Waiting is amber, approved and published are green, failed and rejected are red: the words carry the meaning. */
const TONE: Record<string, BadgeTone> = { wait: 'warning', ok: 'success', done: 'accent', bad: 'danger' }

export function StatusChip({ status, version }: { status: string; version?: string | null }) {
  const s = STATUS[status] ?? { label: status, tone: 'wait' as const }
  return <Badge tone={TONE[s.tone]}>{s.label}{status === 'released' && version ? ` in ${version}` : ''}</Badge>
}

// The five logged steps of adding a dataset (the Round 1 brief's data-collection loop).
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
    <ol className="dbw-timeline">
      {STEPS.map((st) => {
        const d = done.get(st.action) ?? (st.action === '4_approved' ? rejected : undefined)
        const failed = (st.action === '2_checks_run' && s.status === 'checks_failed') || (st.action === '4_approved' && !!rejected)
        const state = d ? (failed ? 'is-bad' : 'is-ok') : 'is-todo'
        return (
          <li key={st.action} className={state}>
            <span className="dbw-timeline__dot" aria-hidden="true">{state === 'is-ok' ? '✓' : state === 'is-bad' ? '!' : ''}</span>
            <span>
              <strong>{st.action === '4_approved' && rejected ? 'Rejected by another admin' : st.label}</strong>
              {d ? <span className="text-muted"> {d.actor === 'system' ? 'automatic' : d.actor} · <time dateTime={d.at}>{fmtWhen(d.at)}</time></span>
                : <span className="text-muted"> not yet</span>}
            </span>
          </li>
        )
      })}
    </ol>
  )
}
