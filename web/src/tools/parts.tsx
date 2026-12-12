// Small pieces the Calculator's pages share, built only from the kit: the state of a slow calculation (with
// Cancel), the data-quality badge of a result, and the quiet reference line at the foot of a card.
import { useId, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { DQBadge } from '../api/client'
import { Badge, Button, ErrorNote, Field, Loading, Msg } from '../components'
import { fmtNum, fmtPct } from '../lib/format'
import { retryAfter } from './calc'
import type { Calc } from './useCalc'

/** Where a calculation stands, in one place above its results:
 *  - first answer on its way: "Calculating…  This can take up to a minute." with Cancel;
 *  - a newer answer on its way while the last one is still shown: a quiet "Updating…" with Cancel;
 *  - cancelled: a short note and "Calculate again";
 *  - failed: the plain error with "Try again" (a busy engine is said as such).
 *  Nothing is rendered once the answer is in. */
export function CalcStatus({ q, label = 'Calculating', note = 'This can take up to a minute.' }: {
  q: Pick<Calc<unknown>, 'data' | 'error' | 'loading' | 'cancelled' | 'cancel' | 'resume' | 'reload'>
  label?: string
  note?: string
}) {
  if (q.cancelled) {
    return (
      <Msg tone="info" className="calc-status">
        Calculation stopped. <Button size="sm" onClick={q.resume}>Calculate again</Button>
      </Msg>
    )
  }
  if (q.error) {
    const wait = retryAfter(q.error)
    return wait !== null
      ? <ErrorNote error={q.error} title="The calculator is busy." onRetry={q.reload}
          text={`Many calculations ran in the last minute. Try again in ${Math.ceil(wait)} seconds.`} />
      : <ErrorNote error={q.error} onRetry={q.reload} />
  }
  if (!q.loading) return null
  return (
    <div className="calc-status cluster">
      {q.data ? <Loading inline label="Updating" /> : <Loading label={label} note={note} />}
      <Button size="sm" variant="ghost" onClick={q.cancel}>Cancel</Button>
    </div>
  )
}

/** The data quality of a result in plain words: "Data quality 2.3 of 5 · 51% stand-in data", plus a warning badge
 *  when synthetic (test) data is part of it. The full explanation is a tip a finger or a keyboard can reach. */
export function DqBadge({ dq }: { dq?: DQBadge | null }) {
  if (!dq) return <Badge>Data quality not scored yet</Badge>
  const tip = 'Data quality score: the contribution-weighted pedigree, 1 best to 5 worst. Stand-in data: the share of the result that comes from international data used in place of Indian data.'
    + (dq.gapfill_max ? ` The most distant gap-filling step used is level ${dq.gapfill_max} of 5.` : '')
  return (
    <span className="cluster dq">
      <span className="tip" data-tip={tip} tabIndex={0}>
        <Badge tone={dq.proxy_share > 0.5 ? 'warning' : 'neutral'}>
          Data quality {fmtNum(dq.mean_dqi, 1)} of 5 · {fmtPct(dq.proxy_share)} stand-in data
        </Badge>
      </span>
      {dq.synthetic ? <Badge tone="warning">Synthetic data</Badge> : null}
    </span>
  )
}

/** The one quiet line where codes for reviewers may appear (brief sections, assumption ids): at the end of a card,
 *  pointing to the methodology in Docs. */
export function RefLine({ children, to = '/docs/methodology', label = 'Methodology' }: { children: ReactNode; to?: string; label?: string }) {
  return <p className="ref-line">Reference: {children} · <Link className="link link--quiet" to={to}>{label}</Link></p>
}

/** A slider with its label, its current value at the end of the label (fixed width, so nothing shifts while it
 *  moves) and a help line. The kit has no slider; this is the native one in the accent colour. */
export function RangeField({ label, shown, help, value, min, max, step, disabled, onChange }: {
  label: string; shown: string; help?: ReactNode; value: number; min: number; max: number; step: number; disabled?: boolean
  onChange: (v: number) => void
}) {
  const id = useId()
  return (
    <Field htmlFor={id} label={<span className="calc-range-label"><span>{label}</span><span className="calc-value">{shown}</span></span>} help={help} quietHelp>
      <input id={id} type="range" className="calc-range" min={min} max={max} step={step} value={value} disabled={disabled}
        aria-valuetext={shown} onChange={(e) => onChange(Number(e.target.value))} />
    </Field>
  )
}
