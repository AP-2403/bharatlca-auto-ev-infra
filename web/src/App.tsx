import { useEffect, useState } from 'react'
import { BrowserRouter, NavLink, Route, Routes } from 'react-router-dom'
import { api, type QualitySummary } from './api/client'
import './App.css'
import './viz.css'
import About from './pages/About'
import Assess from './pages/Assess'
import Battery from './pages/Battery'
import Compare from './pages/Compare'
import Contribute from './pages/Contribute'
import Provenance from './pages/Provenance'
import Quality from './pages/Quality'
import Review from './pages/Review'
import Scenarios from './pages/Scenarios'
import StateMap from './pages/StateMap'

const BUILT: Record<string, () => React.JSX.Element> = { '/': Assess, '/compare': Compare, '/quality': Quality, '/scenarios': Scenarios, '/map': StateMap, '/battery': Battery, '/contribute': Contribute, '/provenance': Provenance, '/review': Review, '/about': About }

// The six views named in Round 1 PDF §3, plus the supporting pages (IMPLEMENTATION_PLAN.md §6).
const VIEWS = [
  { path: '/', label: 'Assess', blurb: 'Build or pick a vehicle; stage breakdown and hotspot Sankey.' },
  { path: '/compare', label: 'Compare', blurb: 'Technologies, materials or components side by side, with P(A<B) and break-even km.' },
  { path: '/battery', label: 'Battery', blurb: 'CS-B: battery pack per kWh, chemistry × cell origin × end of life (a Compare view for components).' },
  { path: '/scenarios', label: 'Scenarios', blurb: 'State, purchase year, grid scenario, charging time, recycled content, fuel pathways.' },
  { path: '/map', label: 'State map', blurb: 'State × year comparison maps.' },
  { path: '/quality', label: 'Data quality', blurb: 'Pedigree scores, proxy share, synthetic badges and the top data gaps (Eq. 2).' },
  { path: '/contribute', label: 'Contribute', blurb: 'Upload a filled template → checks → data-quality score → approval → next release.' },
] as const

const SUPPORT = [
  { path: '/provenance', label: 'Provenance', blurb: 'Trace any value to its source page and approver.' },
  { path: '/review', label: 'Review queue', blurb: 'N3 AI extractions awaiting human approval.' },
  { path: '/about', label: 'About', blurb: 'Limitations, disclosures, release version and DOI.' },
] as const

function Placeholder({ label, blurb }: { label: string; blurb: string }) {
  return (
    <section>
      <h1>{label}</h1>
      <p>{blurb}</p>
      <p className="muted">Not built yet: see IMPLEMENTATION_PLAN.md §7 for the day this view lands.</p>
    </section>
  )
}

function StatusBar() {
  const [q, setQ] = useState<QualitySummary | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    api.qualitySummary().then(setQ).catch((e: Error) => setErr(e.message))
  }, [])
  if (err) return <div className="status bad">API unreachable: {err}</div>
  if (!q) return <div className="status">Connecting…</div>
  return (
    <div className="status">
      {q.n_processes} processes · {q.n_exchanges} exchanges
      {q.synthetic_count ? <span className="badge synthetic">{q.synthetic_count} synthetic</span> : null}
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <header className="topbar">
        <strong>BharatLCA-Auto</strong>
        <nav>
          {[...VIEWS, ...SUPPORT].map((v) => (
            <NavLink key={v.path} to={v.path} end={v.path === '/'}>
              {v.label}
            </NavLink>
          ))}
        </nav>
        <StatusBar />
      </header>
      <main>
        <Routes>
          {[...VIEWS, ...SUPPORT].map((v) => (
            <Route key={v.path} path={v.path} element={BUILT[v.path] ? (() => { const P = BUILT[v.path]; return <P /> })() : <Placeholder label={v.label} blurb={v.blurb} />} />
          ))}
        </Routes>
      </main>
    </BrowserRouter>
  )
}
