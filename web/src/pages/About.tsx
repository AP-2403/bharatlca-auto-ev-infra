import { useEffect, useState } from 'react'
import { api } from '../api/client'

type Rel = Awaited<ReturnType<typeof api.release_>>
type Src = Awaited<ReturnType<typeof api.sources>>[number]

const TIER = ['', 'Tier 1, official Indian', 'Tier 2, Indian disclosure or literature', 'Tier 3, international proxy']

// Round 1 PDF §8, Limitations and disclosures.
const LIMITS = [
  'The prototype covers a defined scope, not a national inventory.',
  'CEA publishes no official state or hourly factors, so state factors are derived from public station and exchange data, and time-of-day profiles are national.',
  'Some processes use flagged proxies.',
  'Non-GHG impacts are not regionalised.',
  'Results support decisions; they are not certification.',
]
const TOOLS = 'Brightway, SALib, PostgreSQL, FastAPI, React, ECharts, MapLibre, openLCA, and the Google Gemini API (free tier)'

export default function About() {
  const [rel, setRel] = useState<Rel | null>(null)
  const [src, setSrc] = useState<Src[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    api.release_().then(setRel).catch((e: Error) => setErr(e.message))
    api.sources().then(setSrc).catch((e: Error) => setErr(e.message))
  }, [])
  const used = (src ?? []).filter((s) => s.status === 'loaded')

  return (
    <section className="viz-root">
      <h1>About BharatLCA-Auto</h1>
      <p className="muted">An open, India-specific life-cycle assessment database and tool for passenger cars. Team D4C, Green Auto India, Techfest 2026-27, IIT Bombay.</p>
      {err && <p className="err">{err}</p>}

      <div className="card">
        <h2>Release</h2>
        {!rel ? <p className="muted">Loading…</p> : (
          <table className="data"><tbody>
            <tr><th className="txt">Version</th><td className="txt">{rel.version}</td></tr>
            <tr><th className="txt">DOI</th><td className="txt">{rel.doi ? <a href={`https://doi.org/${rel.doi}`} target="_blank" rel="noreferrer">{rel.doi}</a> : '– (assigned at the v1.0 release)'}</td></tr>
            <tr><th className="txt">Code commit</th><td className="txt src">{rel.git_sha || '–'}</td></tr>
            <tr><th className="txt">Data hash</th><td className="txt src">{rel.data_hash || '–'}</td></tr>
            {rel.created_at && <tr><th className="txt">Date</th><td className="txt">{new Date(rel.created_at).toLocaleDateString('en-IN')}</td></tr>}
          </tbody></table>
        )}
      </div>

      <div className="card">
        <h2>Downloads</h2>
        <ul>
          <li><a href={api.url('/export/openlca')}>Database for openLCA 2.x</a> (JSON-LD zip; import with File → Import → Linked Data)</li>
          <li><a href={api.url('/files/methodology.md')}>Methodology</a> · <a href={api.url('/files/validation_report.md')}>Validation report</a>
            {' · '}<a href={api.url('/files/data_collection_framework.md')}>Data-collection framework</a>
            {' · '}<a href={api.url('/files/scalability_roadmap.md')}>Scalability roadmap</a>
            {' · '}<a href={api.url('/files/cafe_cross_check.md')}>CAFE III cross-check</a>
            {' · '}<a href={api.url('/files/cs_c_body_materials.md')}>CS-C body materials</a>
            {' · '}<a href={api.url('/files/cs_e3w.md')}>e-3W vs CNG auto</a>
            {' · '}<a href={api.url('/files/n5_io_closure.md')}>N5 input-output closure</a>
            {' · '}<a href={api.url('/files/ef31_indicators.md')}>EF 3.1 indicators</a></li>
          <li>Assumptions register: <a href={api.url('/files/assumptions_register.md')}>Markdown</a> · <a href={api.url('/files/assumptions_register.csv')}>CSV</a></li>
          <li>Blank templates: <a href={api.templateUrl('process')}>process data</a> · <a href={api.templateUrl('bom')}>vehicle and bill of materials</a> · <a href={api.templateUrl('grid')}>grid layer</a></li>
        </ul>
      </div>

      <div className="card">
        <h2>Limitations</h2>
        <ul>{LIMITS.map((l) => <li key={l}>{l}</li>)}</ul>
      </div>

      <div className="card">
        <h2>Disclosures</h2>
        <ul>
          <li>All tools are free or open-source: {TOOLS}.</li>
          <li>Public datasets are listed below, each attributed.</li>
          <li>AI tools: the Google Gemini API (free tier) is used by the extraction module (N3); every value it returns is checked and approved by a person before use. Anthropic's Claude was used to assist in drafting the documents and code; all AI-produced content is reviewed by the team.</li>
          <li>Synthetic data is labelled <span className="badge synthetic">synthetic</span> wherever it appears.</li>
        </ul>
      </div>

      <div className="card">
        <h2>Data sources ({used.length} in use)</h2>
        {!src ? <p className="muted">Loading…</p> : (
          <table className="data">
            <thead><tr><th className="txt">Source</th><th className="txt">Publisher</th><th className="txt">Layer</th><th className="txt">Tier</th><th className="txt">Licence</th></tr></thead>
            <tbody>{used.map((s) => (
              <tr key={s.id}>
                <td>{s.url ? <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a> : s.title}</td>
                <td className="txt">{s.publisher}</td><td className="txt">{s.layer}</td><td className="txt">{TIER[s.tier]}</td><td className="txt src">{s.licence}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </section>
  )
}
