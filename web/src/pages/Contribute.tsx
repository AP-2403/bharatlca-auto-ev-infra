// Add data (templates) (/tools/contribute): read & write access or more (A-AUTH-08). An editor uploads filled
// templates and stores supplier-vault values, and follows their own submissions; approving, sending a vault average
// to the checks and publishing a release stay with admins (the API refuses those to editors anyway). The database's
// Add data page is the guided form for the same templates; this page is for whole template files.
// The open submission is in the address (?open=12), so a link from the Review queue lands on it.
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type Schemas, type TemplateKind } from '../api/client'
import { useAuth, useWriteBlock } from '../auth/useAuth'
import { isMine, recordedAs } from '../auth/recordedAs'
import { Badge, Button, Card, ConfirmButton, DataTable, EmptyNote, ErrorNote, Field, Msg, PageShell, Select, TextInput } from '../components'
import { useAction, useLoad } from '../hooks'
import { fmtDate, fmtInt, fmtNum, fmtPct, fmtSig, fmtWhen, MISSING } from '../lib/format'
import { flagCount, isFlag } from '../db/add/labels'
import { RefLine } from '../tools/parts'
import { SUBMISSION_STATUS } from '../tools/words'

type Sub = Schemas['Submission']

// The brief's five steps for adding a dataset; every step is logged.
const STEPS: { action: string; label: string }[] = [
  { action: '1_template_submitted', label: 'Upload' },
  { action: '2_checks_run', label: 'Automatic checks' },
  { action: '3_dq_scored', label: 'Data quality score' },
  { action: '4_approved', label: 'Approval' },
  { action: '5_released', label: 'Release' },
]
const KIND_LABEL: Record<TemplateKind, string> = { process: 'Process data', bom: 'Vehicle and bill of materials', grid: 'Grid layer' }
const kindLabel = (k: string) => KIND_LABEL[k as TemplateKind] ?? k
const METRIC_LABEL: Record<string, string> = { gwp100_kg_co2e: 'kg CO₂e', electricity_kwh: 'kWh of electricity' }

function StatusBadge({ status }: { status: string }) {
  const s = SUBMISSION_STATUS[status] ?? { label: status, tone: 'neutral' as const }
  return <Badge tone={s.tone}>{s.label}</Badge>
}

/** The step a submission is at: the first one not done yet (all done: the release). */
function currentStep(s: Sub | null): number {
  if (!s) return 0
  const done = new Set((s.steps ?? []).map((x) => x.action))
  const i = STEPS.findIndex((st) => !done.has(st.action))
  return i === -1 ? STEPS.length - 1 : i
}

function Timeline({ s }: { s: Sub }) {
  const done = new Map((s.steps ?? []).map((x) => [x.action, x]))
  const rejected = done.get('4_rejected')
  return (
    <ol className="calc-timeline">
      {STEPS.map((st, i) => {
        const d = done.get(st.action) ?? (st.action === '4_approved' ? rejected : undefined)
        const failed = (st.action === '2_checks_run' && s.status === 'checks_failed') || (st.action === '4_approved' && !!rejected)
        return (
          <li key={st.action} className={d ? (failed ? 'is-failed' : 'is-done') : undefined}>
            <span className="calc-timeline__step">Step {i + 1}. {st.label}</span>
            {d ? <Badge tone={failed ? 'danger' : 'success'}>{failed ? (st.action === '4_approved' ? 'Rejected' : 'Failed') : 'Done'}</Badge> : <Badge>Not yet</Badge>}
            {d && <span className="text-muted"> {d.actor} · {fmtWhen(d.at)}</span>}
          </li>
        )
      })}
    </ol>
  )
}

function Checks({ s }: { s: Sub }) {
  const checks = s.checks ?? []
  const failed = checks.filter((c) => !c.passed && !isFlag(c))
  return (
    <DataTable caption={failed.length ? 'Checks that failed' : 'Automatic checks'} plain rows={failed.length ? failed : checks} rowKey={(c, i) => `${c.check}-${i}`}
      empty="No checks have run yet." columns={[
        { key: 'c', header: 'Check', rowHeader: true, render: (c) => c.check },
        { key: 'r', header: 'Result', render: (c) => (c.passed ? <Badge tone="success">Passed</Badge> : isFlag(c) ? <Badge tone="warning">For the reviewer</Badge> : <Badge tone="danger">Failed</Badge>) },
        { key: 'd', header: 'Detail', render: (c) => <span className="text-muted">{c.message}</span> },
      ]} />
  )
}

function Decide({ s, onDone }: { s: Sub; onDone: () => void }) {
  const { user } = useAuth()
  const me = recordedAs(user)
  const own = isMine(user, s.submitter)
  const [dq, setDq] = useState(s.dq_proposed != null ? String(s.dq_proposed) : '')
  const [note, setNote] = useState('')
  const flagged = flagCount(s.checks)                          // these need a written note to approve (A-C-10)
  const act = useAction()
  const go = (decision: 'approve' | 'reject', done: string) =>
    act.run(decision, () => api.decide(s.id, { decision, dq_score: dq ? Number(dq) : null, note: note || null }), done).then((r) => { if (r) onDone() })
  return (
    <div className="stack">
      <div className="calc-grid calc-grid--tight">
        <Field label="Data quality score" help={`1 best, 5 worst. ${s.dq_proposed != null ? `Proposed: ${fmtNum(s.dq_proposed, 1)}.` : 'None proposed: give one.'}`}>
          <TextInput type="number" min={1} max={5} step={0.1} value={dq} onChange={setDq} width="xs" />
        </Field>
        <Field label={flagged ? 'Note (needed)' : 'Note'} className="calc-wide"
          help={flagged ? `${flagged === 1 ? '1 check' : `${flagged} checks`} flagged this for you. Say why it is accepted.` : undefined}>
          <TextInput value={note} onChange={setNote} />
        </Field>
      </div>
      <div className="cluster">
        <Button variant="primary" disabled={own || (flagged > 0 && !note.trim())} busy={act.busy === 'approve'} onClick={() => go('approve', 'Approved.')}>Approve</Button>
        <ConfirmButton label="Reject" danger disabled={own} busy={act.busy === 'reject'} question={`Reject submission ${s.id}?`} yes="Reject"
          onYes={() => go('reject', 'Rejected.')} />
      </div>
      <p className="text-muted calc-note">{own ? 'You sent this, so another admin must review it (two people for every change).' : `Recorded as ${me}.`}</p>
      <Msg ok={act.ok} bad={act.bad} />
    </div>
  )
}

function Vault({ approver, onSent }: { approver: boolean; onSent: (id: number) => void }) {
  const aggs = useLoad('vault', (signal) => api.vaultAggregates(signal))
  const [f, setF] = useState({ contributor: '', product: 'steel', product_unit: 'kg', metric: 'gwp100_kg_co2e', value: '', year: '2025' })
  const me = recordedAs(useAuth().user)
  const blocked = useWriteBlock()
  const act = useAction()
  const set = (k: keyof typeof f) => (v: string) => setF((x) => ({ ...x, [k]: v }))
  const submit = () => act.run('store', () => api.vaultSubmit({ ...f, value: Number(f.value), year: Number(f.year) }),
    (r) => `Stored (receipt ${r.receipt}). Your value is not shown anywhere.`)
    .then((r) => { if (r) { setF((x) => ({ ...x, value: '' })); aggs.reload() } })
  const send = (key: string) => act.run(`send:${key}`, () => api.vaultContribute(key), (s) => `Sent to the checks as submission ${s.id}.`)
    .then((s) => { if (s) onSent(s.id) })
  const why = blocked ?? (!f.contributor ? 'Enter the company.' : !(Number(f.value) > 0) ? 'Enter a value above zero.' : null)
  return (
    <Card title="Confidential supplier vault"
      intro="A supplier enters one number per product. Company names are kept only as a salted hash and no single value is ever shown. An average is published only when at least five companies reported and none makes up more than 60% of the total. A published average can then go to the checks like any template.">
      <div className="calc-grid">
        <Field label="Company"><TextInput value={f.contributor} onChange={set('contributor')} autoComplete="organization" /></Field>
        <Field label="Product" help="The flow id, such as steel."><TextInput value={f.product} onChange={set('product')} mono /></Field>
        <Field label="Per"><Select value={f.product_unit} onChange={set('product_unit')} options={['kg', 't', 'item', 'kWh'].map((u) => ({ value: u, label: u }))} /></Field>
        <Field label="Metric"><Select value={f.metric} onChange={set('metric')} options={Object.entries(METRIC_LABEL).map(([value, label]) => ({ value, label }))} /></Field>
        <Field label="Value"><TextInput type="number" min="0" step="any" value={f.value} onChange={set('value')} /></Field>
        <Field label="Year"><TextInput type="number" value={f.year} onChange={set('year')} /></Field>
      </div>
      <div className="cluster calc-actions">
        <Button variant="primary" disabled={!!why} busy={act.busy === 'store'} onClick={submit}>Store in vault</Button>
        {why && <span className="text-muted">{why}</span>}
      </div>
      <Msg ok={act.ok} bad={act.bad} />
      {aggs.error ? <ErrorNote error={aggs.error} onRetry={aggs.reload} /> : aggs.data && aggs.data.length > 0 && (
        <>
          {approver && <p className="text-muted calc-note">Sending an average to the checks is recorded as {me}.</p>}
          <DataTable caption="Averages in the vault" plain rows={aggs.data} rowKey={(a) => a.key} columns={[
            { key: 'p', header: 'Product', rowHeader: true, render: (a) => `${a.product} (per ${a.product_unit})` },
            { key: 'm', header: 'Metric', render: (a) => METRIC_LABEL[a.metric] ?? a.metric },
            { key: 'y', header: 'Year', numeric: true, render: (a) => String(a.year) },
            { key: 'n', header: 'Companies', numeric: true, render: (a) => fmtInt(a.n_contributors) },
            { key: 'mean', header: 'Average', numeric: true, render: (a) => fmtSig(a.mean, 3) },
            { key: 'cv', header: 'Spread', numeric: true, render: (a) => (a.cv != null ? fmtPct(a.cv) : MISSING) },
            { key: 's', header: 'Status', render: (a) => (a.publishable ? <Badge tone="success">Publishable</Badge> : <span className="text-muted">Held back: {a.withheld}</span>) },
            { key: 'go', header: <span className="sr-only">Send</span>, render: (a) => (approver && a.publishable ? (
              <Button size="sm" busy={act.busy === `send:${a.key}`} onClick={() => send(a.key)}>Send to checks</Button>
            ) : null) },
          ]} />
        </>
      )}
      <RefLine>supplier vault (N8) · assumptions A-N8-01 to 04</RefLine>
    </Card>
  )
}

export default function Contribute() {
  const [params, setParams] = useSearchParams()
  const openId = Number(params.get('open')) || null
  const show = (id: number | null) => setParams(id ? { open: String(id) } : {}, { replace: false })
  const [kind, setKind] = useState<TemplateKind>('process')
  const [file, setFile] = useState<File | null>(null)
  const [version, setVersion] = useState('')
  const [notes, setNotes] = useState('')
  const { user } = useAuth()
  const me = recordedAs(user)
  const blocked = useWriteBlock()
  const approver = user?.role === 'admin'
  const subs = useLoad('submissions', (signal) => api.submissions(undefined, signal))
  const rels = useLoad(approver ? 'releases' : null, (signal) => api.releases(signal))
  const open = useLoad(openId ? `submission:${openId}` : null, (signal) => api.submission(openId!, signal))
  const up = useAction()
  const pub = useAction()

  const refresh = () => { subs.reload(); open.reload(); rels.reload() }
  const upload = () => {
    if (!file) return
    up.run('upload', () => api.contribute(kind, file), (s) => `Uploaded as submission ${s.id}: ${SUBMISSION_STATUS[s.status]?.label.toLowerCase() ?? s.status}.`)
      .then((s) => { if (s) { subs.reload(); show(s.id) } })
  }
  const publish = () => pub.run('publish', () => api.release({ version: version || null, notes: notes || null }), (r) => `Release ${r.version} published.`)
    .then((r) => { if (r) { setVersion(''); setNotes(''); refresh() } })
  const all = subs.data ?? []
  const approved = all.filter((s) => s.status === 'approved').length
  // the API also lists everyone's approved and published submissions; an editor's list is their own
  const listed = subs.data ? (approver ? all : all.filter((s) => isMine(user, s.submitter))) : null
  const s = open.data
  const step = currentStep(s)
  const why = blocked ?? (!file ? 'Choose a filled template first.' : null)

  return (
    <PageShell title="Add data (templates)"
      intro="Upload a filled template and follow it through five steps. Every step is logged, and released data is used by the calculator without a change to the code."
      actions={<Button to="/db/add">Open the guided form</Button>}>
      <div className="stack">
        <ol className="steps" aria-label="The five steps">
          {STEPS.map((st, i) => (
            <li key={st.action} aria-current={i === step ? 'step' : undefined} className={s && i < step ? 'is-done' : undefined}>{st.label}</li>
          ))}
        </ol>
        <p className="text-muted calc-note">For one or two records, the guided form in the database’s Add data page is easier. Use a template file for many rows at once.</p>

        <Card title="Step 1. Fill in a template and upload it" intro="Columns marked * are required, and every value needs a registered source.">
          <div className="cluster">
            {(Object.keys(KIND_LABEL) as TemplateKind[]).map((k) => (
              <Button key={k} size="sm" variant="ghost" href={api.templateUrl(k)} download>Blank template: {KIND_LABEL[k].toLowerCase()}</Button>
            ))}
          </div>
          <div className="calc-grid">
            <Field label="Template">
              <Select value={kind} onChange={setKind} options={(Object.keys(KIND_LABEL) as TemplateKind[]).map((k) => ({ value: k, label: KIND_LABEL[k] }))} />
            </Field>
            <Field label="Filled template" help={file ? file.name : '.xlsx or .json'} htmlFor="contribute-file" className="calc-wide">
              <input id="contribute-file" type="file" accept=".xlsx,.json" className="calc-file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </Field>
          </div>
          <div className="cluster calc-actions">
            <Button variant="primary" disabled={!!why} busy={up.busy === 'upload'} onClick={upload}>Upload and check</Button>
            {why && <span className="text-muted">{why}</span>}
          </div>
          <Msg ok={up.ok} bad={up.bad} />
          <p className="text-muted calc-note">Sent as {me}.</p>
          <RefLine to="/docs/data-collection-framework" label="Adding data">brief §5, five steps</RefLine>
        </Card>

        {openId && (
          open.error ? <ErrorNote error={open.error} onRetry={open.reload} /> : s && (
            <Card title={`Submission ${s.id}: ${kindLabel(s.kind)}`}
              intro={<>{<StatusBadge status={s.status} />} Sent by {s.submitter ?? MISSING}
                {s.dq_score != null && <> · data quality {fmtNum(s.dq_score, 1)} (1 best, 5 worst)</>}
                {s.release_version && <> · in release {s.release_version}</>}</>}
              actions={<Button size="sm" variant="ghost" onClick={() => show(null)}>Close</Button>}>
              <Timeline s={s} />
              <Checks s={s} />
              {approver && s.status === 'checks_passed' && <Decide key={s.id} s={s} onDone={refresh} />}
              {!approver && s.status === 'checks_passed' && <p className="text-muted calc-note">An admin reviews this next. You will see the decision here.</p>}
            </Card>
          )
        )}

        <Vault approver={approver} onSent={(id) => { subs.reload(); show(id) }} />

        <Card title={approver ? 'Submissions' : 'Your submissions'}>
          {subs.error ? <ErrorNote error={subs.error} onRetry={subs.reload} /> : (
            <DataTable caption={approver ? 'All submissions' : 'Your submissions'} plain loading={subs.loading} rows={listed} rowKey={(x) => x.id}
              empty={<EmptyNote title={approver ? 'No submissions yet' : 'You have not sent anything yet'} hint="Upload a filled template above to send the first one." />}
              columns={[
                { key: 'id', header: 'Number', numeric: true, render: (x) => String(x.id) },
                { key: 'k', header: 'Template', rowHeader: true, render: (x) => kindLabel(x.kind) },
                { key: 'by', header: 'Sent by', render: (x) => x.submitter ?? MISSING },
                { key: 'st', header: 'Status', render: (x) => <StatusBadge status={x.status} /> },
                { key: 'dq', header: 'Data quality', numeric: true, render: (x) => fmtNum(x.dq_score, 1) },
                { key: 'rv', header: 'Reviewer', render: (x) => x.reviewer ?? MISSING },
                { key: 'rel', header: 'Release', render: (x) => x.release_version ?? MISSING },
                { key: 'o', header: <span className="sr-only">Open</span>, render: (x) => (
                  <Button size="sm" variant={x.id === openId ? 'primary' : 'ghost'} onClick={() => show(x.id)} aria-label={`Open submission ${x.id}`}>Open</Button>
                ) },
              ]} />
          )}
        </Card>

        {approver && (
          <Card title="Step 5. Publish a release"
            intro={`${fmtInt(approved)} approved submission${approved === 1 ? '' : 's'} waiting. A release writes them to the catalogue the calculator reads and records a data fingerprint.`}>
            <div className="calc-grid">
              <Field label="Version" help="Leave empty for the next number."><TextInput value={version} placeholder="v1.0.0" onChange={setVersion} width="sm" /></Field>
              <Field label="Notes" className="calc-wide"><TextInput value={notes} onChange={setNotes} /></Field>
            </div>
            <div className="cluster calc-actions">
              <ConfirmButton label="Publish release" disabled={approved === 0} busy={pub.busy === 'publish'}
                question={`Publish ${fmtInt(approved)} approved submission${approved === 1 ? '' : 's'} as a new release?`} yes="Publish" onYes={publish} />
              {approved === 0 && <span className="text-muted">Nothing approved is waiting.</span>}
            </div>
            <Msg ok={pub.ok} bad={pub.bad} />
            <p className="text-muted calc-note">Published as {me}.</p>
            {rels.error ? <ErrorNote error={rels.error} onRetry={rels.reload} /> : rels.data && rels.data.length > 0 && (
              <DataTable caption="Releases" plain rows={rels.data} rowKey={(r) => r.version} columns={[
                { key: 'v', header: 'Version', rowHeader: true, render: (r) => r.version },
                { key: 'd', header: 'Date', render: (r) => fmtDate(r.created_at) },
                { key: 's', header: 'Submissions', render: (r) => (r.submissions ?? []).join(', ') || MISSING },
                { key: 'h', header: 'Data fingerprint', render: (r) => <span className="calc-hash">{r.data_hash.slice(0, 12)}…</span> },
                { key: 'n', header: 'Notes', render: (r) => r.notes ?? '' },
              ]} />
            )}
          </Card>
        )}
      </div>
    </PageShell>
  )
}

