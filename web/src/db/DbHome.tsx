// Database home: a short introduction and how to find your way around. The tables themselves are in the side bar,
// so they are not repeated here.
import { Link, useOutletContext } from 'react-router-dom'
import { api } from '../api/client'
import { PageShell } from '../components'
import { useLoad } from '../hooks'
import { fmtInt } from '../lib/format'
import type { DbOutlet } from './shared'

type Step = { title: string; body: string; to: string; link: string; icon: string; tone: string }

// icons: 24px line drawings, one path each
const STEPS: Step[] = [
  {
    title: 'Open a table',
    body: 'Pick one in the side bar. Sort, filter or search it, and click a row to see the whole record.',
    to: '/db/t/process', link: 'Start with process', tone: 'a',
    icon: 'M4 5h16v14H4zM4 10h16M4 15h16M10 5v14',
  },
  {
    title: 'Search everything',
    body: 'Use the search box, or press / on a keyboard. Every table at once, small spelling mistakes forgiven.',
    to: '/db/search', link: 'Open search', tone: 'b',
    icon: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM16.5 16.5 21 21',
  },
  {
    title: 'Follow a number to its source',
    body: 'Each value keeps its document, page, quoted text and the person who approved it.',
    to: '/db/t/provenance', link: 'See provenance', tone: 'c',
    icon: 'M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h4',
  },
  {
    title: 'Ask your own question',
    body: 'Write a read-only SQL query or start from an example, then chart or download the result.',
    to: '/db/query', link: 'Open Query', tone: 'd',
    icon: 'm8 8-4 4 4 4m8-8 4 4-4 4m-5 3 2-14',
  },
]

export default function DbHome() {
  const { tables } = useOutletContext<DbOutlet>()
  const release = useLoad('release', (signal) => api.release_(signal))
  const r = release.data
  const records = tables.reduce((a, t) => a + t.rows, 0)
  const count = (name: string) => tables.find((t) => t.name === name)?.rows
  const sources = count('source')
  return (
    // the same page head as every page (PageShell); the welcome card below it keeps the database's own look
    <PageShell title="Overview" tabTitle="Database" align="start" className="db-intro">
      <section className="db-hero" aria-labelledby="db-hero-title">
        <div className="db-hero-text">
          <span className="db-kicker">Open data · read-only</span>
          <h2 className="db-hero-title" id="db-hero-title">Welcome to the <em>BharatLCA</em> database</h2>
          <p className="db-lead">
            The materials, energy and emissions behind cars and batteries in India, with every value traced to a public
            source and checked by a person.
          </p>
          <div className="db-hero-facts">
            <span><strong>{fmtInt(records)}</strong> records</span>
            {sources !== undefined && <span><strong>{fmtInt(sources)}</strong> sources</span>}
            {r && r.version !== 'unreleased' && (
              <span>Release <strong>{r.version}</strong>{r.doi && <> · <a href={`https://doi.org/${r.doi}`} target="_blank" rel="noreferrer">cite the DOI</a></>}</span>
            )}
          </div>
        </div>
        <TraceArt />
      </section>

      <h2 className="db-intro-h">How to use it</h2>
      <ol className="db-steps">
        {STEPS.map((s, i) => (
          <li key={s.title} className={`tone-${s.tone}`} style={{ '--i': i } as React.CSSProperties}>
            <Link to={s.to}>
              <span className="db-step-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="22" height="22"><path d={s.icon} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
              </span>
              <span className="db-step-n" aria-hidden="true">{i + 1}</span>
              <h3>{s.title}</h3>
              <p>{s.body}</p>
              <span className="db-step-go">{s.link} <span aria-hidden="true">→</span></span>
            </Link>
          </li>
        ))}
      </ol>

      <p className="db-intro-foot">
        <span>More to explore:</span>
        <Link to="/db/visualize" className="chip">Charts</Link>
        <Link to="/db/schema" className="chip">How tables connect</Link>
        <Link to="/db/activity" className="chip">Data changes</Link>
      </p>
    </PageShell>
  )
}

/** The idea of the database in one picture: a document, the value read from it, a person's check, and the vehicle
 *  that uses it, joined by a line that keeps flowing. Decoration: the text above says the same. */
function TraceArt() {
  return (
    <svg className="db-trace" viewBox="0 0 360 260" aria-hidden="true">
      <path className="flow" d="M70 62 C 150 62, 120 130, 190 130 S 250 205, 300 205" />
      <path className="flow f2" d="M70 62 C 150 62, 120 130, 190 130 S 250 205, 300 205" />
      <g transform="translate(18 26)"><g className="node n1">
        <rect width="104" height="72" rx="12" />
        <path className="ln" d="M16 22h52M16 34h70M16 46h40" />
        <rect className="hl" x="14" y="52" width="46" height="9" rx="3" />
        <text x="16" y="15">Page 52</text>
      </g></g>
      <g transform="translate(140 98)"><g className="node n2">
        <rect width="104" height="64" rx="12" />
        <text className="big" x="14" y="34">2,900</text>
        <text x="14" y="50">kg CO2 / t steel</text>
      </g></g>
      <g transform="translate(252 38)"><g className="node n3">
        <circle cx="26" cy="26" r="24" />
        <path className="tick" d="M15 27l8 8 14-16" />
      </g></g>
      <g transform="translate(246 170)"><g className="node n4">
        <rect width="96" height="62" rx="12" />
        <path className="car" d="M16 40h64M22 40l8-14h34l8 14M30 46a5 5 0 1 0 0 .1M66 46a5 5 0 1 0 0 .1" />
      </g></g>
      <path className="dash" d="M244 118 C 262 100, 272 86, 278 76" />
    </svg>
  )
}
