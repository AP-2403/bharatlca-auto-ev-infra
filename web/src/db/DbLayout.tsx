// Frame of the database app: top bar, list of tables on the left, the open screen on the right.
import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom'
import { db, searchPath, tablePath } from '../api/db'
import { useAuth } from '../auth/AuthContext'
import UserMenu from '../auth/UserMenu'
import { useTheme, type ThemeChoice } from '../theme'
import './db.css'
import { ErrorNote, fmtInt, Spinner, useLoad, type DbOutlet } from './shared'

/** Screens of the app besides the tables themselves. */
const PAGES: [string, string][] = [
  ['/db/search', 'Search'],
  ['/db/query', 'Query'],
  ['/db/visualize', 'Visualize'],
  ['/db/schema', 'Schema'],
  ['/db/activity', 'Change history'],
]
/** Screens that change data: shown to admins only (the routes also check, App.tsx; the API decides, api/auth.py). */
const ADMIN_PAGES: [string, string][] = [
  ['/db/add', 'Add data'],
  ['/db/pending', 'Pending changes'],
]

export default function DbLayout() {
  const tables = useLoad('tables', db.tables)
  const { table } = useParams()
  const go = useNavigate()
  const { pathname } = useLocation()
  const admin = useAuth().user?.role === 'admin'
  const pages = admin ? [...PAGES, ...ADMIN_PAGES] : PAGES
  return (
    <div className="db-app">
      {/* soft colour fields and a faint grid behind every screen; decoration only */}
      <div className="db-backdrop" aria-hidden="true"><span className="b1" /><span className="b2" /><span className="b3" /></div>
      <header className="db-top">
        <Link to="/db" className="db-brand">BharatLCA <span>Database</span></Link>
        <TopSearch />
        <nav aria-label="Site">
          <Link to="/">Main page</Link>
          <Link to="/tools">Calculator</Link>
          <Link to="/docs">Docs</Link>
        </nav>
        <ThemeSwitch />
        <UserMenu />
      </header>
      <div className="db-body">
        <aside className="db-side" aria-label="Tables">
          <NavLink to="/db" end className="db-side-item">Home</NavLink>
          {PAGES.map(([to, label]) => <NavLink key={to} to={to} className="db-side-item">{label}</NavLink>)}
          {admin && (
            <nav className="db-side-group" aria-label="Changes">
              <h2>Changes</h2>
              {ADMIN_PAGES.map(([to, label]) => <NavLink key={to} to={to} className="db-side-item">{label}</NavLink>)}
            </nav>
          )}
          <h2>Tables</h2>
          {tables.data && (
            <>
              <ul>
                {tables.data.map((t) => (
                  <li key={t.name}>
                    <NavLink to={tablePath(t.name)} className={`db-side-item${t.rows ? '' : ' empty'}`} title={t.description ?? undefined}>
                      <span>{t.name}</span><span className="n">{fmtInt(t.rows)}</span>
                    </NavLink>
                  </li>
                ))}
              </ul>
              {/* narrow screens: the list becomes one menu */}
              <select className="db-side-select" aria-label="Go to" value={table ?? (pages.some(([to]) => to === pathname) ? pathname : '')}
                onChange={(e) => go(e.target.value.startsWith('/') ? e.target.value : e.target.value ? tablePath(e.target.value) : '/db')}>
                <option value="">Home</option>
                {pages.map(([to, label]) => <option key={to} value={to}>{label}</option>)}
                <optgroup label="Tables">
                  {tables.data.map((t) => <option key={t.name} value={t.name}>{t.name} ({fmtInt(t.rows)})</option>)}
                </optgroup>
              </select>
            </>
          )}
          {tables.loading && !tables.data && <Spinner />}
        </aside>
        <main className="db-main">
          {tables.error ? <ErrorNote error={tables.error} />
            : tables.data ? <div className="db-enter" key={pathname}><Outlet context={{ tables: tables.data } satisfies DbOutlet} /></div>
              : <Spinner label="Opening the database" />}
        </main>
      </div>
    </div>
  )
}

/** Search box in the top bar. Press "/" anywhere to jump to it; Enter opens the search page. */
function TopSearch() {
  const go = useNavigate()
  const { pathname } = useLocation()
  const box = useRef<HTMLInputElement>(null)
  const [text, setText] = useState('')
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement
      if (e.key !== '/' || e.metaKey || e.ctrlKey || el.closest('input, textarea, select, [contenteditable="true"]')) return
      e.preventDefault()
      box.current?.focus()
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [])
  if (pathname === '/db/search') return <span className="db-top-search-gap" />
  return (
    <form className="db-top-search" role="search" onSubmit={(e) => { e.preventDefault(); if (text.trim()) { go(searchPath(text.trim())); setText('') } }}>
      <input ref={box} type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Search everything" aria-label="Search all tables" />
      <kbd aria-hidden="true">/</kbd>
    </form>
  )
}

const THEMES: { value: ThemeChoice; label: string; icon: string }[] = [
  { value: 'light', label: 'Light', icon: 'M12 4V2m0 20v-2m8-8h2M2 12h2m13.66-5.66 1.41-1.41M4.93 19.07l1.41-1.41m0-11.32L4.93 4.93m14.14 14.14-1.41-1.41M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10Z' },
  { value: 'dark', label: 'Dark', icon: 'M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5Z' },
  { value: 'system', label: 'Same as this device', icon: 'M4 5h16v11H4zM9 20h6m-3-4v4' },
]

/** Light, dark, or the device's own setting. */
function ThemeSwitch() {
  const [choice, setChoice] = useTheme()
  return (
    <div className="db-theme" role="radiogroup" aria-label="Colour theme">
      {THEMES.map((t) => (
        <button key={t.value} type="button" role="radio" aria-checked={choice === t.value} title={t.label} aria-label={t.label} onClick={() => setChoice(t.value)}>
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d={t.icon} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </button>
      ))}
    </div>
  )
}
