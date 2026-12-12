// Frame of the database app: the shared top bar (with the database's search box in its middle), the shared side
// list (the database's sections, then its tables), and the open screen. On narrow screens the side list becomes one
// "Go to" menu and a search box sits above the page, because the bar's search box folds away there. A screen that
// is still downloading, or that fails, leaves the bar and the list in place.
import { Suspense, useEffect, useRef, useState, type Ref } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { db, searchPath, tablePath, type DbTableSummary } from '../api/db'
import { useAuth } from '../auth/useAuth'
import { atLeast } from '../auth/access'
import { AppSide, AppTopBar, ErrorBoundary, ErrorNote, Loading, SkipLink, type SideGroup } from '../components'
import { MAIN_ID, useLoad } from '../hooks'
import { fmtInt } from '../lib/format'
import './db.css'
import './read.css'
import type { DbOutlet } from './shared'

/** The database's sections, in the words used everywhere (side list, headings, tab titles, home page). */
const SECTIONS = [
  { to: '/db', label: 'Overview', end: true },
  { to: '/db/search', label: 'Search' },
  { to: '/db/query', label: 'Query' },
  { to: '/db/visualize', label: 'Charts' },
  { to: '/db/schema', label: 'How tables connect' },
  { to: '/db/activity', label: 'Data changes' },
]
/** Screens that add data: shown to editors and admins (the routes also check, App.tsx; the API decides,
 *  api/auth.py). An editor's Submissions lists only their own. */
const CHANGE_SECTIONS = [
  { to: '/db/add', label: 'Add data' },
  { to: '/db/pending', label: 'Submissions' },
]
/** Tables the system keeps for itself. They stay open to everyone at their address, but a guest's list leaves them
 *  out: Data changes shows the same entries in plain words. */
const SYSTEM_TABLES = new Set(['audit_log'])

/** The side list: sections, then tables with records, then the ones still empty (greyed, last). Every group has a
 *  title, the first one included, as in every area's side list. */
function sideGroups(tables: DbTableSummary[] | null, writer: boolean, guest: boolean): SideGroup[] {
  const groups: SideGroup[] = [{ title: 'Database', items: SECTIONS }]
  if (writer) groups.push({ title: 'Your changes', items: CHANGE_SECTIONS })
  if (!tables) return groups
  const shown = tables.filter((t) => !(guest && SYSTEM_TABLES.has(t.name)))
  const item = (t: DbTableSummary) => ({ to: tablePath(t.name), label: t.name, count: fmtInt(t.rows), quiet: !t.rows, title: t.description ?? undefined })
  const full = shown.filter((t) => t.rows > 0)
  const empty = shown.filter((t) => !t.rows)
  if (full.length) groups.push({ title: 'Tables', items: full.map(item) })
  if (empty.length) groups.push({ title: 'Empty for now', items: empty.map(item) })
  return groups
}

export default function DbLayout() {
  const tables = useLoad('tables', (signal) => db.tables(signal))
  const { pathname } = useLocation()
  const role = useAuth().user?.role
  const groups = sideGroups(tables.data, atLeast(role, 'editor'), role === 'guest')
  return (
    <div className="app-frame db-app">
      <SkipLink />
      <AppTopBar area="Database"><TopSearch /></AppTopBar>
      <div className="db-body">
        <AppSide label="Database sections and tables" groups={groups}
          foot={tables.loading && !tables.data ? <Loading inline label="Loading tables" /> : null} />
        <main className="db-main" id={MAIN_ID} tabIndex={-1}>
          <PhoneSearch />
          {tables.error ? <div className="db-page"><ErrorNote error={tables.error} onRetry={tables.reload} /></div>
            : tables.data ? (
              <ErrorBoundary resetKey={pathname}>
                <Suspense fallback={<Loading page label="Opening the page" />}>
                  <div className="enter db-screen" key={pathname}><Outlet context={{ tables: tables.data } satisfies DbOutlet} /></div>
                </Suspense>
              </ErrorBoundary>
            ) : <Loading page label="Opening the database" />}
        </main>
      </div>
    </div>
  )
}

/** Search box in the top bar. Press "/" anywhere to jump to it; Enter opens the search page. */
function TopSearch() {
  const box = useRef<HTMLInputElement>(null)
  const { pathname } = useLocation()
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement
      if (e.key !== '/' || e.metaKey || e.ctrlKey || el.closest('input, textarea, select, [contenteditable="true"]')) return
      // on a narrow screen the bar's box is hidden: the one above the page takes the key instead
      const target = box.current?.offsetParent ? box.current : document.querySelector<HTMLInputElement>('.db-phone-search input')
      if (!target) return
      e.preventDefault()
      target.focus()
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [])
  if (pathname === '/db/search') return null
  return <SearchForm className="db-top-search" inputRef={box} hint />
}

/** The same box above the page on narrow screens, where the bar has no room for it. */
function PhoneSearch() {
  const { pathname } = useLocation()
  if (pathname === '/db/search') return null
  return <SearchForm className="db-phone-search" />
}

function SearchForm({ className, inputRef, hint }: { className: string; inputRef?: Ref<HTMLInputElement>; hint?: boolean }) {
  const go = useNavigate()
  const [text, setText] = useState('')
  return (
    <form className={className} role="search" aria-label="Search the database"
      onSubmit={(e) => { e.preventDefault(); if (text.trim()) { go(searchPath(text.trim())); setText('') } }}>
      <input ref={inputRef} className="input" type="search" value={text} onChange={(e) => setText(e.target.value)}
        placeholder="Search every table" aria-label="Search every table" maxLength={200} />
      {hint && <kbd aria-hidden="true">/</kbd>}
    </form>
  )
}
