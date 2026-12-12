// Add data (admins only): pick what to add, fill it in here or upload a filled template, check it without saving,
// then send it for review. The same five steps as the Excel route (Round 1 PDF §5, ingestion/contribute.py); the
// person recorded is the signed-in admin (A-C-03). A filled form is sent as the JSON payload it was checked as
// (/contribute/json, up to 2 MB); an uploaded file is sent as the same file (/contribute, up to 5 MB), so a file that
// passed its check is never refused for size when it is sent (A-C-04).
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Schemas, type TemplateKind } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { recordedAs } from '../auth/recordedAs'
import { BomFields, GridFields, ProcessFields } from './add/forms'
import { emptyBom, emptyGrid, emptyProcess, payloadOf, type BomForm, type GridForm, type ProcessForm } from './add/payload'
import { fileError, KIND } from './add/labels'
import { CheckList } from './add/ui'
import { ErrorNote, Spinner, useLoad, useTitle } from './shared'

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

const STEP_NAMES = ['What to add', 'Fill in or upload', 'Check and send']

export default function DbAdd() {
  useTitle('Add data')
  const { user } = useAuth()
  const options = useLoad('contribute-options', api.contributeOptions)
  const states = useLoad('states', api.states)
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

  // a new step takes the keyboard focus to its heading, so the change is announced and Tab starts there
  useEffect(() => { heading.current?.focus() }, [step, sent])

  const go = (s: 1 | 2 | 3) => { setError(null); setStep(s) }
  const edit = <K extends TemplateKind>(k: K) => (p: Partial<Forms[K]>) => { setResult(null); setForm(k, { ...forms[k], ...p }) }

  const runCheck = () => {
    if (!kind) return
    setBusy(true)
    setError(null)
    setResult(null)
    setStale(null)
    setStep(3)
    const call = way === 'file' && file ? api.contributeCheckFile(kind, file) : api.contributeCheck(kind, payloadOf(kind, forms))
    call.then(setResult).catch((e: Error) => setError(e)).finally(() => setBusy(false))
  }
  const submit = () => {
    if (!kind || !result?.passed) return
    setBusy(true)
    setError(null)
    setStale(null)
    // a form: exactly the payload that was checked; a file: the same file, read again the same way on the server
    const call = way === 'file' && file ? api.contribute(kind, file) : api.contributeJson(kind, result.payload)
    call.then((s) => {
      // the server runs every check again when it saves; if one fails now, say so instead of "Sent for review"
      if (s.status === 'checks_failed') {
        setResult({ ...result, passed: false, dq_proposed: null, checks: s.checks?.length ? s.checks : result.checks })
        setStale(s)
        return
      }
      setSent(s)
      if (way === 'form') resetForm(kind)
    }).catch((e: Error) => setError(e)).finally(() => setBusy(false))
  }
  const startOver = () => { setSent(null); setStale(null); setResult(null); setFile(null); setKind(null); setStep(1) }
  // a file chosen for one kind is not kept for another (it would be checked as the wrong template)
  const pickKind = (k: TemplateKind) => { if (k !== kind) setFile(null); setKind(k); setResult(null); setStale(null) }

  const loadError = options.error ?? states.error
  if (loadError) return <div className="db-page"><ErrorNote error={loadError} /></div>
  if (!options.data || !states.data) return <Spinner label="Opening the form" />
  const o = options.data

  if (sent) {
    return (
      <div className="db-page db-add">
        <div className="db-add-done" role="status">
          <span className="db-add-done-mark" aria-hidden="true">✓</span>
          <h1 ref={heading} tabIndex={-1}>Sent for review</h1>
          <p>{KIND[sent.kind as TemplateKind]?.title ?? sent.kind} is saved as submission <strong>#{sent.id}</strong>, recorded as {sent.submitter}.
            Another admin now reviews it; once approved, it goes out with the next release.</p>
          <div className="db-add-actions">
            <Link className="db-btn primary" to={`/db/pending?open=${sent.id}`}>See it in Pending changes</Link>
            <button type="button" className="db-btn" onClick={startOver}>Add something else</button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="db-page db-add">
      <div className="db-head">
        <div>
          <h1>Add data</h1>
          <p className="db-sub">Add a dataset in three short steps. Nothing is saved until you send it, and another admin approves it before it is published.</p>
        </div>
      </div>

      <ol className="db-wiz" aria-label="Steps">
        {STEP_NAMES.map((name, i) => (
          <li key={name} className={step === i + 1 ? 'now' : step > i + 1 ? 'done' : ''} aria-current={step === i + 1 ? 'step' : undefined}>
            <span className="n" aria-hidden="true">{step > i + 1 ? '✓' : i + 1}</span>{name}
          </li>
        ))}
      </ol>

      {step === 1 && (
        <section aria-labelledby="add-h1">
          <h2 id="add-h1" ref={heading} tabIndex={-1}>What would you like to add?</h2>
          <div className="db-add-kinds" role="radiogroup" aria-label="What to add">
            {KINDS.map((k) => (
              <button key={k} type="button" role="radio" aria-checked={kind === k} className={`db-add-kind${kind === k ? ' on' : ''}`}
                onClick={() => pickKind(k)} onDoubleClick={() => { pickKind(k); go(2) }}>
                <strong>{KIND[k].title}</strong>
                <span>{KIND[k].blurb}</span>
              </button>
            ))}
          </div>
          <div className="db-add-actions">
            <button type="button" className="db-btn primary" disabled={!kind} onClick={() => go(2)}>Next</button>
          </div>
        </section>
      )}

      {step === 2 && kind && (
        <section aria-labelledby="add-h2">
          <h2 id="add-h2" ref={heading} tabIndex={-1}>{KIND[kind].title}: fill it in or upload a file</h2>
          <div className="db-add-ways" role="radiogroup" aria-label="How">
            <button type="button" role="radio" aria-checked={way === 'form'} className={`db-add-way${way === 'form' ? ' on' : ''}`} onClick={() => { setWay('form'); setResult(null) }}>
              <strong>Fill it in here</strong><span>A guided form. Pick what already exists, type the rest.</span>
            </button>
            <button type="button" role="radio" aria-checked={way === 'file'} className={`db-add-way${way === 'file' ? ' on' : ''}`} onClick={() => { setWay('file'); setResult(null) }}>
              <strong>Upload a file</strong><span>Fill the Excel template on your computer, then upload it.</span>
            </button>
          </div>

          {way === 'form' ? (
            <div className="db-add-form">
              {kind === 'process' && <ProcessFields f={forms.process} set={edit('process')} o={o} states={states.data} />}
              {kind === 'bom' && <BomFields f={forms.bom} set={edit('bom')} o={o} />}
              {kind === 'grid' && <GridFields f={forms.grid} set={edit('grid')} o={o} states={states.data} />}
              <p className="db-hint">Your entries are kept in this browser tab until you send them.{' '}
                <button type="button" className="db-link" onClick={() => { if (window.confirm('Clear everything in this form?')) resetForm(kind) }}>Clear the form</button></p>
            </div>
          ) : (
            <div className="db-add-file db-panel">
              <ol>
                <li><a href={api.templateUrl(kind)} download>Download the blank Excel template</a> for {KIND[kind].title.toLowerCase()}. Columns marked * are needed; row 2 explains each column.</li>
                <li>Fill it in. Every value needs a source that is in the database{kind === 'process' ? ' or on the sources sheet' : ''}.</li>
                <li>
                  <label htmlFor="add-file">Choose the filled file (.xlsx, or .json in the same shape)</label>
                  <input id="add-file" type="file" accept=".xlsx,.xlsm,.json" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null) }} />
                  {file && <span className="db-hint">{file.name}, {(file.size / 1024).toFixed(0)} KB (up to {Math.round(o.max_upload_bytes / 1e6)} MB)</span>}
                </li>
              </ol>
            </div>
          )}

          <div className="db-add-actions">
            <button type="button" className="db-btn" onClick={() => go(1)}>Back</button>
            <button type="button" className="db-btn primary" disabled={way === 'file' && !file} onClick={runCheck}>Check it</button>
            <span className="db-hint">Checking saves nothing.</span>
          </div>
        </section>
      )}

      {step === 3 && kind && (
        <section aria-labelledby="add-h3" aria-busy={busy}>
          <h2 id="add-h3" ref={heading} tabIndex={-1}>Check and send</h2>
          {busy && !result && <Spinner label="Running the checks" />}
          {error && <ErrorNote error={error} {...(way === 'file' ? fileError(error, kind, o.max_upload_bytes) ?? {} : {})} />}
          {stale && (
            <div className="db-note bad" role="alert">
              <strong>Saved as submission #{stale.id}, but the checks no longer pass.</strong>
              <span>Something changed in the database after you checked it, so it cannot be reviewed as it is. Fix what the
                checks below found and send it again. <Link to={`/db/pending?open=${stale.id}`}>See it in Pending changes</Link></span>
            </div>
          )}
          {result && (
            <div className="db-add-result">
              <CheckList checks={result.checks} />
              <div className="db-panel db-add-score">
                <h3>Data-quality score</h3>
                {result.dq_proposed != null
                  ? <p><strong className="db-big">{result.dq_proposed.toFixed(1)}</strong> proposed, the average of the data-quality scores (1 best, 5 worst). The reviewer confirms it.</p>
                  : result.passed
                    ? <p>The reviewer gives the score when approving: {kind === 'process' ? 'no scores were given' : 'this kind of data carries no data-quality scores'}.</p>
                    : <p>Proposed once every check passes.</p>}
                <p className="db-hint">Will be recorded as submitted by {result.submitter || recordedAs(user)}.</p>
              </div>
            </div>
          )}
          <div className="db-add-actions">
            <button type="button" className="db-btn" onClick={() => go(2)} disabled={busy}>{result && !result.passed ? 'Back to fix it' : 'Back'}</button>
            <button type="button" className="db-btn" onClick={runCheck} disabled={busy}>Check again</button>
            <button type="button" className="db-btn primary" onClick={submit} disabled={busy || !result?.passed}>Send for review</button>
            {result && !result.passed && <span className="db-hint">Fix what the checks found, then check again.</span>}
          </div>
        </section>
      )}
    </div>
  )
}
