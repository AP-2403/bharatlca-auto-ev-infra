// Provenance (/tools/provenance): every value traced to its document, page and quoted text, its data quality and
// who approved it. The address holds what is open (?process=, &exchange=, ?source=), so the browser's Back works and
// a trace can be shared. Admins sign a source off here once they have looked at what the automatic check flags.
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, type Schemas, type Trace } from '../api/client'
import { useAuth } from '../auth/useAuth'
import { recordedAs } from '../auth/recordedAs'
import { Badge, Button, Card, ConfirmButton, DataTable, Disclosure, ErrorNote, Field, Msg, PageShell, TextInput } from '../components'
import { useAction, useLoad } from '../hooks'
import { fmtCount, fmtDate, fmtInt, fmtNum, fmtSig, MISSING } from '../lib/format'
import { calc } from '../tools/calc'
import { RefLine } from '../tools/parts'
import { useSettled } from '../tools/useCalc'

type Detail = Schemas['ProcessDetail']
type Exchange = Detail['exchanges'][number]
type SignRow = Awaited<ReturnType<typeof api.signoffStatus>>[number]

const TIER = ['', 'Official Indian', 'Indian disclosure or literature', 'International stand-in (flagged)']
const GAPFILL = ['', 'Indian value, matching state and year', 'Indian value adjusted in time or place', 'Indian company disclosure, read with AI and approved by a person',
  'International stand-in, re-run with Indian energy', 'Flagged machine-learning estimate (never in headline results)']
const PED = ['reliability', 'completeness', 'temporal', 'geographic', 'technological'] as const
const PAGE = 25

/** An amount with sensible figures: 1,234.5 · 0.04567 · 0.0000123. */
const amount = (x: number | undefined) => (x === undefined ? MISSING : Math.abs(x) >= 100 ? fmtNum(x, 1) : fmtSig(x, 4))

function TraceCard({ t }: { t: Trace }) {
  const pv = t.provenance
  const src = pv.source
  return (
    <Card title={`${t.flow.name ?? 'Value'}: ${amount(t.amount)} ${t.unit}`}
      intro={<>In {t.process.name} ({t.process.state_code}, {t.process.year}) {t.process.synthetic && <Badge tone="warning">Synthetic data</Badge>}</>}>
      <dl className="calc-facts">
        <dt>Source</dt>
        <dd>{src?.url ? <a className="link" href={src.url} target="_blank" rel="noreferrer">{src.title}</a> : src?.title ?? MISSING}
          <span className="text-muted"> · {src?.publisher}; {t.process.synthetic ? 'synthetic test data, not real' : TIER[src?.tier ?? 0] || MISSING}</span></dd>
        <dt>Page and table</dt><dd>{[pv.page && `page ${pv.page}`, pv.table_ref].filter(Boolean).join(', ') || MISSING}</dd>
        <dt>Quoted text</dt><dd>{pv.quoted_span ? <q>{pv.quoted_span}</q> : MISSING}</dd>
        <dt>Entered by</dt><dd>{pv.extractor}{pv.extractor_version ? ` (${pv.extractor_version})` : ''}</dd>
        <dt>Approved by</dt><dd>{pv.approver ? `${pv.approver}${pv.approved_at ? `, ${fmtDate(pv.approved_at)}` : ''}` : 'No one: loaded by a checked import'}</dd>
        <dt>Data quality (1 best, 5 worst)</dt><dd>{PED.map((k) => `${k} ${t.pedigree[k]}`).join(' · ')}</dd>
        <dt>Spread</dt><dd>Log-normal, geometric standard deviation {fmtNum(t.gsd, 3)}</dd>
        <dt>Gap-filling</dt><dd>Level {t.process.gapfill_level} of 5: {GAPFILL[t.process.gapfill_level ?? 0] || MISSING}</dd>
        <dt>Document fingerprint</dt><dd className="calc-hash">{pv.doc_sha256 ?? 'Checked by the import when it was loaded'}</dd>
      </dl>
      {(t.candidates ?? []).length > 0 && (
        <Disclosure summary={`Sources that disagree, kept side by side (${t.candidates!.length})`} defaultOpen>
          <DataTable caption="Sources that disagree on this value" plain rows={t.candidates} rowKey={(c, i) => `${c.source_id}-${i}`} columns={[
            { key: 's', header: 'Source', rowHeader: true, render: (c) => c.source_id },
            { key: 'a', header: 'Amount', numeric: true, render: (c) => amount(c.amount) },
            { key: 'q', header: 'Data quality', numeric: true, render: (c) => fmtNum(c.dqi_mean, 1) },
            { key: 'u', header: 'Used', render: (c) => (c.selected ? <Badge tone="success">Used</Badge> : '') },
          ]} />
        </Disclosure>
      )}
    </Card>
  )
}

function ProcessCard({ p }: { p: Detail }) {
  return (
    <Card title={p.name}
      intro={<>{[p.state_code, p.year, p.tech_route, p.status && `status ${p.status}`, `gap-filling level ${p.gapfill_level}`, `per ${p.reference_amount} of ${p.reference_flow}`].filter(Boolean).join(' · ')}
        {p.synthetic && <> <Badge tone="warning">Synthetic data</Badge></>}</>}>
      <DataTable caption={`Inputs and outputs of ${p.name}`} plain rows={p.exchanges} rowKey={(e) => e.exchange_id} columns={[
        { key: 'f', header: 'Flow', rowHeader: true, render: (e: Exchange) => e.flow_name ?? e.flow_id },
        { key: 'd', header: 'In or out', render: (e) => (e.direction === 'input' ? 'In' : 'Out') },
        { key: 'a', header: 'Amount', numeric: true, render: (e) => amount(e.amount) },
        { key: 'u', header: 'Unit', render: (e) => e.unit },
        { key: 'from', header: 'Made by', render: (e) => (e.provider_process_id ? <Link className="link" to={`?process=${encodeURIComponent(e.provider_process_id)}`}>{e.provider_process_id}</Link> : MISSING) },
        { key: 'q', header: 'Data quality', numeric: true, render: (e) => fmtNum(e.dqi_mean, 1) },
        { key: 's', header: 'Source', render: (e) => <span className="text-muted">{e.source_id}{e.page ? `, page ${e.page}` : ''}</span> },
        { key: 't', header: <span className="sr-only">Trace</span>, render: (e) => (
          <Button size="sm" variant="ghost" to={`?process=${encodeURIComponent(p.id)}&exchange=${e.exchange_id}`} aria-label={`Trace ${e.flow_name ?? e.flow_id}`}>Trace</Button>
        ) },
      ]} />
    </Card>
  )
}

function SignOff({ source, onSource }: { source: string | null; onSource: (s: string | null) => void }) {
  const q = useLoad('signoff', (signal) => api.signoffStatus(signal))
  const { user } = useAuth()
  const admin = user?.role === 'admin'
  const reviewer = admin ? recordedAs(user) : ''           // recorded by the API from the session (A-C-03)
  const act = useAction()
  const rows = q.data ?? []
  const tot = rows.reduce((a, r) => a + r.n_values, 0)
  const ok = rows.reduce((a, r) => a + r.n_approved, 0)
  const approve = (r: SignRow) => act.run(`sign:${r.source_id}`, () => api.signoff({ source_id: r.source_id }),
    (x) => `${fmtCount(x.values_approved, 'value')} of ${r.title ?? r.source_id} approved by ${x.reviewer ?? reviewer}.`).then((x) => { if (x) q.reload() })
  const check = (r: SignRow) => {
    const a = r.auto_check
    if (!a) return <span className="text-muted">Not run</span>
    if (!a.flags.length) return <Badge tone="success">{fmtInt(a.passed)} of {fmtInt(a.records)} pass{a.page_checked ? ` (${fmtInt(a.page_checked)} on the page)` : ''}</Badge>
    return (
      <Disclosure summary={`${fmtCount(a.flags.length, 'thing')} to look at`}>
        <ul className="calc-bullets">{a.flags.map((f) => <li key={f.provenance_id}>Value {f.provenance_id}{f.page ? `, page ${f.page}` : ''}: {f.issues.join('; ')}</li>)}</ul>
      </Disclosure>
    )
  }
  return (
    <Card title="A person approves every value"
      intro={q.data ? `${fmtInt(ok)} of ${fmtInt(tot)} values approved.` : undefined}
      actions={source ? <Button size="sm" onClick={() => onSource(null)}>Show all processes</Button> : undefined}>
      <p className="text-muted calc-note">
        The automatic check compares every value with the template it came from and, for documents, finds each quoted number
        on the cited page. Look at what it flags, spot-check a few traces, then sign the source off. Sign-offs are logged and
        survive a rebuild while the values stay the same.
      </p>
      <p className="text-muted calc-note">{admin ? `Sign-offs are recorded as ${reviewer}.` : 'Signing off needs an admin account; you can still look at every source and trace.'}</p>
      <Msg ok={act.ok} bad={act.bad} />
      {q.error ? <ErrorNote error={q.error} onRetry={q.reload} /> : (
        <Disclosure summary={`Sources (${rows.length})`} defaultOpen={!!q.data && ok < tot}>
          <DataTable caption="Sources and their approval" plain loading={q.loading} rows={q.data} rowKey={(r) => r.source_id} columns={[
            { key: 's', header: 'Source', rowHeader: true, render: (r) => r.title ?? r.source_id },
            { key: 't', header: 'Tier', numeric: true, render: (r) => fmtInt(r.tier) },
            { key: 'n', header: 'Values', numeric: true, render: (r) => fmtInt(r.n_values) },
            { key: 'a', header: 'Approved', numeric: true, render: (r) => (r.n_approved === r.n_values ? 'All' : fmtInt(r.n_approved)) },
            { key: 'by', header: 'By', render: (r) => r.approvers ?? MISSING },
            { key: 'c', header: 'Automatic check', render: check },
            { key: 'go', header: <span className="sr-only">Actions</span>, render: (r) => (
              <div className="cluster">
                <Button size="sm" variant="ghost" onClick={() => onSource(r.source_id)} aria-label={`Processes with values from ${r.title ?? r.source_id}`}>Processes</Button>
                {admin && r.n_approved < r.n_values && (
                  <ConfirmButton size="sm" label="Approve all" busy={act.busy === `sign:${r.source_id}`} disabled={!reviewer}
                    question={`Approve all ${fmtInt(r.n_values - r.n_approved)} values of ${r.title ?? r.source_id}?`} yes="Approve all" onYes={() => approve(r)} />
                )}
              </div>
            ) },
          ]} />
        </Disclosure>
      )}
    </Card>
  )
}

export default function Provenance() {
  const [params, setParams] = useSearchParams()
  const [text, setText] = useState(params.get('q') ?? '')
  const [shown, setShown] = useState(PAGE)
  const q = useSettled(text.trim(), 250)
  const pid = params.get('process')
  const xid = params.get('exchange')
  const source = params.get('source')

  const list = useLoad(`processes:${q}:${source ?? ''}`, (signal) => calc.processes(q, source, { signal }))
  const proc = useLoad(pid && `process:${pid}`, (signal) => api.process(pid!, signal))
  const trace = useLoad(xid && `trace:${xid}`, (signal) => api.trace(Number(xid), signal))
  const rows = list.data ?? []

  return (
    <PageShell title="Provenance" intro="Every value links to the document, page and quoted text it came from, its data quality score and who approved it.">
      <div className="stack">
        {xid && (trace.error ? <ErrorNote error={trace.error} onRetry={trace.reload} /> : trace.data && <TraceCard t={trace.data} />)}
        {pid && (proc.error ? <ErrorNote error={proc.error} onRetry={proc.reload} /> : proc.data && <ProcessCard p={proc.data} />)}
        <SignOff source={source} onSource={(s) => { setShown(PAGE); setParams(s ? { source: s } : {}) }} />
        <Card title={source ? `Processes with values from ${source}` : 'Find a process'}>
          <Field label="Name or id">
            <TextInput type="search" value={text} onChange={(v) => { setText(v); setShown(PAGE) }} placeholder="Steel, aluminium, cells…" width="md" />
          </Field>
          {list.error ? <ErrorNote error={list.error} onRetry={list.reload} /> : (
            <>
              <DataTable caption="Processes" plain loading={list.loading} rows={list.data ? rows.slice(0, shown) : null} rowKey={(p) => p.id}
                empty={q ? `No process matches “${q}”.` : 'No processes yet.'} columns={[
                  { key: 'n', header: 'Process', rowHeader: true, render: (p) => (
                    <><Link className="link" to={`?process=${encodeURIComponent(p.id)}`}>{p.name}</Link>{p.synthetic && <> <Badge tone="warning">Synthetic</Badge></>}</>
                  ) },
                  { key: 'r', header: 'Region', render: (p) => p.state_code ?? MISSING },
                  { key: 'y', header: 'Year', numeric: true, render: (p) => (p.year ? String(p.year) : MISSING) },
                  { key: 'x', header: 'Exchanges', numeric: true, render: (p) => fmtInt(p.n_exchanges) },
                  { key: 'q', header: 'Data quality', numeric: true, render: (p) => fmtNum(p.dqi_mean, 1) },
                  { key: 'g', header: 'Gap-filling level', numeric: true, render: (p) => fmtInt(p.gapfill_level) },
                ]} />
              {rows.length > shown && (
                <div className="cluster calc-more">
                  <span className="text-muted">Showing {fmtInt(shown)} of {fmtInt(rows.length)}.</span>
                  <Button size="sm" onClick={() => setShown((n) => n + PAGE)}>Show {fmtInt(Math.min(PAGE, rows.length - shown))} more</Button>
                </div>
              )}
            </>
          )}
          <RefLine>brief §3, provenance</RefLine>
        </Card>
      </div>
    </PageShell>
  )
}
