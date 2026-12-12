import { useEffect, useState } from 'react'
import { useAuth } from '../auth/AuthContext'
import { recordedAs } from '../auth/recordedAs'
import { useSearchParams } from 'react-router-dom'
import { api, type Schemas, type Trace } from '../api/client'
import { fmt } from '../components/common'

type Summary = Schemas['ProcessSummary']
type Detail = Schemas['ProcessDetail']

const TIER = ['', 'Tier 1, official Indian', 'Tier 2, Indian disclosure or literature', 'Tier 3, international proxy (flagged)']
const GAPFILL = ['', 'Indian value, matching state and year', 'Indian value adjusted in time or place', 'Indian disclosure via N3',
  'International proxy re-run with Indian energy', 'Flagged ML estimate (never in headline results)']
const PED = ['reliability', 'completeness', 'temporal', 'geographic', 'technological'] as const

const num = (x: number) => (Math.abs(x) >= 100 ? fmt(x, 1) : Math.abs(x) >= 0.01 ? x.toPrecision(4) : x.toExponential(3))

function TraceCard({ t }: { t: Trace }) {
  const pv = t.provenance
  return (
    <div className="card">
      <h2>{t.flow.name}: {num(t.amount)} {t.unit}</h2>
      <p className="sub">Exchange {t.exchange_id} of {t.process.name} ({t.process.state_code}, {t.process.year})
        {t.process.synthetic && <span className="badge synthetic">synthetic</span>}</p>
      <table className="data">
        <tbody>
          <tr><th className="txt">Source</th><td className="txt">{pv.source?.url ? <a href={pv.source.url} target="_blank" rel="noreferrer">{pv.source?.title}</a> : pv.source?.title}
            {' '}<span className="muted">({pv.source?.publisher}; {t.process?.synthetic ? 'synthetic test data, not real' : TIER[pv.source?.tier ?? 0]})</span></td></tr>
          <tr><th className="txt">Page / table</th><td className="txt">{[pv.page, pv.table_ref].filter(Boolean).join(' · ') || '–'}</td></tr>
          <tr><th className="txt">Quoted span</th><td className="txt"><q>{pv.quoted_span ?? '–'}</q></td></tr>
          <tr><th className="txt">Document SHA-256</th><td className="txt src">{pv.doc_sha256 ?? '– (checked by the ETL connector at load)'}</td></tr>
          <tr><th className="txt">Entered by</th><td className="txt">{pv.extractor}{pv.extractor_version ? ` (${pv.extractor_version})` : ''}</td></tr>
          <tr><th className="txt">Approved by</th><td className="txt">{pv.approver ? `${pv.approver}${pv.approved_at ? `, ${new Date(pv.approved_at).toLocaleDateString('en-IN')}` : ''}` : '– (loaded by a checked ETL connector)'}</td></tr>
          <tr><th className="txt">Pedigree (1 best – 5 worst)</th><td className="txt">{PED.map((k) => `${k} ${t.pedigree[k]}`).join(' · ')}</td></tr>
          <tr><th className="txt">Uncertainty</th><td className="txt">log-normal, GSD {t.gsd?.toFixed(3) ?? '–'}</td></tr>
          <tr><th className="txt">Gap-filling level</th><td className="txt">{t.process.gapfill_level}: {GAPFILL[t.process.gapfill_level ?? 0]}</td></tr>
        </tbody>
      </table>
      {(t.candidates ?? []).length > 0 && (
        <>
          <h2 style={{ marginTop: '1rem' }}>Conflicting sources, kept side by side</h2>
          <table className="data">
            <thead><tr><th className="txt">Source</th><th>Amount</th><th>Mean pedigree</th><th className="txt">Used</th></tr></thead>
            <tbody>{t.candidates!.map((c, i) => (
              <tr key={i}><td>{c.source_id}</td><td>{num(c.amount ?? 0)}</td><td>{c.dqi_mean?.toFixed(1)}</td><td className="txt">{c.selected ? '✓ selected' : ''}</td></tr>
            ))}</tbody>
          </table>
        </>
      )}
    </div>
  )
}

function SignOff({ onSource, source }: { onSource: (s: string | null) => void; source: string | null }) {
  const [rows, setRows] = useState<Awaited<ReturnType<typeof api.signoffStatus>> | null>(null)
  const { user } = useAuth()
  const admin = user?.role === 'admin'
  const reviewer = admin ? recordedAs(user) : ''           // recorded by the API from the session (A-C-03)
  const [msg, setMsg] = useState<string | null>(null)
  const load = () => api.signoffStatus().then(setRows).catch((e: Error) => setMsg(e.message))
  useEffect(() => { load() }, [])
  const tot = (rows ?? []).reduce((a, r) => a + r.n_values, 0)
  const ok = (rows ?? []).reduce((a, r) => a + r.n_approved, 0)
  const approve = (sid: string) => api.signoff({ source_id: sid })
    .then((r) => { setMsg(`${r.values_approved} values of ${sid} approved by ${r.reviewer ?? reviewer}`); load() }).catch((e: Error) => setMsg(e.message))
  return (
    <div className="card">
      <h2>Human approval of every value</h2>
      <p className="sub">{fmt(ok)} of {fmt(tot)} values approved by a reviewer. The automatic check compares every value with the template it was loaded from and, for documents, finds each quoted number on the cited page; look at what it flags, spot-check a few traces, then sign the source off. The sign-off is logged and kept in data/signoffs.csv, so it survives a rebuild while the values stay unchanged.</p>
      <div className="filters">{admin
          ? <span className="muted">Sign-offs are recorded as {reviewer}.</span>
          : <span className="muted">Signing off needs an admin account; you can still look at every source and trace.</span>}
        {source && <button className="reset" onClick={() => onSource(null)}>Show all processes</button>}
        {msg && <span className="muted">{msg}</span>}</div>
      <details className="table-view" open={!!rows && ok < tot}>
        <summary>Sources ({rows?.length ?? 0})</summary>
        <table className="data">
          <thead><tr><th className="txt">Source</th><th>Tier</th><th>Values</th><th>Approved</th><th className="txt">By</th><th className="txt">Automatic check</th><th /><th /></tr></thead>
          <tbody>{(rows ?? []).map((r) => (
            <tr key={r.source_id}>
              <td>{r.title ?? r.source_id} <span className="muted">[{r.source_id}]</span></td><td>{r.tier}</td><td>{r.n_values}</td>
              <td>{r.n_approved === r.n_values ? '✓ all' : r.n_approved}</td><td className="txt">{r.approvers ?? '–'}</td>
              <td className="txt">{!r.auto_check ? 'not run' : r.auto_check.flags.length === 0
                ? `✓ ${r.auto_check.passed}/${r.auto_check.records} pass${r.auto_check.page_checked ? ` (${r.auto_check.page_checked} on the page)` : ''}`
                : <details><summary>{r.auto_check.flags.length} to look at</summary>
                  <ul>{r.auto_check.flags.map((f) => <li key={f.provenance_id}>#{f.provenance_id}{f.page ? ` p.${f.page}` : ''}: {f.issues.join('; ')}</li>)}</ul>
                </details>}</td>
              <td><button className="reset" onClick={() => onSource(r.source_id)}>Review</button></td>
              <td>{admin && <button className="reset" disabled={!reviewer || r.n_approved === r.n_values} onClick={() => approve(r.source_id)}>Approve all</button>}</td>
            </tr>
          ))}</tbody>
        </table>
      </details>
    </div>
  )
}

export default function Provenance() {
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState(params.get('q') ?? '')
  const [list, setList] = useState<Summary[] | null>(null)
  const [proc, setProc] = useState<Detail | null>(null)
  const [trace, setTrace] = useState<Trace | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const pid = params.get('process')
  const xid = params.get('exchange')
  const source = params.get('source')

  useEffect(() => {
    const t = setTimeout(() => api.processes(q, source ?? undefined).then(setList).catch((e: Error) => setErr(e.message)), 200)
    return () => clearTimeout(t)
  }, [q, source])
  useEffect(() => {
    if (pid) api.process(pid).then(setProc).catch((e: Error) => setErr(e.message))
  }, [pid])
  useEffect(() => {
    if (xid) api.trace(Number(xid)).then(setTrace).catch((e: Error) => setErr(e.message))
  }, [xid])

  const open = (p: Record<string, string>) => setParams(p)

  return (
    <section className="viz-root">
      <h1>Provenance</h1>
      <p className="muted">Every value links to the document, page and quoted text it came from, its data-quality score and who approved it (PDF §3).</p>
      {err && <p className="err">{err}</p>}
      {xid && trace && <TraceCard t={trace} />}
      {pid && proc && (
        <div className="card">
          <h2>{proc.name}</h2>
          <p className="sub">{proc.id} · {proc.state_code} · {proc.year}{proc.tech_route ? ` · ${proc.tech_route}` : ''} · status {proc.status} ·
            gap-filling level {proc.gapfill_level} · reference: {proc.reference_amount} of {proc.reference_flow}
            {proc.synthetic && <span className="badge synthetic">synthetic</span>}</p>
          <table className="data">
            <thead><tr><th className="txt">Flow</th><th className="txt">In/out</th><th>Amount</th><th className="txt">Unit</th>
              <th className="txt">From process</th><th>Pedigree</th><th className="txt">Source</th><th /></tr></thead>
            <tbody>{proc.exchanges.map((e) => (
              <tr key={e.exchange_id}>
                <td>{e.flow_name}</td><td className="txt">{e.direction}</td><td>{num(e.amount)}</td><td className="txt">{e.unit}</td>
                <td className="txt">{e.provider_process_id ? <a href="#" onClick={(ev) => { ev.preventDefault(); open({ process: e.provider_process_id! }) }}>{e.provider_process_id}</a> : '–'}</td>
                <td>{e.dqi_mean?.toFixed(1)}</td><td className="txt src">{e.source_id}{e.page ? `, ${e.page}` : ''}</td>
                <td><button className="reset" onClick={() => open({ process: proc.id, exchange: String(e.exchange_id) })}>Trace</button></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <SignOff source={source} onSource={(s) => setParams(s ? { source: s } : {})} />
      <div className="card">
        <h2>{source ? `Processes with values from ${source}` : 'Find a process'}</h2>
        <div className="filters"><label>Name or id<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="steel, aluminium, cells…" /></label></div>
        {!list ? <p className="muted">Loading…</p> : (
          <table className="data">
            <thead><tr><th className="txt">Process</th><th className="txt">Region</th><th>Year</th><th>Exchanges</th><th>Mean pedigree</th><th>Gap-fill</th><th /></tr></thead>
            <tbody>{list.map((p) => (
              <tr key={p.id}>
                <td>{p.name}{p.synthetic && <span className="badge synthetic">synthetic</span>}</td><td className="txt">{p.state_code}</td><td>{p.year}</td>
                <td>{p.n_exchanges}</td><td>{p.dqi_mean != null ? p.dqi_mean.toFixed(1) : '–'}</td><td>{p.gapfill_level}</td>
                <td><button className="reset" onClick={() => open({ process: p.id })}>Open</button></td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </section>
  )
}
