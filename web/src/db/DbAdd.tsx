// Add data (editors and admins, A-AUTH-08): pick what to add, fill it in here or upload a filled template, check it without saving,
// then send it for review. The same five steps as the Excel route (Round 1 PDF §5, ingestion/contribute.py); the
// person recorded is the signed-in account (A-C-03). While read-only maintenance is on (A-AUTH-13) an editor can
// still fill in the form, but checking and sending wait until it is over. A filled form is sent as the JSON payload it was checked as
// (/contribute/json, up to 2 MB); an uploaded file is sent as the same file (/contribute, up to 5 MB), so a file that
// passed its check is never refused for size when it is sent (A-C-04).
// The form is kept in this browser tab (sessionStorage), so a reload, another screen, or a sign-in that ends mid-way
// does not lose it.
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Schemas, type TemplateKind } from '../api/client'
import { useAuth, useWriteBlock } from '../auth/useAuth'
import { recordedAs } from '../auth/recordedAs'
import { Button, Card, ConfirmButton, ErrorNote, Loading, Msg, PageShell } from '../components'
import { useLoad, useTitle } from '../hooks'
import { fmtInt, fmtNum } from '../lib/format'
import { BomFields, GridFields, ProcessFields } from './add/forms'
import { fileError, KIND } from './add/labels'
import { emptyBom, emptyGrid, emptyProcess, payloadOf, type BomForm, type GridForm, type ProcessForm } from './add/payload'
import { CheckList } from './add/ui'
import './work.css'

type Forms = { process: ProcessForm; bom: BomForm; grid: GridForm }
type Way = 'form' | 'file'
type CheckResult = Schemas['ContributeCheck']
const DRAFT = 'bharatlca-add-draft'
const KINDS: TemplateKind[] = ['process', 'bom', 'grid']

/** The form survives a reload or a visit to another screen in this tab (sessionStorage), never beyond it. */
function useDraft(): [Forms, (k: TemplateKind, f: Forms[TemplateKind]) => void, (k: TemplateKind) => void] {
  const [forms, setForms] = useState<Forms>(() => {
    const blank = { process: emptyProcess(), bom: emptyBom(), grid: emptyGrid() }
    try {
      const saved = JSON.parse(sessionStorage.getItem(DRAFT) ?? 'null') as Partial<Forms> | null
      return saved ? { ...blank, ...saved } : blank
    } catch { return blank }
  })
  useEffect(() => { try { sessionStorage.setItem(DRAFT, JSON.stringify(forms)) } catch { /* storage full or blocked */ } }, [forms])
  const set = useCallback((k: TemplateKind, f: Forms[TemplateKind]) => setForms((all) => ({ ...all, [k]: f })), [])
  const reset = useCallback((k: TemplateKind) => setForms((all) => ({ ...all, [k]: k === 'process' ? emptyProcess() : k === 'bom' ? emptyBom() : emptyGrid() })), [])
  return [forms, set, reset]
}

/** A file's size as people read it on their computer: KB under a megabyte, MB above (decimal, as the limit is). */
const fileSize = (n: number) => (n < 1e6 ? `${fmtInt(Math.max(1, n / 1000))} KB` : `${fmtNum(n / 1e6, 1)} MB`)

const STEP_NAMES = ['What to add', 'Fill in or upload', 'Check and send']

export default function DbAdd() {
  useTitle('Add data')
  const { user } = useAuth()
  const blocked = useWriteBlock()
  const reviewer = user?.role === 'admin' ? 'Another admin' : 'An admin'
  const options = useLoad('contribute-options', (signal) => api.contributeOptions(signal))
  const states = useLoad('states', (signal) => api.states(signal))
  const [step, setStep] = useState<1 | 2 | 3>(1)
  const [kind, setKind] = useState<TemplateKind | null>(null)
  const [way, setWay] = useState<Way>('form')
  const [file, setFile] = useState<File | null>(null)
  const [forms, setForm, resetForm] = useDraft()
  const [result, setResult] = useState<CheckResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const [sent, setSent] = useState<Schemas['Submission'] | null>(null)
  // saved, but the checks failed when they ran again on saving (something changed after "Check it")
  const [stale, setStale] = useState<Schemas['Submission'] | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  // the answer of a check or a send belongs to the attempt that asked: going back or asking again drops a late one
  const attempt = useRef(0)

  // a new step takes the keyboard focus to its heading, so the change is announced and Tab starts there
  useEffect(() => { heading.current?.focus() }, [step, sent])

  const go = (s: 1 | 2 | 3) => { attempt.current++; setBusy(false); setError(null); setStep(s) }
  const edit = <K extends TemplateKind>(k: K) => (p: Partial<Forms[K]>) => { setResult(null); setForm(k, { ...forms[k], ...p }) }

  const runCheck = () => {
    if (!kind) return
    const mine = ++attempt.current
    setBusy(true)
    setError(null)
    setResult(null)
    setStale(null)
    setStep(3)
    const call = way === 'file' && file ? api.contributeCheckFile(kind, file) : api.contributeCheck(kind, payloadOf(kind, forms))
    call.then((r) => { if (attempt.current === mine) setResult(r) })
      .catch((e: Error) => { if (attempt.current === mine) setError(e) })
      .finally(() => { if (attempt.current === mine) setBusy(false) })
  }
  const submit = () => {
    if (!kind || !result?.passed) return
    const mine = ++attempt.current
    setBusy(true)
    setError(null)
    setStale(null)
    // a form: exactly the payload that was checked; a file: the same file, read again the same way on the server
    const call = way === 'file' && file ? api.contribute(kind, file) : api.contributeJson(kind, result.payload)
    call.then((s) => {
      if (attempt.current !== mine) return
      // the server runs every check again when it saves; if one fails now, say so instead of "Sent for review"
      if (s.status === 'checks_failed') {
        setResult({ ...result, passed: false, dq_proposed: null, checks: s.checks?.length ? s.checks : result.checks })
        setStale(s)
        return
      }
      setSent(s)
      if (way === 'form') resetForm(kind)
    }).catch((e: Error) => { if (attempt.current === mine) setError(e) })
      .finally(() => { if (attempt.current === mine) setBusy(false) })
  }
  const startOver = () => { setSent(null); setStale(null); setResult(null); setFile(null); setKind(null); setStep(1) }
  // a file chosen for one kind is not kept for another (it would be checked as the wrong template)
  const pickKind = (k: TemplateKind) => { if (k !== kind) setFile(null); setKind(k); setResult(null); setStale(null) }

  const loadError = options.error ?? states.error
  if (loadError) {
    return (
      <PageShell title="Add data" align="start" className="dbw">
        <ErrorNote error={loadError} onRetry={() => { options.reload(); states.reload() }} />
      </PageShell>
    )
  }
  if (!options.data || !states.data) return <Loading page label="Opening the form" />
  const o = options.data

  if (sent) {
    return (
      <div className="page page--narrow dbw">
        <div className="dbw-done" role="status">
          <span className="dbw-done__mark" aria-hidden="true">✓</span>
          <h1 className="dbw-done__title" ref={heading} tabIndex={-1}>Sent for review</h1>
          <p>{KIND[sent.kind as TemplateKind]?.title ?? sent.kind} is saved as submission <strong>#{sent.id}</strong>, recorded as {sent.submitter}.
            {' '}{reviewer} now reviews it; once approved, it goes out with the next release.</p>
          <div className="cluster dbw-done__actions">
            <Button variant="primary" to={`/db/pending?open=${sent.id}`}>See it in Submissions</Button>
            <Button onClick={startOver}>Add something else</Button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <PageShell title="Add data" align="start" className="dbw dbw-add"
      intro={`Add a dataset in three short steps. Nothing is saved until you send it, and ${reviewer.toLowerCase()} approves it before it is published.`}>
      {blocked && <Msg tone="warning">Checking and sending are paused while the database is in read-only maintenance. You can fill in the form now and send it afterwards.</Msg>}

      <ol className="steps dbw-steps" aria-label="Steps">
        {STEP_NAMES.map((name, i) => (
          <li key={name} className={step > i + 1 ? 'is-done' : undefined} aria-current={step === i + 1 ? 'step' : undefined}>{name}</li>
        ))}
      </ol>
      <p className="dbw-steps-short" aria-hidden="true">Step {step} of 3: {STEP_NAMES[step - 1]}</p>

      {step === 1 && (
        <section aria-labelledby="add-h1">
          <h2 className="dbw-step__title" id="add-h1" ref={heading} tabIndex={-1}>What would you like to add?</h2>
          <div className="dbw-choices" role="radiogroup" aria-label="What to add">
            {KINDS.map((k) => (
              <button key={k} type="button" role="radio" aria-checked={kind === k} className="dbw-choice"
                onClick={() => pickKind(k)} onDoubleClick={() => { pickKind(k); go(2) }}>
                <strong>{KIND[k].title}</strong>
                <span>{KIND[k].blurb}</span>
              </button>
            ))}
          </div>
          <div className="dbw-actions">
            <Button variant="primary" disabled={!kind} onClick={() => go(2)}>Next</Button>
          </div>
        </section>
      )}

      {step === 2 && kind && (
        <section aria-labelledby="add-h2">
          <h2 className="dbw-step__title" id="add-h2" ref={heading} tabIndex={-1}>{KIND[kind].title}: fill it in or upload a file</h2>
          <div className="dbw-choices" role="radiogroup" aria-label="How">
            <button type="button" role="radio" aria-checked={way === 'form'} className="dbw-choice" onClick={() => { setWay('form'); setResult(null) }}>
              <strong>Fill it in here</strong><span>A guided form. Pick what already exists, type the rest.</span>
            </button>
            <button type="button" role="radio" aria-checked={way === 'file'} className="dbw-choice" onClick={() => { setWay('file'); setResult(null) }}>
              <strong>Upload a file</strong><span>Fill the Excel template on your computer, then upload it.</span>
            </button>
          </div>

          {way === 'form' ? (
            <div className="dbw-add-form">
              {kind === 'process' && <ProcessFields f={forms.process} set={edit('process')} o={o} states={states.data} />}
              {kind === 'bom' && <BomFields f={forms.bom} set={edit('bom')} o={o} />}
              {kind === 'grid' && <GridFields f={forms.grid} set={edit('grid')} o={o} states={states.data} />}
              <div className="cluster dbw-add-form__foot">
                <span className="hint">Your entries are kept in this browser tab until you send them.</span>
                <ConfirmButton size="sm" label="Clear the form" question="Clear everything in this form?" yes="Clear" danger onYes={() => resetForm(kind)} />
              </div>
            </div>
          ) : (
            <Card className="dbw-file">
              <ol>
                <li><a href={api.templateUrl(kind)} download>Download the blank Excel template</a> for {KIND[kind].title.toLowerCase()}. Columns marked * are needed; row 2 explains each column.</li>
                <li>Fill it in. Every value needs a source that is in the database{kind === 'process' ? ' or on the sources sheet' : ''}.</li>
                <li>
                  <label className="field__label" htmlFor="add-file">Choose the filled file (.xlsx, or .json in the same shape)</label>
                  <input id="add-file" className="dbw-file__input" type="file" accept=".xlsx,.xlsm,.json" aria-describedby="add-file-h"
                    onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null) }} />
                  <span className="hint" id="add-file-h">{file ? `${file.name}, ${fileSize(file.size)} (up to ${fmtInt(o.max_upload_bytes / 1e6)} MB)` : `Up to ${fmtInt(o.max_upload_bytes / 1e6)} MB.`}</span>
                </li>
              </ol>
            </Card>
          )}

          <div className="dbw-actions dbw-actions--stick">
            <Button onClick={() => go(1)}>Back</Button>
            <Button variant="primary" disabled={(way === 'file' && !file) || !!blocked} title={blocked ?? undefined} onClick={runCheck}>Check it</Button>
            <span className="hint">Checking saves nothing.</span>
          </div>
        </section>
      )}

      {step === 3 && kind && (
        <section aria-labelledby="add-h3" aria-busy={busy}>
          <h2 className="dbw-step__title" id="add-h3" ref={heading} tabIndex={-1}>Check and send</h2>
          {busy && !result && <Loading label="Running the checks" note="This takes a few seconds." />}
          {error && <ErrorNote error={error} {...(way === 'file' ? fileError(error, kind, o.max_upload_bytes) ?? {} : {})} />}
          {stale && (
            <Msg tone="danger" title={`Saved as submission #${stale.id}, but the checks no longer pass.`}>
              Something changed in the database after you checked it, so it cannot be reviewed as it is. Fix what the
              checks below found and send it again. <Link to={`/db/pending?open=${stale.id}`}>See it in Submissions</Link>
            </Msg>
          )}
          {result && (
            <div className="dbw-result">
              <CheckList checks={result.checks} />
              <Card className="dbw-score" title="Data-quality score" level={3} flat>
                {result.dq_proposed != null
                  ? <p><strong className="dbw-score__value">{fmtNum(result.dq_proposed, 1)}</strong> proposed, the average of the data-quality scores (1 best, 5 worst). The reviewer confirms it.</p>
                  : result.passed
                    ? <p>The reviewer gives the score when approving: {kind === 'process' ? 'no scores were given' : 'this kind of data carries no data-quality scores'}.</p>
                    : <p>Proposed once every check passes.</p>}
                <p className="hint">Will be recorded as submitted by {result.submitter || recordedAs(user)}.</p>
              </Card>
            </div>
          )}
          <div className="dbw-actions dbw-actions--stick">
            <Button onClick={() => go(2)}>{result && !result.passed ? 'Back to fix it' : 'Back'}</Button>
            <Button onClick={runCheck} disabled={busy || !!blocked} title={blocked ?? undefined}>Check again</Button>
            <Button variant="primary" onClick={submit} busy={busy && !!result} disabled={!result?.passed || !!blocked} title={blocked ?? undefined}>Send for review</Button>
            {result && !result.passed && <span className="hint">Fix what the checks found, then check again.</span>}
          </div>
        </section>
      )}
    </PageShell>
  )
}
