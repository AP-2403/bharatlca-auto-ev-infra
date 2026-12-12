// Public documentation pages (/docs, /docs/:slug). Loaded lazily from App.tsx, so the Markdown, marked and
// DOMPurify stay out of the main bundle. Colours come from the database app's tokens (db/db.css, .db-app), so light
// and dark follow the same data-theme switch (theme.ts).
import { useEffect, useMemo, useRef, useState, type MouseEvent } from 'react'
import { Link, NavLink, Outlet, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import UserMenu from '../auth/UserMenu'
import '../db/db.css'
import { useTheme, type ThemeChoice } from '../theme'
import { baseDir, DOCS, docBySlug, githubUrl, loadDoc, slugOfPath, TOPICS, type Doc } from './catalog'
import './docs.css'
import { renderMarkdown, type Rendered } from './markdown'

const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

export default function DocsApp() {
  return (
    <Routes>
      <Route element={<DocsLayout />}>
        <Route index element={<DocsIndex />} />
        <Route path=":slug" element={<DocsPage />} />
        {/* any deeper or stray path (/docs/a/b, an old /docs/docs/x.md link) shows "not in the docs" in the layout */}
        <Route path="*" element={<DocsPage />} />
      </Route>
    </Routes>
  )
}

// ---------------------------------------------------------------- frame
function DocsLayout() {
  return (
    <div className="db-app docs-app">
      <a className="docs-skip" href="#docs-content">Skip to the page</a>
      <header className="docs-top">
        <Link to="/" className="db-brand">BharatLCA <span>Docs</span></Link>
        <nav aria-label="Site">
          <Link to="/db">Database</Link>
          <Link to="/tools">Calculator</Link>
        </nav>
        <ThemeSwitch />
        <DocsAccount />
      </header>
      <div className="docs-body">
        <DocsNav />
        <main className="docs-main" id="docs-content" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  )
}

/** Page list grouped by topic, with a filter; on phones it becomes one menu. */
function DocsNav() {
  const [q, setQ] = useState('')
  const go = useNavigate()
  const { pathname } = useLocation()
  const current = pathname.replace(/^\/docs\/?/, '').split(/[/#?]/)[0]
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const shown = DOCS.filter((d) => {
    const hay = `${d.label} ${d.topic} ${d.blurb}`.toLowerCase()
    return words.every((w) => hay.includes(w))
  })
  return (
    <aside className="docs-side" aria-label="Documentation pages">
      <label className="docs-filter">
        <span className="sr-only">Filter pages</span>
        <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14Zm9 16-4-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>
        <input type="search" value={q} placeholder="Filter pages" onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Escape') setQ('') }} />
      </label>
      <nav className="docs-list">
        <NavLink to="/docs" end className="docs-item">All documents</NavLink>
        {TOPICS.map((t) => {
          const items = shown.filter((d) => d.topic === t)
          if (!items.length) return null
          return (
            <section key={t}>
              <h2>{t}</h2>
              <ul>
                {items.map((d) => <li key={d.slug}><NavLink to={`/docs/${d.slug}`} className="docs-item">{d.label}</NavLink></li>)}
              </ul>
            </section>
          )
        })}
        {!shown.length && <p className="docs-none">No page matches “{q.trim()}”.</p>}
      </nav>
      <select className="docs-select" aria-label="Go to page" value={docBySlug(current) ? current : ''}
        onChange={(e) => go(e.target.value ? `/docs/${e.target.value}` : '/docs')}>
        <option value="">All documents</option>
        {TOPICS.map((t) => (
          <optgroup key={t} label={t}>
            {DOCS.filter((d) => d.topic === t).map((d) => <option key={d.slug} value={d.slug}>{d.label}</option>)}
          </optgroup>
        ))}
      </select>
    </aside>
  )
}

const THEMES: { value: ThemeChoice; label: string; icon: string }[] = [
  { value: 'light', label: 'Light', icon: 'M12 4V2m0 20v-2m8-8h2M2 12h2m13.66-5.66 1.41-1.41M4.93 19.07l1.41-1.41m0-11.32L4.93 4.93m14.14 14.14-1.41-1.41M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10Z' },
  { value: 'dark', label: 'Dark', icon: 'M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5Z' },
  { value: 'system', label: 'Same as this device', icon: 'M4 5h16v11H4zM9 20h6m-3-4v4' },
]

function ThemeSwitch() {
  const [choice, setChoice] = useTheme()
  return (
    <div className="db-theme docs-theme" role="radiogroup" aria-label="Colour theme">
      {THEMES.map((t) => (
        <button key={t.value} type="button" role="radio" aria-checked={choice === t.value} title={t.label} aria-label={t.label} onClick={() => setChoice(t.value)}>
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d={t.icon} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </button>
      ))}
    </div>
  )
}

function useDocTitle(title: string) {
  useEffect(() => {
    const before = document.title
    document.title = `${title} · BharatLCA docs`
    return () => { document.title = before }
  }, [title])
}

// ---------------------------------------------------------------- index
function DocsIndex() {
  useDocTitle('Documentation')
  useEffect(() => { window.scrollTo(0, 0) }, [])
  return (
    <div className="docs-index docs-enter">
      <header className="docs-intro">
        <h1>Documentation</h1>
        <p>How BharatLCA-Auto works, where its data comes from and how the results were checked. These are the project's
          own documents from the repository, shown here so you can read them without leaving the app.</p>
      </header>
      {TOPICS.map((t) => (
        <section key={t} className="docs-group" aria-labelledby={`topic-${t}`}>
          <h2 id={`topic-${t}`}>{t}</h2>
          <div className="docs-cards">
            {DOCS.filter((d) => d.topic === t).map((d) => (
              <Link key={d.slug} to={`/docs/${d.slug}`} className="docs-card">
                <strong>{d.label}</strong>
                <span>{d.blurb}</span>
              </Link>
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- one page
const cache = new Map<string, Rendered>()

function useRendered(doc: Doc | undefined) {
  const [state, setState] = useState<{ slug: string; page?: Rendered; error?: string } | null>(null)
  const hit = doc ? cache.get(doc.slug) : undefined
  useEffect(() => {
    if (!doc || cache.has(doc.slug)) return
    let live = true
    loadDoc(doc).then(
      (md) => {
        const page = renderMarkdown(md, baseDir(doc), slugOfPath)
        cache.set(doc.slug, page)
        if (live) setState({ slug: doc.slug, page })
      },
      (e: Error) => { if (live) setState({ slug: doc.slug, error: e.message }) },
    )
    return () => { live = false }
  }, [doc])
  if (doc && hit) return { slug: doc.slug, page: hit }
  return state && doc && state.slug === doc.slug ? state : null
}

function DocsPage() {
  const { slug } = useParams()
  const doc = docBySlug(slug)
  const state = useRendered(doc)
  const page = state?.page
  const go = useNavigate()
  const { hash, key } = useLocation()
  const first = useRef(true)
  useDocTitle(page?.title || doc?.label || 'Not found')

  // Scroll: to the heading named in the address, else to the top of a newly opened page. `key` is new on every
  // navigation, so clicking the heading already in the address scrolls to it again.
  useEffect(() => {
    if (!page) return
    const id = decodeURIComponent(hash.slice(1))
    const el = id ? document.getElementById(id) : null
    if (el) el.scrollIntoView({ behavior: first.current || reduced() ? 'auto' : 'smooth', block: 'start' })
    else window.scrollTo(0, 0)
    first.current = false
  }, [page, hash, key])

  const active = useActiveHeading(page)
  const index = doc ? DOCS.indexOf(doc) : -1
  const prev = index > 0 ? DOCS[index - 1] : undefined
  const next = index >= 0 && index < DOCS.length - 1 ? DOCS[index + 1] : undefined

  /** Links inside the Markdown are plain <a>: keep in-app ones in the app instead of reloading the page. */
  const onClick = (e: MouseEvent<HTMLDivElement>) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    const a = (e.target as Element).closest('a')
    const href = a?.getAttribute('href')
    if (!a || !href || a.target === '_blank') return
    if (href.startsWith('#')) { e.preventDefault(); go({ hash: href }, { replace: true }) }
    else if (href.startsWith('/')) { e.preventDefault(); go(href) }
  }

  if (!doc) {
    return (
      <div className="docs-missing">
        <h1>That page is not in the docs</h1>
        <p>It may have been renamed. <Link to="/docs">See all documents</Link>.</p>
      </div>
    )
  }
  return (
    <div className="docs-page">
      <article className="docs-article" aria-busy={!page && !state?.error}>
        <p className="docs-eyebrow">{doc.topic}</p>
        {state?.error ? (
          <div className="db-note bad" role="alert"><strong>This page could not be opened.</strong><span>{state.error}</span></div>
        ) : page ? (
          // Sanitised by DOMPurify in renderMarkdown (A-DOCS-03).
          <div className="doc-body docs-enter" onClick={onClick} dangerouslySetInnerHTML={{ __html: page.html }} />
        ) : (
          <p className="docs-loading" role="status">Opening the page…</p>
        )}
        {page && (
          <footer className="docs-foot">
            <p className="docs-source">
              {doc.path === 'README.md' ? 'From the quick-start section of ' : 'Source: '}
              <a href={githubUrl(doc)} target="_blank" rel="noreferrer"><code>{doc.path}</code></a> in the repository.
            </p>
            <nav className="docs-pager" aria-label="More pages">
              {prev ? <Link to={`/docs/${prev.slug}`} className="prev"><small>Previous</small>{prev.label}</Link> : <span />}
              {next ? <Link to={`/docs/${next.slug}`} className="next"><small>Next</small>{next.label}</Link> : <span />}
            </nav>
          </footer>
        )}
      </article>
      {page && page.headings.length > 1 && (
        <nav className="docs-toc" aria-label="On this page">
          <h2>On this page</h2>
          <ul>
            {page.headings.map((h) => (
              <li key={h.id} className={`d${h.depth}${active === h.id ? ' on' : ''}`}>
                <a href={`#${h.id}`} aria-current={active === h.id ? 'location' : undefined}
                  onClick={(e) => { e.preventDefault(); go({ hash: `#${h.id}` }, { replace: true }) }}>{h.text}</a>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </div>
  )
}

/** Id of the h2/h3 nearest the top of the screen, for the "On this page" list. */
function useActiveHeading(page: Rendered | undefined) {
  const [active, setActive] = useState<string | null>(null)
  const ids = useMemo(() => page?.headings.map((h) => h.id) ?? [], [page])
  useEffect(() => {
    if (!ids.length || !('IntersectionObserver' in window)) return
    const els = ids.map((id) => document.getElementById(id)).filter((e): e is HTMLElement => !!e)
    const seen = new Set<string>()
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) { if (e.isIntersecting) seen.add(e.target.id); else seen.delete(e.target.id) }
      const top = ids.find((id) => seen.has(id))
      if (top) setActive(top)
    }, { rootMargin: '-64px 0px -65% 0px' })
    els.forEach((e) => io.observe(e))
    return () => io.disconnect()
  }, [ids])
  // a heading of the page shown before does not count
  return active && ids.includes(active) ? active : null
}

/** Signed in: the same account menu as the app (with Sign out). Signed out: a way to sign in that comes back here. */
function DocsAccount() {
  const { user, loading } = useAuth()
  const { pathname } = useLocation()
  if (loading) return null
  return user ? <UserMenu /> : <Link to={`/login?next=${encodeURIComponent(pathname)}`} className="docs-signin">Sign in</Link>
}
