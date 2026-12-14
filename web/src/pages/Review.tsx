// Review queue (/tools/review, admins): values the AI-assisted extraction read from company sustainability reports.
// Each was checked automatically (unit, plausible range, the quoted text found word for word, the report's own
// totals, a second rule-based reading); nothing reaches the database until a person approves it here and a second
// person approves the resulting template in Add data. Decisions are recorded as the signed-in admin (A-C-03).
// Assisted review (A-N3-11 to A-N3-14): written rules suggest the five scores, a decision and a note for each value
// and say why; the reviewer can ask about one value and gets an answer from that value's record. Nothing is
// decided until the signed-in person presses a button.
import { useState } from 'react'
import { api, type Schemas } from '../api/client'
import { useAuth } from '../auth/useAuth'
import { recordedAs } from '../auth/recordedAs'
import { Badge, Button, Card, Checkbox, ConfirmButton, DataTable, Disclosure, EmptyNote, ErrorNote, Field, Loading, Msg, PageShell, Segmented, Select, TextArea, TextInput } from '../components'
import { useAction, useLoad } from '../hooks'
import { fmtCount, fmtExact, fmtInt, fmtWhen, MISSING } from '../lib/format'
import { RefLine } from '../tools/parts'
import { REVIEW_STATUS } from '../tools/words'

type Item = Schemas['ReviewItem']
type Assist = Schemas['ReviewAssist']
type Answer = Schemas['ReviewAnswer']
type Ped = Record<string, string>
type Status = 'pending' | 'approved' | 'rejected' | 're_extract' | 'all'
type Extracted = Record<string, string | number | null | undefined>

const PED = ['reliability', 'completeness', 'temporal', 'geographic', 'technological'] as const
const PED_LABEL: Record<(typeof PED)[number], string> = { reliability: 'Reliability', completeness: 'Completeness', temporal: 'Time', geographic: 'Place', technological: 'Technology' }
const Q_LABEL: Record<string, string> = {
  energy_total: 'Total energy', energy_intensity_physical: 'Energy per unit made',
  scope1: 'Direct emissions (scope 1)', scope2: 'Electricity emissions (scope 2)', ghg_intensity_physical: 'Scope 1 and 2 per unit made',
}
const SHOW: { value: Status; label: string }[] = [
  { value: 'pending', label: 'Waiting' }, { value: 'approved', label: 'Approved' }, { value: 're_extract', label: 'Needs another look' },
  { value: 'rejected', label: 'Rejected' }, { value: 'all', label: 'All' },
]
const SUGGESTED: Record<Assist['decision'], { label: string; tone: 'success' | 'info' | 'danger' | 'warning' }> = {
  approve: { label: 'Approve', tone: 'success' }, re_extract: { label: 'Needs another look', tone: 'info' },
  reject: { label: 'Reject', tone: 'danger' }, hold: { label: 'Decide yourself', tone: 'warning' },
}
const VERDICT: Record<Answer['verdict'], string | null> = {
  reviewer_right: 'You are right', partly_right: 'You are partly right', reviewer_wrong: 'The suggestion stands', question_only: null,
}
const ex = (it: Item) => it.extracted as unknown as Extracted
const shown = (v: unknown) => (typeof v === 'number' ? fmtExact(v) : String(v ?? MISSING))
const quantity = (q: unknown) => Q_LABEL[String(q)] ?? String(q ?? MISSING)

function StatusBadge({ status }: { status: string }) {
  const s = REVIEW_STATUS[status] ?? { label: status, tone: 'neutral' as const }
  return <Badge tone={s.tone}>{s.label}</Badge>
}

/** What the automatic checks found, in words. */
function Tally({ checks }: { checks: Schemas['CheckResult'][] }) {
  const hard = checks.filter((c) => !c.passed && c.severity !== 'flag').length
  const flag = checks.filter((c) => !c.passed && c.severity === 'flag').length
  if (hard) return <Badge tone="danger">{fmtCount(hard, 'check')} failed</Badge>
  if (flag) return <Badge tone="warning">{fmtCount(flag, 'flag')}</Badge>
  return <Badge tone="success">All {fmtInt(checks.length)} passed</Badge>
}

function Suggested({ decision }: { decision: Assist['decision'] }) {
  const s = SUGGESTED[decision]
  return <Badge tone={s.tone}>{s.label}</Badge>
}

/** What the rules suggest for this value and why, in words, with the full explanation behind a click. */
function Why({ a }: { a: Assist }) {
  return (
    <div className="stack stack--sm">
      <p className="calc-note"><strong>Suggested:</strong> <Suggested decision={a.decision} /></p>
      <ul className="calc-why">{a.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      <Disclosure summary="Read the full explanation">
        <div className="stack stack--sm">
          <p className="calc-note">{a.explanation.read}</p>
          <ul className="calc-why">
            {a.scores.map((s) => <li key={s.key}><strong>{PED_LABEL[s.key]} {s.score}.</strong> {s.why}</li>)}
          </ul>
          <p className="text-muted calc-note">{a.explanation.limits}</p>
        </div>
      </Disclosure>
    </div>
  )
}

/** Questions about one value. The assistant answers from the value's record; a change it proposes fills the form
 *  below only when the reviewer presses "Use this", and is decided by the reviewer (A-N3-14). */
function Ask({ it, on, canDecide, onUse }: { it: Item; on: boolean; canDecide: boolean; onUse: (c: NonNullable<Answer['change']>) => void }) {
  const past = useLoad(`review-questions:${it.id}`, (signal) => api.reviewQuestions(it.id, signal))
  const [more, setMore] = useState<Answer[]>([])
  const [q, setQ] = useState('')
  const act = useAction()
  const all = [...(past.data ?? []), ...more]
  const ask = () => { void act.run('ask', () => api.reviewAsk(it.id, q)).then((r) => { if (r) { setMore((m) => [...m, r]); setQ('') } }) }
  return (
    <Disclosure summary={`Ask about this review${all.length ? ` (${fmtCount(all.length, 'question')})` : ''}`} defaultOpen={all.length > 0}>
      <div className="stack stack--sm">
        {past.error && <ErrorNote error={past.error} onRetry={past.reload} />}
        {all.map((x) => (
          <div key={x.at} className="calc-qa">
            <p className="calc-note"><strong>You:</strong> {x.question}</p>
            <p className="calc-note">{VERDICT[x.verdict] && <Badge tone={x.verdict === 'reviewer_wrong' ? 'neutral' : 'success'}>{VERDICT[x.verdict]}</Badge>} {x.answer}</p>
            {x.change && (
              <p className="calc-note">
                <strong>Proposed change:</strong>{' '}
                {[
                  ...Object.entries(x.change.pedigree ?? {}).map(([k, v]) => `${PED_LABEL[k as (typeof PED)[number]] ?? k} ${String(v)}`),
                  ...(x.change.decision ? [`decision “${SUGGESTED[x.change.decision].label}”`] : []),
                  ...(x.change.note ? [`note “${x.change.note}”`] : []),
                ].join(', ')}.{' '}
                {canDecide && <Button size="sm" variant="ghost" onClick={() => onUse(x.change!)}>Use this</Button>}
              </p>
            )}
          </div>
        ))}
        {on ? (
          <>
            <Field label="Your question" help="For example: why is reliability 2 and not 1? Or: I think this is the previous year's figure.">
              <TextArea value={q} onChange={setQ} rows={2} />
            </Field>
            <div className="cluster">
              <Button disabled={!q.trim()} busy={act.busy === 'ask'} onClick={ask}>Ask</Button>
              <span className="text-muted calc-note">Answered by an AI model from this value's record. It changes nothing by itself; questions and answers are kept with the review.</span>
            </div>
          </>
        ) : <p className="text-muted calc-note">The question assistant is not set up on this copy (it needs an AI key and a network). The explanation above does not need it.</p>}
        <Msg bad={act.bad} />
      </div>
    </Disclosure>
  )
}

function Decide({ it, reviewer, ped, setPed, note, setNote, hint, onDone }: {
  it: Item; reviewer: string; ped: Ped; setPed: (p: Ped) => void; note: string; setNote: (n: string) => void
  hint: Assist['decision'] | null; onDone: () => void
}) {
  const act = useAction()
  const full = PED.every((k) => ped[k])
  const go = (decision: 'approve' | 'reject' | 're_extract', done: string) => {
    const pedigree = full ? (Object.fromEntries(PED.map((k) => [k, Number(ped[k])])) as Schemas['Pedigree']) : undefined
    act.run(decision, () => api.reviewDecide(it.id, { decision, pedigree: decision === 'approve' ? pedigree : undefined, note: note || undefined }), done)
      .then((r) => { if (r) onDone() })
  }
  if (it.status !== 'pending') {
    return (
      <p className="text-muted calc-note">
        <StatusBadge status={it.status} /> by {it.reviewer ?? MISSING}{it.decided_at ? `, ${fmtWhen(it.decided_at)}` : ''}{it.note ? ` · “${it.note}”` : ''}
      </p>
    )
  }
  const why = !reviewer ? 'Deciding needs an admin account.' : it.hard_failed ? 'A value with a failed check cannot be approved.'
    : !full ? 'Give all five data quality scores to approve.' : null
  return (
    <div className="stack">
      <p className="text-muted calc-note">Approving sets the data quality of the value: five scores, 1 best to 5 worst. A flag needs a note. Suggested scores are filled in; change any of them.</p>
      <div className="calc-grid calc-grid--tight">
        {PED.map((k) => (
          <Field key={k} label={PED_LABEL[k]}>
            <Select value={ped[k] ?? ''} onChange={(v) => setPed({ ...ped, [k]: v })}
              options={[{ value: '', label: 'Choose…' }, ...[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n) }))]} />
          </Field>
        ))}
      </div>
      <Field label="Note"><TextInput value={note} onChange={setNote} /></Field>
      <div className="cluster">
        <Button variant={hint === 'approve' || !hint ? 'primary' : undefined} disabled={!!why} busy={act.busy === 'approve'} onClick={() => go('approve', 'Approved.')}>Approve</Button>
        <Button variant={hint === 're_extract' ? 'primary' : undefined} disabled={!reviewer} busy={act.busy === 're_extract'} onClick={() => go('re_extract', 'Sent back for another look.')}>Needs another look</Button>
        <Button variant="danger" disabled={!reviewer} busy={act.busy === 'reject'} onClick={() => go('reject', 'Rejected.')}>Reject</Button>
      </div>
      {why && <p className="text-muted calc-note">{why}</p>}
      <p className="text-muted calc-note">Recorded as {reviewer}.</p>
      <Msg ok={act.ok} bad={act.bad} />
    </div>
  )
}

/** The question box and the decision form of one value. It is mounted once the suggestion is known, so the form
 *  starts with the suggested scores and note; what the reviewer changes afterwards stays. */
function Form({ it, a, assistant, reviewer, onDone }: { it: Item; a: Assist | null; assistant: boolean; reviewer: string; onDone: () => void }) {
  const fill = a && it.status === 'pending'
  const [ped, setPed] = useState<Ped>(() => (fill ? Object.fromEntries(a.scores.map((s) => [s.key, String(s.score)])) : {}))
  const [note, setNote] = useState(() => (fill ? a.note ?? '' : ''))
  const [hint, setHint] = useState<Assist['decision'] | null>(() => (fill ? a.decision : null))
  const use = (c: NonNullable<Answer['change']>) => {
    if (c.pedigree) setPed((p) => ({ ...p, ...Object.fromEntries(Object.entries(c.pedigree ?? {}).map(([k, v]) => [k, String(v)])) }))
    if (c.note) setNote(c.note)
    if (c.decision) setHint(c.decision)
  }
  return (
    <>
      <Ask it={it} on={assistant} canDecide={it.status === 'pending'} onUse={use} />
      <Decide it={it} reviewer={reviewer} ped={ped} setPed={setPed} note={note} setNote={setNote} hint={hint} onDone={onDone} />
    </>
  )
}

function Detail({ it, reviewer, onDone }: { it: Item; reviewer: string; onDone: () => void }) {
  const e = ex(it)
  const assist = useLoad(`review-assist:${it.id}`, (signal) => api.reviewAssist([it.id], signal))
  const a = assist.data?.items[0] ?? null
  const meaning = (check: string) => a?.explanation.checks.find((c) => c.check === check)?.meaning ?? check
  return (
    <Card title={`${String(e.entity)}: ${quantity(e.quantity)}, FY ${String(e.period)}`}
      intro={`${shown(e.value)} ${String(e.unit ?? '')} · page ${it.page ?? MISSING}${it.table_ref ? `, ${it.table_ref}` : ''} · read by ${String(e.extractor ?? '')}${it.model_version && it.model_version !== e.extractor ? ` (${it.model_version})` : ''}`}>
      <blockquote className="calc-quote">“{String(e.quoted_span)}”</blockquote>
      {assist.error ? <ErrorNote error={assist.error} onRetry={assist.reload} /> : a ? <Why a={a} /> : <Loading label="Working out a suggestion" />}
      <DataTable caption="Automatic checks on this value" plain rows={it.checks} rowKey={(c, i) => `${c.check}-${i}`} columns={[
        { key: 'c', header: 'Check', rowHeader: true, render: (c) => meaning(c.check) },
        { key: 'r', header: 'Result', render: (c) => (c.passed ? <Badge tone="success">Passed</Badge> : c.severity === 'flag' ? <Badge tone="warning">Flagged</Badge> : <Badge tone="danger">Failed</Badge>) },
        { key: 'd', header: 'Detail', render: (c) => <span className="text-muted">{c.message}</span> },
      ]} />
      {(a || assist.error) && <Form key={a ? 'suggested' : 'plain'} it={it} a={a} assistant={assist.data?.assistant ?? false} reviewer={reviewer} onDone={onDone} />}
      <p className="text-muted calc-note">Document fingerprint {it.doc_sha256?.slice(0, 12) ?? MISSING}…</p>
    </Card>
  )
}

/** The chosen values with what the rules suggest for each. One press approves the suggested ones as the signed-in
 *  person; the others stay in the queue for their own card (A-N3-13). */
function Prepared({ ids, items, reviewer, onOpen, onClose, onDone }: {
  ids: number[]; items: Item[]; reviewer: string; onOpen: (it: Item) => void; onClose: () => void; onDone: () => void
}) {
  const key = ids.join(',')
  const plan = useLoad(`review-plan:${key}`, (signal) => api.reviewAssist(ids, signal))
  const act = useAction()
  const [result, setResult] = useState<{ approved: number; held: number } | null>(null)
  const rows = plan.data?.items ?? null
  const byId = new Map(items.map((it) => [it.id, it]))
  const yes = rows?.filter((r) => r.decision === 'approve') ?? []
  const approve = () => {
    void act.run('approve', () => api.reviewAssistApprove(yes.map((r) => r.id))).then((r) => {
      if (r) { setResult({ approved: r.approved.length, held: r.held.length }); onDone() }
    })
  }
  return (
    <Card title="Assisted review"
      intro="Written rules looked at each chosen value: its checks, the year before and any second number in the same report. Read the suggestions, then approve the ones marked Approve in one step. The rest wait for you on their own card."
      actions={<Button size="sm" variant="ghost" onClick={onClose}>Close</Button>}>
      {plan.error ? <ErrorNote error={plan.error} onRetry={plan.reload} /> : result ? (
        <p className="calc-note" role="status">
          {fmtCount(result.approved, 'value')} approved as {reviewer}.{result.held ? ` ${fmtCount(result.held, 'value')} held back.` : ''}
        </p>
      ) : (
        <div className="stack">
          {rows && (
            <div className="cluster">
              <ConfirmButton label={`Approve the ${fmtCount(yes.length, 'suggested value')}`} yes="Approve" disabled={!reviewer || yes.length === 0} busy={act.busy === 'approve'}
                question={`Approve ${fmtCount(yes.length, 'value')} with the suggested scores and note, recorded as ${reviewer}?`} onYes={approve} />
              <span className="text-muted calc-note">
                {rows.length - yes.length > 0 ? `${fmtCount(rows.length - yes.length, 'value')} will stay in the queue. ` : ''}Scores are reliability · completeness · time · place · technology.
              </span>
            </div>
          )}
          <DataTable caption="Suggestions for the chosen values" plain loading={plan.loading} rows={rows} rowKey={(r) => r.id} columns={[
            { key: 'c', header: 'Company', rowHeader: true, render: (r) => String(byId.get(r.id) ? ex(byId.get(r.id)!).entity : r.id) },
            { key: 'q', header: 'Quantity', render: (r) => (byId.get(r.id) ? `${quantity(ex(byId.get(r.id)!).quantity)}, ${String(ex(byId.get(r.id)!).period)}` : MISSING) },
            { key: 'v', header: 'Value', numeric: true, render: (r) => (byId.get(r.id) ? shown(ex(byId.get(r.id)!).value) : MISSING) },
            { key: 's', header: 'Suggested', render: (r) => <Suggested decision={r.decision} /> },
            { key: 'p', header: 'Scores', nowrap: true, render: (r) => (r.pedigree ? PED.map((k) => r.pedigree![k]).join(' · ') : MISSING) },
            { key: 'w', header: 'Why', render: (r) => <span className="text-muted">{r.summary}</span> },
            { key: 'o', header: <span className="sr-only">Open</span>, render: (r) => {
              const it = byId.get(r.id)
              return it ? <Button size="sm" onClick={() => onOpen(it)} aria-label={`Open ${String(ex(it).entity)}, ${quantity(ex(it).quantity)}`}>Open</Button> : null
            } },
          ]} />
          <Msg bad={act.bad} />
          <RefLine>assumptions A-N3-11 to A-N3-13</RefLine>
        </div>
      )}
    </Card>
  )
}

function Runs() {
  const runs = useLoad('review-runs', (signal) => api.reviewRuns(signal))
  const act = useAction()
  const [log, setLog] = useState<{ id: string; lines: string[] } | null>(null)
  const replay = (id: string) => act.run(`replay:${id}`, () => api.reviewReplay(id)).then((x) => { if (x) setLog({ id, lines: x.log }) })
  return (
    <Card title="Recorded extraction runs"
      intro="Each run keeps the page text sent, every raw answer and every check. Replay runs the checks again on the recorded answers: no document, no key, no AI call.">
      {runs.error ? <ErrorNote error={runs.error} onRetry={runs.reload} /> : runs.data && runs.data.length === 0
        ? <EmptyNote title="No runs yet" hint="Runs appear here once the extraction has read a report. How to start one is in Docs, Adding data." />
        : (
          <Disclosure summary={`Show the runs${runs.data ? ` (${runs.data.length})` : ''}`}>
            <DataTable caption="Recorded extraction runs" plain loading={runs.loading} rows={runs.data} rowKey={(r) => r.run_id} columns={[
              { key: 'd', header: 'Report', rowHeader: true, render: (r) => `${r.entity}, FY ${r.fy}` },
              { key: 'e', header: 'Read by', render: (r) => `${r.extractor}${r.model_version ? ` (${r.model_version})` : ''}` },
              { key: 'u', header: 'Tables', numeric: true, render: (r) => fmtInt(r.summary.units) },
              { key: 'v', header: 'Values', numeric: true, render: (r) => fmtInt(r.summary.values) },
              { key: 'c', header: 'Clean', numeric: true, render: (r) => fmtInt(r.summary.clean) },
              { key: 'f', header: 'Flagged', numeric: true, render: (r) => fmtInt(r.summary.flagged) },
              { key: 'x', header: 'Failed', numeric: true, render: (r) => fmtInt(r.summary.hard_failed) },
              { key: 'a', header: 'Not answered', numeric: true, render: (r) => fmtInt(r.summary.abstained) },
              { key: 'go', header: <span className="sr-only">Replay</span>, render: (r) => (
                <Button size="sm" variant="ghost" busy={act.busy === `replay:${r.run_id}`} onClick={() => replay(r.run_id)}
                  aria-label={`Replay the run on ${r.entity}, FY ${r.fy}`}>Replay</Button>
              ) },
            ]} />
          </Disclosure>
        )}
      <Msg bad={act.bad} />
      {log && <pre className="calc-pre calc-log" aria-label="Replay log">{log.lines.join('\n')}</pre>}
    </Card>
  )
}

export default function Review() {
  const [status, setStatus] = useState<Status>('pending')
  const [open, setOpen] = useState<Item | null>(null)
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [plan, setPlan] = useState<number[] | null>(null)
  const reviewer = recordedAs(useAuth().user)
  const items = useLoad(`review:${status}`, (signal) => api.reviewQueue(status, signal))
  const ready = useLoad('review-ready', (signal) => api.reviewReady(signal))
  const send = useAction()
  // company-years sent from this screen, with their new submission, until the list is read again: the API names
  // the open submission of a year already sent (and refuses a second one), so the button gives way to its number
  const [sent, setSent] = useState<Record<string, number>>({})
  const done = () => { setOpen(null); items.reload(); ready.reload() }
  const waiting = (items.data ?? []).filter((it) => it.status === 'pending')
  const chosen = waiting.filter((it) => picked.has(it.id)).map((it) => it.id)
  const pick = (id: number, on: boolean) => setPicked((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n })
  const allPicked = waiting.length > 0 && chosen.length === waiting.length
  const pickAll = (on: boolean) => setPicked(on ? new Set(waiting.map((it) => it.id)) : new Set())
  // what the rules suggest for every waiting value, so the list can show it and the three buttons can count
  const hints = useLoad(status === 'pending' && waiting.length > 0 ? `review-hints:${waiting.map((it) => it.id).join(',')}` : null, (signal) => api.reviewAssist([], signal))
  const hint = new Map((hints.data?.items ?? []).map((a) => [a.id, a]))
  const count = (d: Assist['decision']) => chosen.filter((id) => hint.get(id)?.decision === d).length
  const bulk = useAction()
  // one decision for the selected values: the API applies it only where the rules suggest that same decision
  const DONE = { approve: 'approved', reject: 'rejected', re_extract: 'sent back for another look' } as const
  const decideAll = (decision: keyof typeof DONE) => {
    void bulk.run(decision, () => api.reviewAssistDecide(chosen, decision),
      (r) => `${fmtCount(r.decided.length, 'value')} ${DONE[decision]} as ${reviewer}.${r.held.length ? ` ${fmtCount(r.held.length, 'other selected value')} left in the queue.` : ''}`)
      .then((r) => { if (r) { setPicked(new Set()); setPlan(null); items.reload(); ready.reload() } })
  }
  const bulkButton = (decision: keyof typeof DONE, label: string, verb: string, danger?: boolean) => {
    const n = count(decision)
    return (
      <ConfirmButton size="sm" label={`${label}${chosen.length ? ` (${fmtInt(n)})` : ''}`} yes={verb} danger={danger} disabled={!reviewer || n === 0} busy={bulk.busy === decision}
        question={`${verb} the ${fmtCount(n, 'selected value')} for which the rules suggest it, recorded as ${reviewer}? The other selected values stay in the queue.`}
        onYes={() => decideAll(decision)} />
    )
  }
  const openOne = (it: Item) => { setOpen(it); window.scrollTo?.({ top: 0, behavior: 'smooth' }) }
  const words = SHOW.find((s) => s.value === status)?.label.toLowerCase()

  return (
    <PageShell title="Review queue"
      intro="Values read with AI from company sustainability reports. Each one has been checked automatically; nothing enters the database until a person approves it here and a second person approves it in Add data.">
      <div className="stack">
        <div className="cluster cluster--between">
          <Segmented label="Show" value={status} onChange={(s) => { setStatus(s); setOpen(null); setPlan(null); setPicked(new Set()) }} options={SHOW} />
          <span className="text-muted">Decisions are recorded as {reviewer}.</span>
        </div>
        {open && <Detail key={open.id} it={open} reviewer={reviewer} onDone={done} />}
        {plan && <Prepared ids={plan} items={items.data ?? []} reviewer={reviewer} onOpen={openOne} onClose={() => setPlan(null)}
          onDone={() => { setPicked(new Set()); items.reload(); ready.reload() }} />}
        <Card title="Values"
          intro={waiting.length > 0 ? 'The Suggested column shows what the rules propose for each value. Select values, then approve, send back or reject them in one step: each button acts only on the selected values with that same suggestion, and the number on it says how many. Prepare the review to read the reasons first.' : undefined}
          actions={waiting.length > 0 ? (
            <div className="cluster">
              <Button size="sm" variant="ghost" onClick={() => pickAll(!allPicked)}>
                {allPicked ? 'Select none' : `Select all ${fmtInt(waiting.length)}`}
              </Button>
              <Button size="sm" disabled={chosen.length === 0} onClick={() => { setPlan(chosen); setOpen(null) }}>
                Prepare review{chosen.length ? ` (${fmtInt(chosen.length)})` : ''}
              </Button>
              {bulkButton('approve', 'Approve selected', 'Approve')}
              {bulkButton('re_extract', 'Another look for selected', 'Send back')}
              {bulkButton('reject', 'Reject selected', 'Reject', true)}
            </div>
          ) : undefined}>
          {items.error ? <ErrorNote error={items.error} onRetry={items.reload} /> : (
            <DataTable caption="Values read from reports" plain loading={items.loading} rows={items.data} rowKey={(it) => it.id}
              empty={<EmptyNote title={status === 'all' ? 'Nothing in the queue' : `Nothing ${words === 'waiting' ? 'waiting for review' : `marked “${words}”`}`}
                hint={status === 'pending' ? 'New values appear here after the next extraction run.' : undefined} />}
              columns={[
                { key: 'x', header: waiting.length > 0
                  ? <Checkbox checked={allPicked} onChange={pickAll} label={<span className="sr-only">Select all waiting values</span>} />
                  : <span className="sr-only">Select</span>, render: (it) => (it.status === 'pending' ? (
                  <Checkbox checked={picked.has(it.id)} onChange={(on) => pick(it.id, on)}
                    label={<span className="sr-only">Select {String(ex(it).entity)}, {quantity(ex(it).quantity)}, {String(ex(it).period)}</span>} />
                ) : null) },
                { key: 'c', header: 'Company', rowHeader: true, render: (it) => String(ex(it).entity) },
                { key: 'q', header: 'Quantity', render: (it) => quantity(ex(it).quantity) },
                { key: 'fy', header: 'Year', nowrap: true, render: (it) => String(ex(it).period) },
                { key: 'v', header: 'Value', numeric: true, render: (it) => <>{shown(ex(it).value)}<br /><span className="text-muted">{String(ex(it).unit ?? '')}</span></> },
                { key: 'p', header: 'Page', numeric: true, render: (it) => it.page ?? MISSING },
                { key: 'k', header: 'Checks', render: (it) => <Tally checks={it.checks} /> },
                ...(status === 'pending' ? [{ key: 'g', header: 'Suggested', render: (it: Item) => (hint.get(it.id) ? <Suggested decision={hint.get(it.id)!.decision} /> : <span className="text-muted">{MISSING}</span>) }] : []),
                // every row of the Waiting view has the same status, so the column gives way to the suggestion
                ...(status === 'pending' ? [] : [{ key: 's', header: 'Status', render: (it: Item) => <StatusBadge status={it.status} /> }]),
                { key: 'o', header: <span className="sr-only">Open</span>, render: (it) => (
                  <Button size="sm" variant={open?.id === it.id ? 'primary' : undefined} onClick={() => openOne(it)}
                    aria-label={`Open ${String(ex(it).entity)}, ${quantity(ex(it).quantity)}`}>Open</Button>
                ) },
              ]} />
          )}
          <Msg ok={bulk.ok} bad={bulk.bad} />
        </Card>

        {ready.error ? <ErrorNote error={ready.error} onRetry={ready.reload} /> : ready.data && ready.data.length > 0 && (
          <Card title="Ready for a second review"
            intro="A vehicle maker or steel maker with approved direct emissions, electricity emissions and an intensity for a year becomes a process template. Sending it opens a submission in Add data, where a second admin approves it before release. When two documents of a company give different figures, each is listed and you send the one whose boundary you want.">
            <DataTable caption="Company years ready for a second review" plain rows={ready.data} rowKey={(r) => `${r.entity}|${r.period}|${r.source_id}`} columns={[
              { key: 'c', header: 'Company', rowHeader: true, render: (r) => (
                r.conflict ? <>{r.entity}<br /><span className="text-muted">from {r.source_id}</span></> : r.entity
              ) },
              { key: 'fy', header: 'Year', render: (r) => r.period },
              { key: 'q', header: 'Approved', render: (r) => r.quantities.map(quantity).join(', ') },
              { key: 'go', header: <span className="sr-only">Send</span>, render: (r) => {
                const k = `${r.entity}|${r.period}`
                if (!r.ready) return null
                const sid = r.submission ?? sent[k]
                if (sid) return <span className="text-muted">Sent as submission {sid}</span>
                return (
                  <Button size="sm" disabled={!reviewer || !!send.busy} busy={send.busy === `${k}|${r.source_id}`}
                    onClick={() => void send.run(`${k}|${r.source_id}`, () => api.reviewContribute(r.entity, r.period, r.conflict ? r.source_id : undefined),
                      (s) => `Submission ${s.id} created. Open Add data (templates) for the second review.`)
                      .then((s) => { if (s) setSent((m) => ({ ...m, [k]: s.id })) })}>Send for second review</Button>
                )
              } },
            ]} />
            <Msg ok={send.ok} bad={send.bad} />
            <RefLine>assumptions A-N3-08, A-N3-15, A-N3-16</RefLine>
          </Card>
        )}

        <Runs />
        <RefLine>brief Fig. 2, verified AI curation (N3)</RefLine>
      </div>
    </PageShell>
  )
}
