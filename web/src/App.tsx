// The app's shell: who is signed in, the routes, and what every move between pages does.
//   Landing (public) -> /login -> /db (database) and /tools (calculator); /docs is public; /settings for anyone
//   signed in. Reading needs a sign-in, a guest one is enough; adding data needs read & write access (editor or
//   admin); approving, publishing and the admin console need an admin (the API enforces the same, api/auth.py).
// What loads when: this file, the landing page, the sign-in page and the shared kit are the entry. Every other
// area (database, calculator, docs, settings) and each of their screens is its own chunk, downloaded on first
// visit (lib/loadOnce.ts); a chunk that fails to load reloads the page once, then shows a calm message
// (components/ErrorBoundary.tsx). An address that leads nowhere shows "not found" (never a silent redirect).
import { Suspense, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AuthProvider } from './auth/AuthContext'
import Login from './auth/Login'
import { RequireAuth } from './auth/RequireAuth'
import { AppTopBar, ErrorBoundary, Loading, NotFound, SkipLink } from './components'
import { MAIN_ID, useRouteEffects, useTitle } from './hooks'
import { lazyPage } from './lib/loadOnce'
import Landing from './site/Landing'
import { OLD_TOOL_PATHS, TOOL_PAGES } from './tools/toolPages'

// ---- areas and screens, each in its own chunk
const DocsApp = lazyPage('docs', () => import('./docs/DocsApp'))
const SettingsPage = lazyPage('settings', () => import('./settings/SettingsPage'))
const ToolsLayout = lazyPage('tools', () => import('./tools/ToolsLayout'))
const DbLayout = lazyPage('db', () => import('./db/DbLayout'))
const DbHome = lazyPage('db-home', () => import('./db/DbHome'))
const DbSearch = lazyPage('db-search', () => import('./db/DbSearch'))
const DbActivity = lazyPage('db-activity', () => import('./db/DbActivity'))
const DbQuery = lazyPage('db-query', () => import('./db/DbQuery'))
const DbVisualize = lazyPage('db-visualize', () => import('./db/DbVisualize'))
const DbSchema = lazyPage('db-schema', () => import('./db/DbSchema'))
const DbAdd = lazyPage('db-add', () => import('./db/DbAdd'))
const DbPending = lazyPage('db-pending', () => import('./db/DbPending'))
const DbTable = lazyPage('db-table', () => import('./db/DbTable'))
const DbRecord = lazyPage('db-record', () => import('./db/DbRecord'))

/** An area's frame while its code downloads: a calm, full-height loading line (the frame brings its own top bar). */
function Area({ children }: { children: ReactNode }) {
  return <Suspense fallback={<div className="state-page state-page--full"><Loading label="Opening" /></div>}>{children}</Suspense>
}

/** Names the browser tab for a calculator page. It renders before the page, so a page that names itself wins. */
function TabTitle({ title }: { title: string }) {
  useTitle(title)
  return null
}

/** An address that leads nowhere, outside every area: the shared top bar, then "not found" with ways forward. */
function Lost() {
  return (
    <div className="app-frame">
      <SkipLink />
      <AppTopBar />
      <main id={MAIN_ID} tabIndex={-1} className="app-main"><NotFound /></main>
    </div>
  )
}

/** An address from before the calculator moved under /tools, sent on with its ?query and #part, so an old link
 *  such as /compare?case=e-3W still opens the same view. */
function OldTool({ page }: { page: string }) {
  const { search, hash } = useLocation()
  return <Navigate to={`/tools/${page}${search}${hash}`} replace />
}

function Shell() {
  const { pathname } = useLocation()
  useRouteEffects()
  return (
    <ErrorBoundary full resetKey={pathname}>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<Login />} />
        {/* documentation is public, like the landing page */}
        <Route path="/docs/*" element={<ErrorBoundary what="documentation" full resetKey={pathname}><Area><DocsApp /></Area></ErrorBoundary>} />
        <Route path="/db" element={<RequireAuth><Area><DbLayout /></Area></RequireAuth>}>
          <Route index element={<DbHome />} />
          <Route path="search" element={<DbSearch />} />
          <Route path="activity" element={<DbActivity />} />
          <Route path="query" element={<DbQuery />} />
          <Route path="visualize" element={<DbVisualize />} />
          <Route path="schema" element={<DbSchema />} />
          {/* screens that add data: editors and admins; an editor's submissions list shows only their own (the API
              enforces the same, api/auth.py) */}
          <Route path="add" element={<RequireAuth role="editor"><DbAdd /></RequireAuth>} />
          <Route path="pending" element={<RequireAuth role="editor"><DbPending /></RequireAuth>} />
          <Route path="t/:table" element={<DbTable />} />
          <Route path="t/:table/*" element={<DbRecord />} />
          <Route path="*" element={<NotFound backTo="/db" backLabel="Go to the database home" />} />
        </Route>
        <Route path="/settings" element={<RequireAuth><Area><SettingsPage /></Area></RequireAuth>} />
        <Route path="/settings/:section" element={<RequireAuth><Area><SettingsPage /></Area></RequireAuth>} />
        {/* addresses from before the calculator moved under /tools */}
        {OLD_TOOL_PATHS.map((p) => <Route key={p} path={`/${p}`} element={<OldTool page={p} />} />)}
        <Route path="/tools" element={<RequireAuth><Area><ToolsLayout /></Area></RequireAuth>}>
          {TOOL_PAGES.map(({ path, label, needs, Page }) => {
            const screen = <><TabTitle title={label} /><Page /></>
            const page = needs ? <RequireAuth role={needs}>{screen}</RequireAuth> : screen
            return path === '/tools' ? <Route key={path} index element={page} /> : <Route key={path} path={path.slice('/tools/'.length)} element={page} />
          })}
          <Route path="*" element={<NotFound backTo="/tools" backLabel="Go to the calculator" />} />
        </Route>
        <Route path="*" element={<Lost />} />
      </Routes>
    </ErrorBoundary>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Shell />
      </AuthProvider>
    </BrowserRouter>
  )
}
