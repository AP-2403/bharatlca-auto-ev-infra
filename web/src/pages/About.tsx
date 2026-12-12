// About (/tools/about): the release, the downloads, the limits and disclosures the brief asks for, and every data
// source in use. A content page: one column at reading width.
import { api } from '../api/client'
import { Badge, Card, DataTable, ErrorNote, Loading, PageShell } from '../components'
import { useLoad } from '../hooks'
import { fmtDate, MISSING } from '../lib/format'
import { RefLine } from '../tools/parts'

const TIER = ['', 'Official Indian', 'Indian disclosure or literature', 'International stand-in']

// The brief's limitations and disclosures (§8), word for word in meaning.
const LIMITS = [
  'The prototype covers a defined scope, not a national inventory.',
  'CEA publishes no official state or hourly factors, so state factors are derived from public station and exchange data, and time-of-day profiles are national.',
  'Some processes use flagged stand-ins from international data.',
  'Impacts other than climate are not regionalised.',
  'Results support decisions; they are not certification.',
]
const TOOLS = 'Brightway, SALib, PostgreSQL, FastAPI, React, ECharts, openLCA, and the Google Gemini API (free tier)'

const DOWNLOADS: { href: string; name: string; what: string }[] = [
  { href: api.url('/export/openlca'), name: 'Database for openLCA 2.x', what: 'JSON-LD zip. In openLCA: File, Import, Linked Data.' },
  { href: api.url('/files/methodology.md'), name: 'Methodology', what: 'How every number is calculated.' },
  { href: api.url('/files/validation_report.md'), name: 'Validation report', what: 'Results checked against published studies.' },
  { href: api.url('/files/data_collection_framework.md'), name: 'Data-collection framework', what: 'How new data is added and checked.' },
  { href: api.url('/files/scalability_roadmap.md'), name: 'Scalability roadmap', what: 'From this prototype to a national database.' },
  { href: api.url('/files/cafe_cross_check.md'), name: 'CAFE III cross-check', what: 'Use-phase figures against the fuel-economy rules.' },
  { href: api.url('/files/cs_c_body_materials.md'), name: 'Lighter body materials', what: 'Case study on steel, aluminium and composites.' },
  { href: api.url('/files/cs_e3w.md'), name: 'Electric three-wheeler', what: 'Case study against a CNG auto-rickshaw.' },
  { href: api.url('/files/n5_io_closure.md'), name: 'Closing the supply chain', what: 'Purchases a process inventory leaves out, from prices.' },
  { href: api.url('/files/ef31_indicators.md'), name: 'Impacts beyond climate', what: 'Particulate matter, acidification, water, minerals.' },
  { href: api.url('/files/assumptions_register.md'), name: 'Assumptions register', what: 'Every assumption, numbered (Markdown).' },
  { href: api.url('/files/assumptions_register.csv'), name: 'Assumptions register (CSV)', what: 'The same, as a spreadsheet.' },
  { href: api.templateUrl('process'), name: 'Blank template: process data', what: 'To add an industrial process.' },
  { href: api.templateUrl('bom'), name: 'Blank template: vehicle and bill of materials', what: 'To add a vehicle.' },
  { href: api.templateUrl('grid'), name: 'Blank template: grid layer', what: 'To add electricity data.' },
]

export default function About() {
  const rel = useLoad('release', (signal) => api.release_(signal))
  const src = useLoad('sources', (signal) => api.sources(signal))
  const used = (src.data ?? []).filter((s) => s.status === 'loaded')

  return (
    <PageShell title="About" tabTitle="About" width="narrow"
      intro="BharatLCA-Auto: an open, India-specific life-cycle assessment database and tool for passenger cars. Team D4C, Green Auto India, Techfest 2026-27, IIT Bombay.">
      <div className="stack">
        <Card title="Release">
          {rel.error ? <ErrorNote error={rel.error} onRetry={rel.reload} /> : !rel.data ? <Loading /> : (
            <dl className="calc-facts">
              <dt>Version</dt><dd>{rel.data.version}</dd>
              <dt>DOI</dt><dd>{rel.data.doi ? <a className="link hit-pad" href={`https://doi.org/${rel.data.doi}`} target="_blank" rel="noreferrer">{rel.data.doi}</a> : 'Assigned at the v1.0 release'}</dd>
              <dt>Code version</dt><dd className="calc-hash">{rel.data.git_sha || MISSING}</dd>
              <dt>Data fingerprint</dt><dd className="calc-hash">{rel.data.data_hash || MISSING}</dd>
              {rel.data.created_at && <><dt>Date</dt><dd>{fmtDate(rel.data.created_at)}</dd></>}
            </dl>
          )}
        </Card>

        <Card title="Downloads">
          <ul className="calc-list">
            {DOWNLOADS.map((d) => (
              <li key={d.href}><a className="link hit-pad" href={d.href} download>{d.name}</a><span className="text-muted">{d.what}</span></li>
            ))}
          </ul>
        </Card>

        <Card title="Limitations">
          <ul className="calc-bullets">{LIMITS.map((l) => <li key={l}>{l}</li>)}</ul>
        </Card>

        <Card title="Disclosures">
          <ul className="calc-bullets">
            <li>All tools are free or open-source: {TOOLS}.</li>
            <li>Public datasets are listed below, each attributed.</li>
            <li>AI tools: the Google Gemini API (free tier) reads tables in company reports for the extraction module; every value it returns is checked and approved by a person before use. Anthropic’s Claude was used to help draft the documents and code; everything AI produced is reviewed by the team.</li>
            <li>Synthetic data is labelled <Badge tone="warning">Synthetic data</Badge> wherever it appears.</li>
          </ul>
          <RefLine>brief §8, limitations and disclosures</RefLine>
        </Card>

        <Card title="Data sources" intro={src.data ? `${used.length} in use.` : undefined}>
          {src.error ? <ErrorNote error={src.error} onRetry={src.reload} /> : (
            <DataTable caption="Data sources in use" plain loading={src.loading} rows={src.data ? used : null} rowKey={(s) => s.id}
              empty="No sources are in use yet." columns={[
                { key: 't', header: 'Source', rowHeader: true, render: (s) => (s.url ? <a className="link" href={s.url} target="_blank" rel="noreferrer">{s.title}</a> : s.title) },
                { key: 'p', header: 'Publisher', render: (s) => s.publisher ?? MISSING },
                { key: 'l', header: 'Layer', render: (s) => s.layer ?? MISSING },
                { key: 'tier', header: 'Kind', render: (s) => TIER[s.tier] ?? MISSING },
                { key: 'lic', header: 'Licence', render: (s) => s.licence },
              ]} />
          )}
        </Card>
      </div>
    </PageShell>
  )
}
