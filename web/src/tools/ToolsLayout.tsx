// Frame of the Calculator (/tools): the shared top bar, the list of its pages on the left (one menu on narrow
// screens), and the open page. Only pages the signed-in person may open are listed (toolPages.tsx; the routes
// check again, App.tsx). A page that is still downloading, or that fails, leaves the bar and the list in place.
import { Suspense } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { api } from '../api/client'
import { atLeast } from '../auth/access'
import { useAuth } from '../auth/useAuth'
import { AppSide, AppTopBar, Badge, ErrorBoundary, Loading, SkipLink, type SideGroup } from '../components'
import { MAIN_ID, useLoad } from '../hooks'
import { fmtInt } from '../lib/format'
import '../viz.css'
import { TOOL_PAGES, type ToolPage } from './toolPages'

const GROUPS: ToolPage['group'][] = ['Calculator', 'More']

/** How much the calculator has to work with: a quiet line under the list. Says nothing while loading or when the
 *  figures cannot be read (the open page reports its own problems). */
function DataLine() {
  const q = useLoad('quality-summary', (signal) => api.qualitySummary(signal))
  if (!q.data) return null
  return (
    <p className="tools-data" role="status">
      {fmtInt(q.data.n_processes)} processes · {fmtInt(q.data.n_exchanges)} exchanges
      {q.data.synthetic_count ? <> · <Badge tone="warning">{fmtInt(q.data.synthetic_count)} synthetic</Badge></> : null}
    </p>
  )
}

export default function ToolsLayout() {
  const { user } = useAuth()
  const { pathname } = useLocation()
  const may = (p: ToolPage) => !p.needs || atLeast(user?.role, p.needs)
  const groups: SideGroup[] = GROUPS.map((g) => ({
    title: g,
    items: TOOL_PAGES.filter((p) => p.group === g && may(p)).map((p) => ({ to: p.path, label: p.label, end: p.path === '/tools' })),
  }))
  return (
    <div className="app-frame">
      <SkipLink />
      <AppTopBar area="Calculator" />
      <div className="app-body">
        <AppSide label="Calculator pages" groups={groups} foot={<DataLine />} />
        <main id={MAIN_ID} tabIndex={-1} className="app-main tools-app">
          <ErrorBoundary resetKey={pathname}>
            <Suspense fallback={<Loading page label="Opening the page" />}>
              <Outlet />
            </Suspense>
          </ErrorBoundary>
        </main>
      </div>
    </div>
  )
}
