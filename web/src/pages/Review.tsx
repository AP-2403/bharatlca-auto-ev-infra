// Review queue (/tools/review, admins): values the AI-assisted extraction read from company sustainability reports.
// Each was checked automatically (unit, plausible range, the quoted text found word for word, the report's own
// totals, a second rule-based reading); nothing reaches the database until a person approves it here and a second
// person approves the resulting template in Add data. Decisions are recorded as the signed-in admin (A-C-03).
import { useState } from 'react'
import { api, type Schemas } from '../api/client'
import { useAuth } from '../auth/useAuth'
import { recordedAs } from '../auth/recordedAs'
import { Badge, Button, Card, DataTable, Disclosure, EmptyNote, ErrorNote, Field, Msg, PageShell, Segmented, Select, TextInput } from '../components'
import { useAction, useLoad } from '../hooks'
import { fmtCount, fmtInt, fmtSig, fmtWhen, MISSING } from '../lib/format'
import { RefLine } from '../tools/parts'
import { REVIEW_STATUS } from '../tools/words'

type Item = Schemas['ReviewItem']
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
const ex = (it: Item) => it.extracted as unknown as Extracted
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

function Decide({ it, reviewer, onDone }: { it: Item; reviewer: string; onDone: () => void }) {
  const [ped, setPed] = useState<Record<string, string>>({})
  const [note, setNote] = useState('')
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
      <p className="text-muted calc-note">Approving sets the data quality of the value: five scores, 1 best to 5 worst. A flag needs a note.</p>
      <div className="calc-grid calc-grid--tight">
        {PED.map((k) => (
          <Field key={k} label={PED_LABEL[k]}>
            <Select value={ped[k] ?? ''} onChange={(v) => setPed({ ...ped, [k]: v })}
              options={[{ value: '', label: 'Choose…' }, ...[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n) }))]} />
          </Field>
        ))}
        <Field label="Note" className="calc-wide"><TextInput value={note} onChange={setNote} /></Field>
      </div>
      <div className="cluster">
        <Button variant="primary" disabled={!!why} busy={act.busy === 'approve'} onClick={() => go('approve', 'Approved.')}>Approve</Button>
        <Button disabled={!reviewer} busy={act.busy === 're_extract'} onClick={() => go('re_extract', 'Sent back for another look.')}>Needs another look</Button>
        <Button variant="danger" disabled={!reviewer} busy={act.busy === 'reject'} onClick={() => go('reject', 'Rejected.')}>Reject</Button>
      </div>
      {why && <p className="text-muted calc-note">{why}</p>}
      <p className="text-muted calc-note">Recorded as {reviewer}.</p>
      <Msg ok={act.ok} bad={act.bad} />
    </div>
  )
}

function Detail({ it, reviewer, onDone }: { it: Item; reviewer: string; onDone: () => void }) {
  const e = ex(it)
  return (
    <Card title={`${String(e.entity)}: ${quantity(e.quantity)}, FY ${String(e.period)}`}
      intro={`${typeof e.value === 'number' ? fmtSig(e.value, 6) : String(e.value)} ${String(e.unit ?? '')} · page ${it.page ?? MISSING}${it.table_ref ? `, ${it.table_ref}` : ''} · read by ${String(e.extractor ?? '')}${it.model_version && it.model_version !== e.extractor ? ` (${it.model_version})` : ''}`}>
      <blockquote className="calc-quote">“{String(e.quoted_span)}”</blockquote>
      <DataTable caption="Automatic checks on this value" plain rows={it.checks} rowKey={(c, i) => `${c.check}-${i}`} columns={[
        { key: 'c', header: 'Check', rowHeader: true, render: (c) => c.check },
        { key: 'r', header: 'Result', render: (c) => (c.passed ? <Badge tone="success">Passed</Badge> : c.severity === 'flag' ? <Badge tone="warning">Flagged</Badge> : <Badge tone="danger">Failed</Badge>) },
        { key: 'd', header: 'Detail', render: (c) => <span className="text-muted">{c.message}</span> },
      ]} />
      <Decide key={it.id} it={it} reviewer={reviewer} onDone={onDone} />
      <p className="text-muted calc-note">Document fingerprint {it.doc_sha256?.slice(0, 12) ?? MISSING}…</p>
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
  const reviewer = recordedAs(useAuth().user)
  const items = useLoad(`review:${status}`, (signal) => api.reviewQueue(status, signal))
  const ready = useLoad('review-ready', (signal) => api.reviewReady(signal))
  const send = useAction()
  // company-years sent from this screen, with their new submission, until the list is read again: the API names
  // the open submission of a year already sent (and refuses a second one), so the button gives way to its number
  const [sent, setSent] = useState<Record<string, number>>({})
  const done = () => { setOpen(null); items.reload(); ready.reload() }
  const words = SHOW.find((s) => s.value === status)?.label.toLowerCase()

  return (
    <PageShell title="Review queue"
      intro="Values read with AI from company sustainability reports. Each one has been checked automatically; nothing enters the database until a person approves it here and a second person approves it in Add data.">
      <div className="stack">
        <div className="cluster cluster--between">
          <Segmented label="Show" value={status} onChange={(s) => { setStatus(s); setOpen(null) }} options={SHOW} />
          <span className="text-muted">Decisions are recorded as {reviewer}.</span>
        </div>
        {open && <Detail it={open} reviewer={reviewer} onDone={done} />}
        <Card title="Values">
          {items.error ? <ErrorNote error={items.error} onRetry={items.reload} /> : (
            <DataTable caption="Values read from reports" plain loading={items.loading} rows={items.data} rowKey={(it) => it.id}
              empty={<EmptyNote title={status === 'all' ? 'Nothing in the queue' : `Nothing ${words === 'waiting' ? 'waiting for review' : `marked “${words}”`}`}
                hint={status === 'pending' ? 'New values appear here after the next extraction run.' : undefined} />}
              columns={[
                { key: 'c', header: 'Company', rowHeader: true, render: (it) => String(ex(it).entity) },
                { key: 'q', header: 'Quantity', render: (it) => quantity(ex(it).quantity) },
                { key: 'fy', header: 'Year', nowrap: true, render: (it) => String(ex(it).period) },
                { key: 'v', header: 'Value', numeric: true, render: (it) => { const v = ex(it).value; return typeof v === 'number' ? fmtSig(v, 6) : String(v) } },
                { key: 'u', header: 'Unit', render: (it) => String(ex(it).unit ?? '') },
                { key: 'p', header: 'Page', numeric: true, render: (it) => it.page ?? MISSING },
                { key: 'k', header: 'Checks', render: (it) => <Tally checks={it.checks} /> },
                { key: 's', header: 'Status', render: (it) => <StatusBadge status={it.status} /> },
                { key: 'o', header: <span className="sr-only">Open</span>, render: (it) => (
                  <Button size="sm" variant={open?.id === it.id ? 'primary' : 'ghost'} onClick={() => setOpen(it)}
                    aria-label={`Open ${String(ex(it).entity)}, ${quantity(ex(it).quantity)}`}>Open</Button>
                ) },
              ]} />
          )}
        </Card>

        {ready.error ? <ErrorNote error={ready.error} onRetry={ready.reload} /> : ready.data && ready.data.length > 0 && (
          <Card title="Ready for a second review"
            intro="A company and year with approved direct emissions, electricity emissions and an intensity becomes a plant-gate process template. Sending it opens a submission in Add data, where a second admin approves it before release.">
            <DataTable caption="Company years ready for a second review" plain rows={ready.data} rowKey={(r) => `${r.entity}|${r.period}`} columns={[
              { key: 'c', header: 'Company', rowHeader: true, render: (r) => r.entity },
              { key: 'fy', header: 'Year', render: (r) => r.period },
              { key: 'q', header: 'Approved', render: (r) => r.quantities.map(quantity).join(', ') },
              { key: 'go', header: <span className="sr-only">Send</span>, render: (r) => {
                const k = `${r.entity}|${r.period}`
                if (!r.ready) return null
                const sid = r.submission ?? sent[k]
                if (sid) return <span className="text-muted">Sent as submission {sid}</span>
                return (
                  <Button size="sm" disabled={!reviewer || !!send.busy} busy={send.busy === k}
                    onClick={() => void send.run(k, () => api.reviewContribute(r.entity, r.period),
                      (s) => `Submission ${s.id} created. Open Add data (templates) for the second review.`)
                      .then((s) => { if (s) setSent((m) => ({ ...m, [k]: s.id })) })}>Send for second review</Button>
                )
              } },
            ]} />
            <Msg ok={send.ok} bad={send.bad} />
            <RefLine>assumption A-N3-08</RefLine>
          </Card>
        )}

        <Runs />
        <RefLine>brief Fig. 2, verified AI curation (N3)</RefLine>
      </div>
    </PageShell>
  )
}
