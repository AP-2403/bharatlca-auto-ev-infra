// Pending changes (admins only): every submitted dataset with its checks and steps; approve or reject one (another
// admin than the one who sent it: four-eyes, A-C-02), and publish the approved ones in a release (PDF §5 step 5).
import { useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type Schemas, type TemplateKind } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { isMine, recordedAs } from '../auth/recordedAs'
import { KIND, kindLabel } from './add/labels'
import { CheckList, StatusChip, Timeline, type Submission } from './add/ui'
import { ErrorNote, fmtInt, fmtWhen, Json, Spinner, useLoad, useTitle } from './shared'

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
  useTitle('Pending changes')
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
  const list = useLoad(`subs-${n}`, () => api.submissions())
  const releases = useLoad(`releases-${n}`, api.releases)
  const setParam = (k: string, v: string | null) => {
    if (k === 'open') keepFocus.current = false
    const p = new URLSearchParams(params)
    if (v) p.set(k, v)
    else p.delete(k)
    setParams(p, { replace: k !== 'open' })
  }

  const all = list.data ?? []
  const shown = all.filter((s) => (!status || s.status === status) && (!kind || s.kind === kind))
  const count = (st: string) => all.filter((s) => (!st || s.status === st) && (!kind || s.kind === kind)).length
  const approved = all.filter((s) => s.status === 'approved')

  return (
    <div className="db-page db-pend">
      <div className="db-head">
        <div>
          <h1>Pending changes</h1>
          <p className="db-sub">Datasets sent through Add data. Another admin reviews each one; approved ones are published together in the next release.</p>
        </div>
      </div>

      {published && (
        <div className="db-note db-pend-publish" role="status" ref={publishedNote} tabIndex={-1}>
          <strong>Published {published.version}.</strong>
          <span>{(published.submissions ?? []).length} change{(published.submissions ?? []).length === 1 ? ' is' : 's are'} now in the data the calculator uses.{' '}
            <button type="button" className="db-link" onClick={() => setPublished(null)}>Dismiss</button></span>
        </div>
      )}
      {approved.length > 0 && <Publish approved={approved} onStart={() => setPublished(null)} onDone={(r) => { keepFocus.current = !!open; setPublished(r); reload() }} />}

      <div className="db-pend-tools">
        <div className="db-pend-filters" role="radiogroup" aria-label="Show">
          {FILTERS.map((f) => (
            <button key={f.value} type="button" role="radio" aria-checked={status === f.value} className="db-filter-chip" onClick={() => setParam('status', f.value || null)}>
              {f.label} <span className="db-count">{fmtInt(count(f.value))}</span>
            </button>
          ))}
        </div>
        <label className="db-pend-kind">Kind{' '}
          <select className="db-input" value={kind} onChange={(e) => setParam('kind', e.target.value || null)}>
            <option value="">All kinds</option>
            {(Object.keys(KIND) as TemplateKind[]).map((k) => <option key={k} value={k}>{KIND[k].short}</option>)}
          </select>
        </label>
      </div>

      {list.error && <ErrorNote error={list.error} />}
      <div className="db-pend-body">
        <div className="db-pend-list">
          {!list.data && list.loading ? <Spinner /> : shown.length === 0 ? (
            <p className="db-empty">{all.length ? 'Nothing here with these filters.' : 'Nothing has been sent yet. Use Add data to send the first dataset.'}</p>
          ) : (
            <ul>
              {shown.map((s) => (
                <li key={s.id}>
                  <button type="button" className={`db-pend-item${open === s.id ? ' on' : ''}`} aria-current={open === s.id ? 'true' : undefined} onClick={() => setParam('open', String(s.id))}>
                    <span className="top"><strong>#{s.id} {kindLabel(s.kind)}</strong><StatusChip status={s.status} version={s.release_version} /></span>
                    <span className="db-muted">by {s.submitter ?? 'unknown'}{s.created_at ? ` · ${fmtWhen(s.created_at)}` : ''}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="db-pend-detail">
          {open ? <Detail key={`${open}-${n}`} id={open} onChange={reload} keepFocusRef={keepFocus} /> : (
            <div className="db-empty">Pick a submission to see what is in it, its checks and its steps.</div>
          )}
        </div>
      </div>

      {releases.data && releases.data.length > 0 && (
        <section className="db-pend-releases">
          <h2>Releases</h2>
          <ul>
            {releases.data.slice(0, 6).map((r) => (
              <li key={r.version}><strong>{r.version}</strong>{r.created_at && <span className="db-muted"> · {fmtWhen(r.created_at)}</span>}
                <span className="db-muted"> · {(r.submissions ?? []).length ? `submissions ${(r.submissions ?? []).map((x) => `#${x}`).join(', ')}` : 'built-in data'}</span>
                {r.notes && <span> · {r.notes}</span>}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- one submission
function Detail({ id, onChange, keepFocusRef }: { id: number; onChange: () => void; keepFocusRef: RefObject<boolean> }) {
  const s = useLoad(`sub-${id}`, () => api.submissionPayload(id))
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
  if (s.error) return <ErrorNote error={s.error} />
  if (!s.data) return <Spinner />
  const sub = s.data
  return (
    <article className="db-panel db-pend-card" aria-labelledby="pend-h">
      <header>
        <h2 id="pend-h" ref={heading} tabIndex={-1}>#{sub.id} {KIND[sub.kind as TemplateKind]?.title ?? sub.kind}</h2>
        <StatusChip status={sub.status} version={sub.release_version} />
      </header>
      <p className="db-muted">Sent by {sub.submitter}{sub.created_at ? ` on ${fmtWhen(sub.created_at)}` : ''}
        {sub.reviewer ? ` · ${sub.status === 'rejected' ? 'rejected' : 'approved'} by ${sub.reviewer}` : ''}
        {sub.dq_score != null && sub.status !== 'checks_passed' ? ` · data quality ${sub.dq_score} (1 best, 5 worst)` : ''}</p>
      {sub.note && <p className="db-pend-note">“{sub.note}”</p>}

      {sub.status === 'checks_passed' && <Decide sub={sub} onDone={onChange} />}

      <h3>Steps</h3>
      <Timeline s={sub} />
      <h3>Automatic checks</h3>
      {(sub.checks ?? []).length ? <CheckList checks={sub.checks ?? []} /> : <p className="db-muted">No checks recorded.</p>}
      <h3>What is in it</h3>
      <Summary kind={sub.kind} p={(sub.payload ?? {}) as Obj} />
      <details className="db-pend-raw">
        <summary>The template as sent</summary>
        <Json value={sub.payload ?? {}} />
      </details>
    </article>
  )
}

function Decide({ sub, onDone }: { sub: Submission; onDone: () => void }) {
  const { user } = useAuth()
  const own = isMine(user, sub.submitter)
  const needsScore = sub.dq_proposed == null
  const [dq, setDq] = useState(sub.dq_proposed != null ? String(sub.dq_proposed) : '')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState<'approve' | 'reject' | null>(null)
  const [err, setErr] = useState<Error | null>(null)
  const score = Number(dq)
  const scoreOk = dq.trim() === '' ? !needsScore : Number.isFinite(score) && score >= 1 && score <= 5
  const go = (decision: 'approve' | 'reject') => {
    setBusy(decision)
    setErr(null)
    api.decide(sub.id, { decision, dq_score: dq.trim() && decision === 'approve' ? score : null, note: note.trim() || null })
      .then(onDone).catch((e: Error) => setErr(e)).finally(() => setBusy(null))
  }
  return (
    <div className="db-pend-decide">
      <h3>Your review</h3>
      {own ? (
        <p className="db-pend-own" role="note">Another admin must approve this (four-eyes rule). You sent it, so you can read it here but not decide on it.</p>
      ) : (
        <p className="db-hint">Approving loads these values into the database as approved by {recordedAs(user)}. They are published with the next release.</p>
      )}
      <div className="db-form-grid">
        <div className="db-field-block">
          <label className="db-field-label" htmlFor="pend-dq">Data-quality score {needsScore ? '(needed)' : '(proposed from the data)'}</label>
          <input id="pend-dq" className={`db-input wide${dq.trim() && !scoreOk ? ' invalid' : ''}`} type="number" min={1} max={5} step={0.1} inputMode="decimal" value={dq}
            onChange={(e) => setDq(e.target.value)} disabled={own} aria-describedby="pend-dq-h" />
          <span className="db-hint" id="pend-dq-h">1 best, 5 worst.{needsScore ? ' This kind of data carries no scores, so the reviewer gives one.' : ' The average of the scores sent with the values; change it only with a reason in the note.'}</span>
        </div>
        <div className="db-field-block wide">
          <label className="db-field-label" htmlFor="pend-note">Note (optional)</label>
          <textarea id="pend-note" className="db-input wide" rows={2} value={note} onChange={(e) => setNote(e.target.value)} disabled={own} />
        </div>
      </div>
      <div className="db-add-actions">
        <button type="button" className="db-btn primary" disabled={own || !!busy || !scoreOk || (needsScore && !dq.trim())} onClick={() => go('approve')}
          title={own ? 'Another admin must approve this (four-eyes rule)' : undefined}>{busy === 'approve' ? 'Approving…' : 'Approve'}</button>
        <button type="button" className="db-btn" disabled={own || !!busy} onClick={() => go('reject')}>{busy === 'reject' ? 'Rejecting…' : 'Reject'}</button>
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
    <section className="db-panel db-pend-publish" aria-labelledby="pub-h">
      <div className="db-pend-publish-head">
        <div>
          <h2 id="pub-h">{approved.length} approved change{approved.length === 1 ? ' is' : 's are'} ready to publish</h2>
          <p className="db-hint">A release adds them to the data the calculator uses and records a version with a fingerprint of the data.</p>
        </div>
        {!confirming && <button type="button" className="db-btn primary" onClick={() => { onStart(); setConfirming(true) }}>Publish a release…</button>}
      </div>
      {confirming && (
        <div className="db-pend-confirm">
          <p><strong>This release will publish:</strong></p>
          <ul>{approved.map((s) => <li key={s.id}>#{s.id} {kindLabel(s.kind)}, sent by {s.submitter}, approved by {s.reviewer}{s.dq_score != null ? `, data quality ${s.dq_score}` : ''}</li>)}</ul>
          <div className="db-form-grid">
            <div className="db-field-block">
              <label className="db-field-label" htmlFor="pub-v">Version (optional)</label>
              <input id="pub-v" className="db-input wide" value={version} onChange={(e) => setVersion(e.target.value)} placeholder="the next number" aria-describedby="pub-v-h" />
              <span className="db-hint" id="pub-v-h">Like v1.0.0. Leave empty for the next one.</span>
            </div>
            <div className="db-field-block wide">
              <label className="db-field-label" htmlFor="pub-n">Release notes (optional)</label>
              <input id="pub-n" className="db-input wide" value={notes} onChange={(e) => setNotes(e.target.value)} />
            </div>
          </div>
          <p className="db-hint">Recorded as published by {recordedAs(user)}. A release cannot be undone from here.</p>
          <div className="db-add-actions">
            <button type="button" className="db-btn primary" disabled={busy} onClick={publish}>{busy ? 'Publishing…' : `Publish ${approved.length} change${approved.length === 1 ? '' : 's'}`}</button>
            <button type="button" className="db-btn" disabled={busy} onClick={() => setConfirming(false)}>Cancel</button>
          </div>
        </div>
      )}
      {err && <ErrorNote error={err} />}
    </section>
  )
}

// ---------------------------------------------------------------- readable summary of a template
const str = (v: unknown) => (v === null || v === undefined || v === '' ? '–' : String(v))
const arr = (v: unknown): Obj[] => (Array.isArray(v) ? (v.filter((x) => x && typeof x === 'object') as Obj[]) : [])
const obj = (v: unknown): Obj => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : {})
const pedMean = (p: unknown) => {
  const v = Object.values(obj(p)).filter((x): x is number => typeof x === 'number')
  return v.length ? (v.reduce((a, b) => a + b, 0) / v.length).toFixed(1) : '–'
}

const SYNTHETIC: [string, ReactNode] = ['Synthetic', <strong key="syn">yes, made-up test data</strong>]

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return <dl className="db-pend-facts">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
}

function Table({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  return (
    <div className="db-grid-wrap db-pend-table">
      <table className="db-grid plain">
        <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="wrap">{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  )
}

function Summary({ kind, p }: { kind: string; p: Obj }) {
  const sum = useMemo(() => arr(p.bom).reduce((a, b) => a + (typeof b.mass_kg === 'number' ? b.mass_kg : 0), 0), [p])
  if (!Object.keys(p).length) return <p className="db-muted">The template is not available.</p>
  if (kind === 'process') {
    return (
      <>
        {arr(p.sources).map((s) => <Facts key={str(s.id)} rows={[['Source', <>{str(s.title)} <code>{str(s.id)}</code></>], ['Publisher', str(s.publisher)], ['Tier', str(s.tier)], ['Licence', str(s.licence)]]} />)}
        {arr(p.flows).length > 0 && <p className="db-muted">New products: {arr(p.flows).map((f) => `${str(f.name)} (${str(f.id)}, ${str(f.unit)})`).join('; ')}</p>}
        {arr(p.processes).map((pr) => (
          <div key={str(pr.id)} className="db-pend-proc">
            <Facts rows={[['Process', <>{str(pr.name)} <code>{str(pr.id)}</code></>], ['Makes', `${str(pr.reference_amount)} ${str(pr.reference_unit)} of ${str(pr.reference_flow_id)}`],
              ['Place and year', `${str(pr.state_code)}, ${str(pr.year)}`], ['Gap-filling level', str(pr.gapfill_level ?? 1)],
              ...(pr.is_synthetic ? [SYNTHETIC] : [])]} />
            <Table head={['', 'Flow', 'Amount', 'Made by', 'Data quality', 'Page', 'Quoted words']}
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
        <Table head={['Part', 'Material', 'kg', 'Made in', 'Page']}
          rows={arr(p.bom).map((b) => [str(b.component), <code key="m">{str(b.material_flow_id)}</code>, str(b.mass_kg), str(b.origin), str(obj(b.provenance).page)])} />
        <p className="db-muted">Parts add up to {fmtInt(Math.round(sum))} kg.</p>
      </>
    )
  }
  const profiles = arr(p.charging_profile).reduce<Record<string, number>>((a, r) => ({ ...a, [str(r.profile)]: (a[str(r.profile)] ?? 0) + (typeof r.w === 'number' ? r.w : 0) }), {})
  return (
    <>
      <Facts rows={[['Source', <code key="s">{str(p.source_id)}</code>], ...(arr(p.state_year).some((r) => r.is_synthetic) ? [SYNTHETIC] : [])]} />
      {arr(p.state_year).length > 0 && (
        <Table head={['State', 'Year', 'Scenario', 'Generated (kg/kWh)', 'Used (kg/kWh)', 'Losses']}
          rows={arr(p.state_year).map((r) => [str(r.state_code), str(r.year), str(r.scenario), str(r.ef_production), str(r.ef_consumption), str(r.td_loss)])} />
      )}
      {Object.entries(profiles).map(([name, total]) => <p key={name} className="db-muted">Charging profile {name}: shares add up to {total.toFixed(3)}.</p>)}
      {arr(p.tod_profile).length > 0 && <p className="db-muted">Time-of-day profile: {arr(p.tod_profile).length} hours.</p>}
    </>
  )
}

