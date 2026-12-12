import { useCallback, useEffect, useState } from 'react'
import { api, type Schemas } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { recordedAs } from '../auth/recordedAs'

type Item = Schemas['ReviewItem']
type Run = Schemas['ExtractionRun']
type Status = 'pending' | 'approved' | 'rejected' | 're_extract' | 'all'
const PED = ['reliability', 'completeness', 'temporal', 'geographic', 'technological'] as const
const Q_LABEL: Record<string, string> = {
  energy_total: 'Total energy', energy_intensity_physical: 'Energy per unit output',
  scope1: 'Scope 1', scope2: 'Scope 2', ghg_intensity_physical: 'Scope 1+2 per unit output',
}
const STATUS_LABEL: Record<string, string> = { pending: 'Pending', approved: '✓ Approved', rejected: '✗ Rejected', re_extract: '↻ Re-extract' }

function tally(checks: Schemas['CheckResult'][]) {
  const hard = checks.filter((c) => !c.passed && c.severity !== 'flag').length
  const flag = checks.filter((c) => !c.passed && c.severity === 'flag').length
  return hard ? `✗ ${hard} failed` : flag ? `⚑ ${flag} flag${flag > 1 ? 's' : ''}` : `✓ ${checks.length} passed`
}

function Decide({ it, reviewer, onDone }: { it: Item; reviewer: string; onDone: () => void }) {
  // reviewer: who the API records (the signed-in admin, A-C-03); shown, never sent
  const [ped, setPed] = useState<Record<string, string>>({})
  const [note, setNote] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const full = PED.every((k) => ped[k])
  const go = (decision: 'approve' | 'reject' | 're_extract') => {
    setErr(null)
    const pedigree = full ? (Object.fromEntries(PED.map((k) => [k, Number(ped[k])])) as Schemas['Pedigree']) : undefined
    api.reviewDecide(it.id, { decision, pedigree: decision === 'approve' ? pedigree : undefined, note: note || undefined })
      .then(onDone).catch((e: Error) => setErr(e.message))
  }
  if (it.status !== 'pending') {
    return <p className="muted">{STATUS_LABEL[it.status]} by {it.reviewer} {it.decided_at ? `on ${new Date(it.decided_at).toLocaleString('en-IN')}` : ''}{it.note ? ` · “${it.note}”` : ''}</p>
  }
  return (
    <>
      <p className="sub">Approve sets the data quality (pedigree, 1 best to 5 worst). A failed check cannot be approved; a flag needs a note.</p>
      <div className="filters">
        {PED.map((k) => (
          <label key={k}>{k}<select value={ped[k] ?? ''} onChange={(e) => setPed({ ...ped, [k]: e.target.value })}>
            <option value="">–</option>{[1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}</select></label>
        ))}
        <label>Note<input value={note} onChange={(e) => setNote(e.target.value)} style={{ width: '16rem' }} /></label>
      </div>
      <div className="filters">
        <button className="reset" disabled={!reviewer || !full || it.hard_failed} onClick={() => go('approve')}>Approve</button>
        <button className="reset" disabled={!reviewer} onClick={() => go('re_extract')}>Re-extract</button>
        <button className="reset" disabled={!reviewer} onClick={() => go('reject')}>Reject</button>
        <span className="muted">Recorded as {reviewer}.</span>
      </div>
      {err && <p className="status bad">{err}</p>}
    </>
  )
}

function Detail({ it, reviewer, onDone }: { it: Item; reviewer: string; onDone: () => void }) {
  const e = it.extracted as Record<string, string | number | null>
  return (
    <div className="card">
      <h2>{String(e.entity)}: {Q_LABEL[String(e.quantity)] ?? e.quantity}, FY {String(e.period)}</h2>
      <p className="sub">{Number(e.value).toLocaleString('en-IN')} {String(e.unit ?? '')} · {it.source_id}, page {it.page}, {it.table_ref} ·
        extracted by {String(e.extractor ?? '')}{it.model_version && it.model_version !== e.extractor ? ` (${it.model_version})` : ''} ·
        document sha256 {it.doc_sha256?.slice(0, 12)}…</p>
      <blockquote className="src">“{String(e.quoted_span)}”</blockquote>
      <table className="data">
        <thead><tr><th className="txt">Check</th><th className="txt">Kind</th><th className="txt">Result</th><th className="txt">Detail</th></tr></thead>
        <tbody>
          {it.checks.map((c, i) => (
            <tr key={i}><td className="txt">{c.check}</td><td className="txt">{c.severity === 'flag' ? 'flag' : 'check'}</td>
              <td className="txt">{c.passed ? '✓ passed' : c.severity === 'flag' ? '⚑ flagged' : '✗ failed'}</td><td className="txt src">{c.message}</td></tr>
          ))}
        </tbody>
      </table>
      <Decide it={it} reviewer={reviewer} onDone={onDone} />
    </div>
  )
}

function Runs() {
  const [runs, setRuns] = useState<Run[] | null>(null)
  const [log, setLog] = useState<{ id: string; lines: string[] } | null>(null)
  useEffect(() => { api.reviewRuns().then(setRuns).catch(() => setRuns([])) }, [])
  return (
    <div className="card">
      <h2>Recorded extraction runs</h2>
      <p className="sub">Each run keeps the page text sent, every raw output and every check (curation/runs). Replay re-runs the
        checks on the recorded outputs: no PDF, no API key, no model call.</p>
      {!runs ? <p className="muted">Loading…</p> : runs.length === 0 ? <p className="muted">No runs yet: python -m curation.pipeline run …</p> : (
        <table className="data">
          <thead><tr><th className="txt">Document</th><th className="txt">Extractor</th><th>Tables</th><th>Values</th><th>Clean</th>
            <th>Flagged</th><th>Failed</th><th>Abstained</th><th /></tr></thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.run_id}>
                <td className="txt">{r.entity}, FY {r.fy}</td>
                <td className="txt">{r.extractor}{r.model_version ? ` (${r.model_version})` : ''}</td>
                <td>{r.summary.units}</td><td>{r.summary.values}</td><td>{r.summary.clean}</td><td>{r.summary.flagged}</td>
                <td>{r.summary.hard_failed}</td><td>{r.summary.abstained}</td>
                <td><button className="reset" onClick={() => api.reviewReplay(r.run_id).then((x) => setLog({ id: r.run_id, lines: x.log }))}>Replay</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {log && <pre className="log">{log.lines.join('\n')}</pre>}
    </div>
  )
}

export default function Review() {
  const [status, setStatus] = useState<Status>('pending')
  const [items, setItems] = useState<Item[] | null>(null)
  const [open, setOpen] = useState<Item | null>(null)
  const reviewer = recordedAs(useAuth().user)
  const [ready, setReady] = useState<Awaited<ReturnType<typeof api.reviewReady>>>([])
  const [msg, setMsg] = useState<string | null>(null)
  const load = useCallback(() => {
    api.reviewQueue(status).then(setItems).catch(() => setItems([]))
    api.reviewReady().then(setReady).catch(() => setReady([]))
  }, [status])
  useEffect(load, [load])
  const done = () => { setOpen(null); load() }
  return (
    <section>
      <h1>Review queue</h1>
      <p className="sub">N3 verified AI curation (PDF Fig. 2): pdfplumber selects the BRSR Principle 6 tables, Gemini extracts each
        table once with a fixed schema, and every value is checked for unit, plausibility range, verbatim quoted span and the
        report's own balance, compared with the rule-based parser and triangulated. Nothing enters the database without a person
        approving it here and the five Contribute steps.</p>
      <div className="filters">
        <label>Show<select value={status} onChange={(e) => setStatus(e.target.value as Status)}>
          {(['pending', 'approved', 're_extract', 'rejected', 'all'] as Status[]).map((s) => <option key={s} value={s}>{s === 'all' ? 'All' : STATUS_LABEL[s]}</option>)}
        </select></label>
        <span className="muted">Decisions are recorded as {reviewer}.</span>
      </div>
      {open && <Detail it={open} reviewer={reviewer} onDone={done} />}
      <div className="card">
        <h2>Values</h2>
        {!items ? <p className="muted">Loading…</p> : items.length === 0 ? <p className="muted">Nothing {status === 'all' ? '' : status} in the queue.</p> : (
          <table className="data">
            <thead><tr><th className="txt">Company</th><th className="txt">Quantity</th><th className="txt">FY</th><th>Value</th>
              <th className="txt">Unit</th><th>Page</th><th className="txt">Checks</th><th className="txt">Status</th><th /></tr></thead>
            <tbody>
              {items.map((it) => {
                const e = it.extracted as Record<string, string | number>
                return (
                  <tr key={it.id}>
                    <td className="txt">{e.entity}</td><td className="txt">{Q_LABEL[e.quantity] ?? e.quantity}</td><td className="txt" style={{ whiteSpace: 'nowrap' }}>{e.period}</td>
                    <td>{Number(e.value).toLocaleString('en-IN')}</td><td className="txt">{e.unit}</td><td>{it.page}</td>
                    <td className="txt">{tally(it.checks)}</td><td className="txt">{STATUS_LABEL[it.status]}</td>
                    <td><button className="reset" onClick={() => setOpen(it)}>Open</button></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>
      {ready.length > 0 && (
        <div className="card">
          <h2>Approved values → Contribute</h2>
          <p className="sub">A company-year with approved Scope 1, Scope 2 and an intensity becomes a plant-gate process template
            (A-N3-08) and goes to Contribute step 2, where a second reviewer approves it before release.</p>
          <table className="data">
            <thead><tr><th className="txt">Company</th><th className="txt">FY</th><th className="txt">Approved</th><th /></tr></thead>
            <tbody>
              {ready.map((r) => (
                <tr key={`${r.entity}|${r.period}`}>
                  <td className="txt">{r.entity}</td><td className="txt">{r.period}</td>
                  <td className="txt">{r.quantities.map((q) => Q_LABEL[q] ?? q).join(', ')}</td>
                  <td>{r.ready && <button className="reset" disabled={!reviewer}
                    onClick={() => api.reviewContribute(r.entity, r.period)
                      .then((s) => setMsg(`Submission #${s.id}: ${s.status.replace('_', ' ')}. Open Contribute for the second review.`))
                      .catch((e: Error) => setMsg(e.message))}>Send to Contribute</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {msg && <p className="muted">{msg}</p>}
        </div>
      )}
      <Runs />
    </section>
  )
}
