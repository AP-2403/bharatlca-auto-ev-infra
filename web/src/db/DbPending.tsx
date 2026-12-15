// Submissions (/db/pending). Admins: every submitted dataset with its checks and steps; approve or reject one (another
// admin than the one who sent it: four-eyes, A-C-02), and publish the approved ones in a release (PDF §5 step 5).
// Editors (read & write access, A-AUTH-08): only their own submissions and where each one is; no decisions.
import { useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type Schemas, type TemplateKind } from '../api/client'
import { useAuth } from '../auth/useAuth'
import { isMine, recordedAs } from '../auth/recordedAs'
import { Button, Card, ConfirmButton, EmptyNote, ErrorNote, Field, Loading, PageShell, Select, TextArea, TextInput } from '../components'
import { MAIN_ID, useAction, useLoad } from '../hooks'
import { fmtCount, fmtInt, fmtNum, fmtWhen, MISSING } from '../lib/format'
import { flagCount, KIND, kindLabel } from './add/labels'
import { CheckList, StatusChip, Timeline, type Submission } from './add/ui'
import { Json } from './shared'
import './work.css'

type Obj = Record<string, unknown>
const FILTERS: { value: string; label: string }[] = [
  { value: '', label: 'All' },
  { value: 'checks_passed', label: 'Waiting for review' },
  { value: 'approved', label: 'Approved' },
  { value: 'checks_failed', label: 'Checks failed' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'released', label: 'Published' },
]

export default function DbPending() {
  const [params, setParams] = useSearchParams()
  const status = params.get('status') ?? ''
  const kind = params.get('kind') ?? ''
  const open = Number(params.get('open')) || null
  const [n, setN] = useState(0)
  const reload = () => setN((x) => x + 1)
  // the last release published from here: kept on this screen, so its confirmation outlives the reload that empties
  // the approved list (and with it the Publish panel)
  const [published, setPublished] = useState<Schemas['Release'] | null>(null)
  const publishedNote = useRef<HTMLDivElement>(null)
  // the open card reloads after a release too: it then leaves the focus on the confirmation
  const keepFocus = useRef(false)
  useEffect(() => { if (published) publishedNote.current?.focus() }, [published])
  const { user } = useAuth()
  const approver = user?.role === 'admin'
  const list = useLoad(`subs-${n}`, (signal) => api.submissions(undefined, signal))
  const releases = useLoad(`releases-${n}`, (signal) => api.releases(signal))
  const setParam = (k: string, v: string | null) => {
    if (k === 'open') keepFocus.current = false
    const p = new URLSearchParams(params)
    if (v) p.set(k, v)
    else p.delete(k)
    setParams(p, { replace: k !== 'open' })
  }

  // the API also lists everyone's approved and published submissions (they are public); an editor's screen is about
  // their own, so the list, the counts and the empty text keep only those
  const all = (list.data ?? []).filter((s) => approver || isMine(user, s.submitter))
  const shown = all.filter((s) => (!status || s.status === status) && (!kind || s.kind === kind))
  const count = (st: string) => all.filter((s) => (!st || s.status === st) && (!kind || s.kind === kind)).length
  const approved = all.filter((s) => s.status === 'approved')
  // nothing sent at all: one calm note instead of empty filters, an empty list and an empty detail
  const none = !!list.data && all.length === 0 && !open
  const nothingSent = (
    <EmptyNote boxed title={approver ? 'Nothing has been sent yet.' : 'You have not sent anything yet.'}
      hint={approver ? 'Use Add data to send the first dataset.' : 'Use Add data to send your first dataset.'}
      action={<Button to="/db/add">Add data</Button>} />
  )

  return (
    <PageShell title="Submissions" align="start" className="dbw dbw-subs"
      intro={approver
        ? 'Datasets sent through Add data. Another admin reviews each one; approved ones are published together in the next release.'
        : 'The datasets you sent through Add data, and where each one is. An admin reviews each one; approved ones are published together in the next release.'}>

      {/* Dismiss takes the note and its button away: the focus goes to the page's content, not the top of the document */}
      {published && (
        <div className="msg msg--success dbw-published" role="status" ref={publishedNote} tabIndex={-1}>
          <strong>Published {published.version}.</strong>
          <span>{fmtCount((published.submissions ?? []).length, 'change')} {(published.submissions ?? []).length === 1 ? 'is' : 'are'} now in the data the calculator uses.</span>
          <div className="msg__actions"><Button size="sm" variant="ghost" onClick={() => { setPublished(null); document.getElementById(MAIN_ID)?.focus() }}>Dismiss</Button></div>
        </div>
      )}
      {approver && approved.length > 0 && <Publish approved={approved} onStart={() => setPublished(null)} onDone={(r) => { keepFocus.current = !!open; setPublished(r); reload() }} />}

      {list.error && <ErrorNote error={list.error} onRetry={list.reload} />}
      {none ? nothingSent : (<>
      <div className="dbw-subs__tools">
        <div className="dbw-subs__filters" role="radiogroup" aria-label="Show">
          {FILTERS.map((f) => (
            <button key={f.value} type="button" role="radio" aria-checked={status === f.value} className={`chip${status === f.value ? ' chip--on' : ''}`}
              onClick={() => setParam('status', f.value || null)}>
              {f.label} <span className="dbw-count">{fmtInt(count(f.value))}</span>
            </button>
          ))}
        </div>
        <label className="dbw-inline">
          <span>Kind</span>
          <Select width="auto" value={kind} onChange={(v) => setParam('kind', v || null)}
            options={[{ value: '', label: 'All kinds' }, ...(Object.keys(KIND) as TemplateKind[]).map((k) => ({ value: k, label: KIND[k].short }))]} />
        </label>
      </div>

      <div className="dbw-subs__body">
        <div className="dbw-subs__list">
          {list.error ? null : !list.data ? <Loading label="Loading the submissions" /> : shown.length === 0 ? (
            all.length ? <EmptyNote boxed title="Nothing here with these filters." hint="Choose All to see every submission." /> : nothingSent
          ) : (
            <ul>
              {shown.map((s) => (
                <li key={s.id}>
                  <button type="button" className={`dbw-sub${open === s.id ? ' is-on' : ''}`} aria-current={open === s.id ? 'true' : undefined} onClick={() => setParam('open', String(s.id))}>
                    <strong className="dbw-sub__title">#{s.id} {kindLabel(s.kind)}</strong>
                    <span className="dbw-sub__meta"><StatusChip status={s.status} version={s.release_version} />{s.created_at && <time dateTime={s.created_at}>{fmtWhen(s.created_at)}</time>}</span>
                    <span className="text-muted dbw-sub__who">by {s.submitter ?? 'someone unknown'}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="dbw-subs__detail">
          {open ? <Detail key={`${open}-${n}`} id={open} onChange={reload} keepFocusRef={keepFocus} approver={approver} /> : (
            <EmptyNote boxed title="Pick a submission" hint="See what is in it, its checks and its steps." />
          )}
        </div>
      </div>
      </>)}

      {releases.data && releases.data.length > 0 && (
        <Card title="Releases" intro="Each release publishes the approved submissions into the data the calculator uses." className="dbw-releases">
          <div className="table-wrap table-wrap--plain">
            <table className="table">
              <caption className="sr-only">Releases, newest first</caption>
              <thead><tr><th scope="col">Version</th><th scope="col">Published</th><th scope="col">What is in it</th><th scope="col">Notes</th></tr></thead>
              <tbody>
                {releases.data.slice(0, 6).map((r) => (
                  <tr key={r.version}>
                    <th scope="row" className="nw">{r.version}</th>
                    <td className="nw">{r.created_at ? fmtWhen(r.created_at) : MISSING}</td>
                    <td>{(r.submissions ?? []).length ? `Submissions ${(r.submissions ?? []).map((x) => `#${x}`).join(', ')}` : 'Built-in data'}</td>
                    <td>{r.notes || MISSING}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </PageShell>
  )
}

// ---------------------------------------------------------------- one submission
function Detail({ id, onChange, keepFocusRef, approver }: { id: number; onChange: () => void; keepFocusRef: RefObject<boolean>; approver: boolean }) {
  // the template itself stays with admins until it is published (A-DB-02); an editor sees the steps and checks
  const s = useLoad(`sub-${id}-${approver}`, (signal) => (approver ? api.submissionPayload(id, signal) : api.submission(id, signal)))
  const heading = useRef<HTMLHeadingElement>(null)
  // the new card takes the focus. Side by side with the list it is already in view, so the page stays put; on a
  // narrow screen it sits under the list, so it is scrolled into view
  const loadedId = s.data?.id
  useEffect(() => {
    if (loadedId == null) return
    if (keepFocusRef.current) { keepFocusRef.current = false; return }
    const narrow = window.matchMedia?.('(max-width: 860px)').matches ?? false
    heading.current?.focus({ preventScroll: true })
    if (narrow) heading.current?.scrollIntoView?.({ block: 'start', behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  }, [loadedId, keepFocusRef])
  if (s.error) return <ErrorNote error={s.error} onRetry={s.reload} />
  if (!s.data) return <Loading label="Opening the submission" />
  const sub = s.data
  return (
    <article className="card dbw-sub-card" aria-labelledby="pend-h">
      <header className="dbw-sub-card__head">
        <h2 className="dbw-sub-card__title" id="pend-h" ref={heading} tabIndex={-1}>#{sub.id} {KIND[sub.kind as TemplateKind]?.title ?? sub.kind}</h2>
        <StatusChip status={sub.status} version={sub.release_version} />
      </header>
      <p className="text-muted">Sent by {sub.submitter}{sub.created_at ? ` on ${fmtWhen(sub.created_at)}` : ''}
        {sub.reviewer ? ` · ${sub.status === 'rejected' ? 'rejected' : 'approved'} by ${sub.reviewer}` : ''}
        {sub.dq_score != null && sub.status !== 'checks_passed' ? ` · data quality ${fmtNum(sub.dq_score, 1)} (1 best, 5 worst)` : ''}</p>
      {sub.note && <blockquote className="dbw-sub-card__note">{sub.note}</blockquote>}

      {sub.status === 'checks_passed' && (approver ? <Decide sub={sub} onDone={onChange} />
        : <p className="msg msg--warning dbw-own" role="note">An admin reviews this next. You will see the decision here.</p>)}

      <h3 className="dbw-h3">Steps</h3>
      <Timeline s={sub} />
      <h3 className="dbw-h3">Automatic checks</h3>
      {(sub.checks ?? []).length ? <CheckList checks={sub.checks ?? []} /> : <p className="text-muted">No checks recorded.</p>}
      {approver || sub.payload ? (
        <>
          <h3 className="dbw-h3">What is in it</h3>
          <Summary kind={sub.kind} p={(sub.payload ?? {}) as Obj} />
          <details className="disclosure dbw-raw">
            <summary>The template as sent</summary>
            <Json value={sub.payload ?? {}} />
          </details>
        </>
      ) : null}
    </article>
  )
}

function Decide({ sub, onDone }: { sub: Submission; onDone: () => void }) {
  const { user } = useAuth()
  const own = isMine(user, sub.submitter)
  const needsScore = sub.dq_proposed == null
  const [dq, setDq] = useState(sub.dq_proposed != null ? String(sub.dq_proposed) : '')
  const [note, setNote] = useState('')
  const act = useAction()
  const [err, setErr] = useState<Error | null>(null)
  const score = Number(dq)
  const scoreOk = dq.trim() === '' ? !needsScore : Number.isFinite(score) && score >= 1 && score <= 5
  const flagged = flagCount(sub.checks)                       // these need a written note to approve (A-C-10)
  const noteMissing = flagged > 0 && !note.trim()
  const go = (decision: 'approve' | 'reject') => {
    setErr(null)
    void act.run(decision, () => api.decide(sub.id, { decision, dq_score: dq.trim() && decision === 'approve' ? score : null, note: note.trim() || null })
      .then(onDone, (e: Error) => { setErr(e) }))
  }
  return (
    <div className="dbw-decide">
      <h3 className="dbw-h3">Your review</h3>
      {own ? (
        <p className="msg msg--warning dbw-own" role="note">Another admin must approve this (four-eyes rule). You sent it, so you can read it here but not decide on it.</p>
      ) : (
        <p className="hint">Approving loads these values into the database as approved by {recordedAs(user)}. They are published with the next release.</p>
      )}
      <div className="dbw-form">
        <Field label={`Data-quality score ${needsScore ? '(needed)' : '(proposed from the data)'}`} quietHelp
          error={dq.trim() && !scoreOk ? 'Give a score from 1 to 5.' : undefined}
          help={`1 best, 5 worst.${needsScore ? ' This kind of data carries no scores, so the reviewer gives one.' : ' The average of the scores sent with the values; change it only with a reason in the note.'}`}>
          <TextInput type="number" min={1} max={5} step={0.1} inputMode="decimal" value={dq} onChange={setDq} disabled={own} />
        </Field>
        <Field label={flagged ? 'Note (needed)' : 'Note (optional)'} className="dbw-span-all"
          help={flagged ? `${fmtCount(flagged, 'check')} flagged this for you. Say why it is accepted.` : undefined}>
          <TextArea rows={2} value={note} onChange={setNote} disabled={own} />
        </Field>
      </div>
      <div className="dbw-actions">
        <Button variant="primary" disabled={own || !scoreOk || (needsScore && !dq.trim()) || noteMissing} busy={act.busy === 'approve'} onClick={() => go('approve')}
          title={own ? 'Another admin must approve this (four-eyes rule)' : undefined}>Approve</Button>
        <ConfirmButton label="Reject" question="Reject this submission? The sender sees your note." yes="Reject" danger
          disabled={own || !!act.busy} busy={act.busy === 'reject'} onYes={() => go('reject')} />
      </div>
      {err && <ErrorNote error={err} />}
    </div>
  )
}

function Publish({ approved, onStart, onDone }: { approved: Submission[]; onStart: () => void; onDone: (r: Schemas['Release']) => void }) {
  const [confirming, setConfirming] = useState(false)
  const [version, setVersion] = useState('')
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<Error | null>(null)
  const { user } = useAuth()
  const publish = () => {
    setBusy(true)
    setErr(null)
    api.release({ version: version.trim() || null, notes: notes.trim() || null })
      .then((r) => { setConfirming(false); onDone(r) }).catch((e: Error) => setErr(e)).finally(() => setBusy(false))
  }
  return (
    <Card className="dbw-publish" title={`${fmtCount(approved.length, 'approved change')} ${approved.length === 1 ? 'is' : 'are'} ready to publish`}
      intro="A release adds them to the data the calculator uses and records a version with a fingerprint of the data."
      actions={!confirming && <Button variant="primary" onClick={() => { onStart(); setConfirming(true) }}>Publish a release…</Button>}>
      {confirming && (
        <div className="dbw-publish__confirm">
          <p><strong>This release will publish:</strong></p>
          <ul>{approved.map((s) => <li key={s.id}>#{s.id} {kindLabel(s.kind)}, sent by {s.submitter}, approved by {s.reviewer}{s.dq_score != null ? `, data quality ${fmtNum(s.dq_score, 1)}` : ''}</li>)}</ul>
          <div className="dbw-form">
            <Field label="Version (optional)" help="Like v1.0.0. Leave it empty for the next one." quietHelp>
              <TextInput value={version} onChange={setVersion} placeholder="The next number" />
            </Field>
            <Field label="Release notes (optional)" className="dbw-span-wide">
              <TextInput value={notes} onChange={setNotes} />
            </Field>
          </div>
          <p className="hint">Recorded as published by {recordedAs(user)}. A release cannot be undone from here.</p>
          <div className="dbw-actions">
            <Button variant="primary" busy={busy} onClick={publish}>{`Publish ${fmtCount(approved.length, 'change')}`}</Button>
            <Button disabled={busy} onClick={() => setConfirming(false)}>Cancel</Button>
          </div>
        </div>
      )}
      {err && <ErrorNote error={err} />}
    </Card>
  )
}

// ---------------------------------------------------------------- readable summary of a template
const str = (v: unknown) => (v === null || v === undefined || v === '' ? MISSING : String(v))
const arr = (v: unknown): Obj[] => (Array.isArray(v) ? (v.filter((x) => x && typeof x === 'object') as Obj[]) : [])
const obj = (v: unknown): Obj => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : {})
const pedMean = (p: unknown) => {
  const v = Object.values(obj(p)).filter((x): x is number => typeof x === 'number')
  return v.length ? fmtNum(v.reduce((a, b) => a + b, 0) / v.length, 1) : MISSING
}

const SYNTHETIC: [string, ReactNode] = ['Synthetic', <strong key="syn">yes, made-up test data</strong>]

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return <dl className="dbw-facts">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
}

function Table({ head, rows, caption }: { head: string[]; rows: ReactNode[][]; caption: string }) {
  return (
    <div className="table-wrap dbw-sum-table">
      <table className="table table--dense">
        <caption className="sr-only">{caption}</caption>
        <thead><tr>{head.map((h, i) => <th key={i} scope="col">{h || <span className="sr-only">In or out</span>}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  )
}

function Summary({ kind, p }: { kind: string; p: Obj }) {
  const sum = useMemo(() => arr(p.bom).reduce((a, b) => a + (typeof b.mass_kg === 'number' ? b.mass_kg : 0), 0), [p])
  if (!Object.keys(p).length) return <p className="text-muted">The template is not available.</p>
  if (kind === 'process') {
    return (
      <>
        {arr(p.sources).map((s) => <Facts key={str(s.id)} rows={[['Source', <>{str(s.title)} <code>{str(s.id)}</code></>], ['Publisher', str(s.publisher)], ['Tier', str(s.tier)], ['Licence', str(s.licence)]]} />)}
        {arr(p.flows).length > 0 && <p className="text-muted">New products: {arr(p.flows).map((f) => `${str(f.name)} (${str(f.id)}, ${str(f.unit)})`).join('; ')}</p>}
        {arr(p.processes).map((pr) => (
          <div key={str(pr.id)} className="dbw-sum-proc">
            <Facts rows={[['Process', <>{str(pr.name)} <code>{str(pr.id)}</code></>], ['Makes', `${str(pr.reference_amount)} ${str(pr.reference_unit)} of ${str(pr.reference_flow_id)}`],
              ['Place and year', `${str(pr.state_code)}, ${str(pr.year)}`], ['Gap-filling level', str(pr.gapfill_level ?? 1)],
              ...(pr.is_synthetic ? [SYNTHETIC] : [])]} />
            <Table caption={`Inputs and outputs of ${str(pr.name)}`} head={['', 'Flow', 'Amount', 'Made by', 'Data quality', 'Page', 'Quoted words']}
              rows={arr(pr.exchanges).map((e) => [e.direction === 'output' ? 'Out' : 'In', <code key="f">{str(e.flow_id)}</code>, `${str(e.amount)} ${str(e.unit)}`,
                str(e.provider_process_id), pedMean(e.pedigree), str(obj(e.provenance).page), str(obj(e.provenance).quoted_span)])} />
          </div>
        ))}
      </>
    )
  }
  if (kind === 'bom') {
    const v = obj(p.vehicle)
    return (
      <>
        <Facts rows={[['Vehicle', <>{str(v.name)} <code>{str(v.id)}</code></>], ['Kind', `${str(v.segment)}, ${str(v.powertrain)}`],
          ['Kerb weight', `${str(v.kerb_mass_kg)} kg`], ['Energy use', `${str(v.lab_energy)} ${str(v.lab_energy_unit)} (${str(v.lab_cycle ?? 'MIDC')})`],
          ...(v.battery_kwh != null ? [['Battery', `${str(v.battery_kwh)} kWh`] as [string, ReactNode]] : []), ['Source', <code key="s">{str(obj(v.provenance).source_id)}</code>],
          ...(v.is_synthetic ? [SYNTHETIC] : [])]} />
        <Table caption="Parts of the vehicle" head={['Part', 'Material', 'kg', 'Made in', 'Page']}
          rows={arr(p.bom).map((b) => [str(b.component), <code key="m">{str(b.material_flow_id)}</code>, str(b.mass_kg), str(b.origin), str(obj(b.provenance).page)])} />
        <p className="text-muted">Parts add up to {fmtInt(Math.round(sum))} kg.</p>
      </>
    )
  }
  const profiles = arr(p.charging_profile).reduce<Record<string, number>>((a, r) => ({ ...a, [str(r.profile)]: (a[str(r.profile)] ?? 0) + (typeof r.w === 'number' ? r.w : 0) }), {})
  return (
    <>
      <Facts rows={[['Source', <code key="s">{str(p.source_id)}</code>], ...(arr(p.state_year).some((r) => r.is_synthetic) ? [SYNTHETIC] : [])]} />
      {arr(p.state_year).length > 0 && (
        <Table caption="State and year factors" head={['State', 'Year', 'Scenario', 'Generated (kg/kWh)', 'Used (kg/kWh)', 'Losses']}
          rows={arr(p.state_year).map((r) => [str(r.state_code), str(r.year), str(r.scenario), str(r.ef_production), str(r.ef_consumption), str(r.td_loss)])} />
      )}
      {Object.entries(profiles).map(([name, total]) => <p key={name} className="text-muted">Charging profile {name}: shares add up to {fmtNum(total, 3)}.</p>)}
      {arr(p.tod_profile).length > 0 && <p className="text-muted">Time-of-day profile: {fmtCount(arr(p.tod_profile).length, 'hour')}.</p>}
    </>
  )
}
