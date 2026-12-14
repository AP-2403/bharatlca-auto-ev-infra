// Database home: a short introduction and how to find your way around. The tables themselves are in the side bar,
// so they are not repeated here.
import { Link, useOutletContext } from 'react-router-dom'
import { api } from '../api/client'
import { Art, PageShell, type ArtName } from '../components'
import carDark from '../assets/art/car-bev-dark.webp'
import carLight from '../assets/art/car-bev-light.webp'
import { useLoad } from '../hooks'
import { fmtInt } from '../lib/format'
import type { DbOutlet } from './shared'

type Step = { title: string; body: string; to: string; link: string; art: ArtName; tone: string }

const STEPS: Step[] = [
  {
    title: 'Open a table',
    body: 'Pick one in the side bar. Sort, filter or search it, and click a row to see the whole record.',
    to: '/db/t/process', link: 'Start with process', tone: 'a',
    art: 'data-table',
  },
  {
    title: 'Search everything',
    body: 'Use the search box, or press / on a keyboard. Every table at once, small spelling mistakes forgiven.',
    to: '/db/search', link: 'Open search', tone: 'b',
    art: 'note-search',
  },
  {
    title: 'Follow a number to its source',
    body: 'Each value keeps its document, page, quoted text and the person who approved it.',
    to: '/db/t/provenance', link: 'See provenance', tone: 'c',
    art: 'data-linked',
  },
  {
    title: 'Ask your own question',
    body: 'Write a read-only SQL query or start from an example, then chart or download the result.',
    to: '/db/query', link: 'Open Query', tone: 'd',
    art: 'data-console',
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
              <Art name={s.art} className="db-step-art" />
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
      <path className="flow" d="M70 62 C 150 62, 120 130, 190 130 S 230 192, 262 192" />
      <path className="flow f2" d="M70 62 C 150 62, 120 130, 190 130 S 230 192, 262 192" />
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
      <g transform="translate(228 162)"><g className="node n4 pic">
        <image className="pic__light" href={carLight} width="124" height="58" />
        <image className="pic__dark" href={carDark} width="124" height="58" />
      </g></g>
      <path className="dash" d="M244 118 C 262 100, 272 86, 278 76" />
    </svg>
  )
}
