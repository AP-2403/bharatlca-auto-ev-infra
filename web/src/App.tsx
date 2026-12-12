import { lazy, Suspense, useEffect, useState } from 'react'
import { BrowserRouter, Navigate, NavLink, Outlet, Route, Routes } from 'react-router-dom'
import { api, type QualitySummary } from './api/client'
import './App.css'
import './viz.css'
import { AuthProvider, RequireAuth, useAuth } from './auth/AuthContext'
import Login from './auth/Login'
import UserMenu from './auth/UserMenu'
import LoadBoundary from './docs/LoadBoundary'
import { loadOnce } from './docs/loadOnce'
import DbActivity from './db/DbActivity'
import DbAdd from './db/DbAdd'
import DbHome from './db/DbHome'
import DbLayout from './db/DbLayout'
import DbPending from './db/DbPending'
import DbQuery from './db/DbQuery'
import DbRecord from './db/DbRecord'
import DbSchema from './db/DbSchema'
import DbSearch from './db/DbSearch'
import DbTable from './db/DbTable'
import DbVisualize from './db/DbVisualize'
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
import Landing from './site/Landing'

/** Public documentation (/docs): its own chunk with the Markdown, marked and DOMPurify, loaded on first visit. */
// A chunk that fails to load (a tab from before a new deploy) reloads the page once, then shows a message (A-DOCS-08).
const DocsApp = lazy(() => loadOnce(() => import('./docs/DocsApp'), 'bharatlca-docs-reload'))

const BUILT: Record<string, () => React.JSX.Element> = { '/tools': Assess, '/tools/compare': Compare, '/tools/quality': Quality, '/tools/scenarios': Scenarios, '/tools/map': StateMap, '/tools/battery': Battery, '/tools/contribute': Contribute, '/tools/provenance': Provenance, '/tools/review': Review, '/tools/about': About }

// The six views named in Round 1 PDF §3, plus the supporting pages (IMPLEMENTATION_PLAN.md §6).
const VIEWS = [
  { path: '/tools', label: 'Assess', blurb: 'Build or pick a vehicle; stage breakdown and hotspot Sankey.' },
  { path: '/tools/compare', label: 'Compare', blurb: 'Technologies, materials or components side by side, with P(A<B) and break-even km.' },
  { path: '/tools/battery', label: 'Battery', blurb: 'CS-B: battery pack per kWh, chemistry × cell origin × end of life (a Compare view for components).' },
  { path: '/tools/scenarios', label: 'Scenarios', blurb: 'State, purchase year, grid scenario, charging time, recycled content, fuel pathways.' },
  { path: '/tools/map', label: 'State map', blurb: 'State × year comparison maps.' },
  { path: '/tools/quality', label: 'Data quality', blurb: 'Pedigree scores, proxy share, synthetic badges and the top data gaps (Eq. 2).' },
  { path: '/tools/contribute', label: 'Contribute', blurb: 'Upload a filled template → checks → data-quality score → approval → next release.', admin: true },
] as const

const SUPPORT = [
  { path: '/tools/provenance', label: 'Provenance', blurb: 'Trace any value to its source page and approver.' },
  { path: '/tools/review', label: 'Review queue', blurb: 'N3 AI extractions awaiting human approval.', admin: true },
  { path: '/tools/about', label: 'About', blurb: 'Limitations, disclosures, release version and DOI.' },
] as const

type Page = { path: string; label: string; blurb: string; admin?: boolean }
const PAGES: readonly Page[] = [...VIEWS, ...SUPPORT]

const OLD_PATHS = ['compare', 'battery', 'scenarios', 'map', 'quality', 'contribute', 'provenance', 'review', 'about']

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

/** The calculator pages share this frame; the database app (/db) has its own (db/DbLayout.tsx). */
function Dashboard() {
  const { user } = useAuth()
  const admin = user?.role === 'admin'
  return (
    <>
      <header className="topbar">
        <NavLink to="/" className="home"><strong>BharatLCA</strong></NavLink>
        <nav>
          {PAGES.filter((v) => admin || !v.admin).map((v) => (
            <NavLink key={v.path} to={v.path} end={v.path === '/tools'}>
              {v.label}
            </NavLink>
          ))}
          <NavLink to="/db">Database</NavLink>
          <NavLink to="/docs">Docs</NavLink>
        </nav>
        <StatusBar />
        <UserMenu />
      </header>
      <main>
        <Outlet />
      </main>
    </>
  )
}

function page(v: Page) {
  const P = BUILT[v.path]
  const body = P ? <P /> : <Placeholder label={v.label} blurb={v.blurb} />
  return v.admin ? <RequireAuth role="admin">{body}</RequireAuth> : body
}

/** Landing (public) → /login → /db (database home) and /tools (calculator). Reading needs a sign-in, a guest one
 *  is enough; pages that change data need an admin (the API enforces the same rule, api/auth.py). */
export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<Login />} />
          {/* documentation is public, like the landing page */}
          <Route path="/docs/*" element={<LoadBoundary what="documentation"><Suspense fallback={null}><DocsApp /></Suspense></LoadBoundary>} />
          <Route path="/db" element={<RequireAuth><DbLayout /></RequireAuth>}>
            <Route index element={<DbHome />} />
            <Route path="search" element={<DbSearch />} />
            <Route path="activity" element={<DbActivity />} />
            <Route path="query" element={<DbQuery />} />
            <Route path="visualize" element={<DbVisualize />} />
            <Route path="schema" element={<DbSchema />} />
            {/* screens that change data: admins only (the API enforces the same, api/auth.py) */}
            <Route path="add" element={<RequireAuth role="admin"><DbAdd /></RequireAuth>} />
            <Route path="pending" element={<RequireAuth role="admin"><DbPending /></RequireAuth>} />
            <Route path="t/:table" element={<DbTable />} />
            <Route path="t/:table/*" element={<DbRecord />} />
          </Route>
          {/* addresses from before the calculator moved under /tools */}
          {OLD_PATHS.map((p) => <Route key={p} path={`/${p}`} element={<Navigate to={`/tools/${p}`} replace />} />)}
          <Route element={<RequireAuth><Dashboard /></RequireAuth>}>
            {PAGES.map((v) => <Route key={v.path} path={v.path} element={page(v)} />)}
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  )
}
