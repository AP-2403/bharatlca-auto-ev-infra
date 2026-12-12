import { useCallback, useEffect, useState } from 'react'
import { api, type Schemas } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { isMine, recordedAs } from '../auth/recordedAs'

type Sub = Schemas['Submission']
type Kind = 'process' | 'bom' | 'grid'

// Round 1 PDF §5: adding a new dataset follows five steps; every step is logged.
const STEPS: { action: string; label: string }[] = [
  { action: '1_template_submitted', label: '1 Fill the template' },
  { action: '2_checks_run', label: '2 Automatic integration checks' },
  { action: '3_dq_scored', label: '3 Data-quality score' },
  { action: '4_approved', label: '4 Reviewer approval' },
  { action: '5_released', label: '5 Published in a versioned release' },
]
const KIND_LABEL: Record<Kind, string> = { process: 'Process data (LCI)', bom: 'Vehicle + bill of materials', grid: 'Grid layer (N1)' }
const STATUS_LABEL: Record<string, string> = {
  submitted: 'Submitted', checks_failed: '✗ Checks failed', checks_passed: '✓ Checks passed, awaiting review',
  approved: '✓ Approved, awaiting release', rejected: '✗ Rejected', released: '✓ Released',
}

function Checks({ s }: { s: Sub }) {
  const checks = s.checks ?? []
  const failed = checks.filter((c) => !c.passed)
  return (
    <table className="data">
      <thead><tr><th className="txt">Check</th><th className="txt">Result</th><th className="txt">Detail</th></tr></thead>
      <tbody>
        {(failed.length ? failed : checks).map((c, i) => (
          <tr key={i}><td>{c.check}</td><td className="txt">{c.passed ? '✓ passed' : '✗ failed'}</td><td className="txt src">{c.message}</td></tr>
        ))}
      </tbody>
    </table>
  )
}

function Timeline({ s }: { s: Sub }) {
  const done = new Map((s.steps ?? []).map((x) => [x.action, x]))
  const rejected = done.get('4_rejected')
  return (
    <ol className="steps">
      {STEPS.map((st) => {
        const d = done.get(st.action) ?? (st.action === '4_approved' ? rejected : undefined)
        const failed = (st.action === '2_checks_run' && s.status === 'checks_failed') || (st.action === '4_approved' && !!rejected)
        return (
          <li key={st.action} className={d ? (failed ? 'failed' : 'done') : ''}>
            <strong>{d ? (failed ? '✗ ' : '✓ ') : '○ '}{st.label}</strong>
            {d && <span className="muted"> · {d.actor} · {new Date(d.at).toLocaleString('en-IN')}</span>}
          </li>
        )
      })}
    </ol>
  )
}

/** Who the API records for a change: the signed-in admin's name and account number (A-C-03). */
function useRecordedAs(): string {
  const { user } = useAuth()
  return recordedAs(user)
}

function Review({ s, onDone }: { s: Sub; onDone: () => void }) {
  const me = useRecordedAs()
  const own = isMine(useAuth().user, s.submitter)
  const [dq, setDq] = useState(s.dq_proposed != null ? String(s.dq_proposed) : '')
  const [note, setNote] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const go = (decision: 'approve' | 'reject') => {
    setErr(null)
    api.decide(s.id, { decision, dq_score: dq ? Number(dq) : null, note: note || null })
      .then(onDone).catch((e: Error) => setErr(e.message))
  }
  return (
    <div className="filters">
      <label>Data-quality score, 1 best – 5 worst{s.dq_proposed != null ? ` (proposed ${s.dq_proposed})` : ' (assign)'}
        <input type="number" min={1} max={5} step={0.1} value={dq} onChange={(e) => setDq(e.target.value)} style={{ width: '6rem' }} /></label>
      <label>Note<input value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <button className="reset" disabled={own} onClick={() => go('approve')}>Approve</button>
      <button className="reset" disabled={own} onClick={() => go('reject')}>Reject</button>
      <span className="muted">{own ? 'You submitted this, so another admin must review it (four-eyes rule).' : `Recorded as ${me}.`}</span>
      {err && <span className="err">{err}</span>}
    </div>
  )
}

const METRIC_LABEL: Record<string, string> = { gwp100_kg_co2e: 'kg CO₂e', electricity_kwh: 'kWh electricity' }

function Vault({ onSent }: { onSent: (id: number) => void }) {
  const [aggs, setAggs] = useState<Schemas['VaultAggregate'][] | null>(null)
  const [f, setF] = useState({ contributor: '', product: 'steel', product_unit: 'kg', metric: 'gwp100_kg_co2e', value: '', year: '2025' })
  const me = useRecordedAs()
  const [msg, setMsg] = useState<string | null>(null)
  const load = useCallback(() => { api.vaultAggregates().then(setAggs).catch(() => setAggs([])) }, [])
  useEffect(load, [load])
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const submit = () => {
    setMsg(null)
    api.vaultSubmit({ ...f, value: Number(f.value), year: Number(f.year) })
      .then((r) => { setMsg(`Stored (receipt ${r.receipt}). Your value is not shown anywhere.`); setF({ ...f, value: '' }); load() })
      .catch((e: Error) => setMsg(e.message))
  }
  return (
    <div className="card">
      <h2>Confidential supplier vault</h2>
      <p className="sub">Suppliers enter one number per product. Company names are stored only as a salted hash and no single
        value is ever shown. An average is published only when at least 5 companies reported it and none makes up more than
        60% of the total (N8, A-N8-01..04). A published average can be sent into step 2 like any other template.</p>
      <div className="filters">
        <label>Company<input value={f.contributor} onChange={set('contributor')} /></label>
        <label>Product (flow id)<input value={f.product} onChange={set('product')} style={{ width: '9rem' }} /></label>
        <label>Per<select value={f.product_unit} onChange={set('product_unit')}>{['kg', 't', 'item', 'kWh'].map((u) => <option key={u}>{u}</option>)}</select></label>
        <label>Metric<select value={f.metric} onChange={set('metric')}>
          {Object.entries(METRIC_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label>Value<input type="number" min="0" step="any" value={f.value} onChange={set('value')} style={{ width: '6rem' }} /></label>
        <label>Year<input type="number" value={f.year} onChange={set('year')} style={{ width: '5rem' }} /></label>
        <button className="reset" disabled={!f.contributor || !(Number(f.value) > 0)} onClick={submit}>Store in vault</button>
      </div>
      {msg && <p className="muted">{msg}</p>}
      {aggs && aggs.length > 0 && (
        <>
          <p className="muted">Sending an average to the checks is recorded as {me}.</p>
          <table className="data">
            <thead><tr><th className="txt">Product</th><th className="txt">Metric</th><th>Year</th><th>Companies</th><th>Mean</th><th>CV</th><th className="txt">Status</th><th /></tr></thead>
            <tbody>
              {aggs.map((a) => (
                <tr key={a.key}>
                  <td className="txt">{a.product} (per {a.product_unit})</td><td className="txt">{METRIC_LABEL[a.metric] ?? a.metric}</td>
                  <td>{a.year}</td><td>{a.n_contributors}</td>
                  <td>{a.mean != null ? a.mean.toPrecision(3) : '–'}</td><td>{a.cv != null ? `${(100 * a.cv).toFixed(0)}%` : '–'}</td>
                  <td className="txt">{a.publishable ? 'Publishable' : `Withheld: ${a.withheld}`}</td>
                  <td>{a.publishable && <button className="reset"
                    onClick={() => api.vaultContribute(a.key).then((s) => onSent(s.id)).catch((e: Error) => setMsg(e.message))}>Send to checks</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  )
}

export default function Contribute() {
  const [kind, setKind] = useState<Kind>('process')
  const me = useRecordedAs()
  const [file, setFile] = useState<File | null>(null)
  const [subs, setSubs] = useState<Sub[] | null>(null)
  const [rels, setRels] = useState<Schemas['Release'][]>([])
  const [open, setOpen] = useState<Sub | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [version, setVersion] = useState('')
  const [notes, setNotes] = useState('')

  const reload = useCallback((focus?: number) => {
    api.submissions().then((x) => {
      setSubs(x)
      if (focus != null) api.submission(focus).then(setOpen)
    }).catch((e: Error) => setErr(e.message))
    api.releases().then(setRels).catch(() => setRels([]))
  }, [])
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get('open')
    reload(id ? Number(id) : undefined)
  }, [reload])

  const upload = () => {
    if (!file) return
    setBusy(true)
    setErr(null)
    api.contribute(kind, file).then((s) => reload(s.id)).catch((e: Error) => setErr(e.message)).finally(() => setBusy(false))
  }
  const publish = () => {
    setErr(null)
    api.release({ version: version || null, notes: notes || null }).then(() => reload(open?.id)).catch((e: Error) => setErr(e.message))
  }
  const approved = (subs ?? []).filter((s) => s.status === 'approved').length

  return (
    <section className="viz-root">
      <h1>Contribute</h1>
      <p className="muted">Add a dataset in five steps (PDF §5). Every step is logged, and released data is used by the engine without a code change.</p>
      {err && <p className="err">{err}</p>}

      <div className="card">
        <h2>1 Fill a template and upload it</h2>
        <p className="sub">Download a blank template:{' '}
          {(Object.keys(KIND_LABEL) as Kind[]).map((k, i) => (
            <span key={k}>{i ? ' · ' : ''}<a href={api.templateUrl(k)}>{KIND_LABEL[k]}</a></span>
          ))}. Columns marked * are required; every value needs a registered source.
        </p>
        <div className="filters">
          <label>Template<select value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
            {(Object.keys(KIND_LABEL) as Kind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
          </select></label>
          <label>Filled template (.xlsx or .json)<input type="file" accept=".xlsx,.json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
          <button className="reset" disabled={!file || busy} onClick={upload}>{busy ? 'Checking…' : 'Upload and check'}</button>
        </div>
        <p className="muted">Submitted as {me}. The Add data page in the database app has a guided form for the same templates.</p>
      </div>

      {open && (
        <div className="card">
          <h2>Submission {open.id}: {KIND_LABEL[open.kind as Kind] ?? open.kind}</h2>
          <p className="sub">{STATUS_LABEL[open.status]} · submitted by {open.submitter}
            {open.dq_score != null && <> · data quality {open.dq_score} (1 best, 5 worst)</>}
            {open.release_version && <> · in release {open.release_version}</>}</p>
          <Timeline s={open} />
          <Checks s={open} />
          {open.status === 'checks_passed' && <Review s={open} onDone={() => reload(open.id)} />}
        </div>
      )}

      <Vault onSent={(id) => reload(id)} />

      <div className="card">
        <h2>Submissions</h2>
        {!subs ? <p className="muted">Loading…</p> : subs.length === 0 ? <p className="muted">No submissions yet.</p> : (
          <table className="data">
            <thead><tr><th>#</th><th className="txt">Template</th><th className="txt">Submitter</th><th className="txt">Status</th>
              <th>Data quality</th><th className="txt">Reviewer</th><th className="txt">Release</th><th /></tr></thead>
            <tbody>
              {subs.map((s) => (
                <tr key={s.id}>
                  <td>{s.id}</td><td className="txt">{KIND_LABEL[s.kind as Kind] ?? s.kind}</td><td className="txt">{s.submitter}</td>
                  <td className="txt">{STATUS_LABEL[s.status]}</td><td>{s.dq_score ?? '–'}</td><td className="txt">{s.reviewer ?? '–'}</td>
                  <td className="txt">{s.release_version ?? '–'}</td>
                  <td><button className="reset" onClick={() => api.submission(s.id).then(setOpen)}>Open</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card">
        <h2>5 Publish a release</h2>
        <p className="sub">{approved} approved submission{approved === 1 ? '' : 's'} waiting. A release writes them to the catalogue the engine reads and records a data hash.</p>
        <div className="filters">
          <label>Version (default: next)<input value={version} placeholder="v1.0.0" onChange={(e) => setVersion(e.target.value)} style={{ width: '7rem' }} /></label>
          <label>Notes<input value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
          <button className="reset" disabled={approved === 0} onClick={publish}>Publish release</button>
        </div>
        <p className="muted">Published as {me}.</p>
        {rels.length > 0 && (
          <table className="data">
            <thead><tr><th className="txt">Version</th><th className="txt">Date</th><th className="txt">Submissions</th><th className="txt">Data hash</th><th className="txt">Notes</th></tr></thead>
            <tbody>
              {rels.map((r) => (
                <tr key={r.version}><td>{r.version}</td><td className="txt">{r.created_at ? new Date(r.created_at).toLocaleDateString('en-IN') : ''}</td>
                  <td className="txt">{(r.submissions ?? []).join(', ')}</td><td className="txt src">{r.data_hash.slice(0, 12)}…</td><td className="txt">{r.notes ?? ''}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  )
}
