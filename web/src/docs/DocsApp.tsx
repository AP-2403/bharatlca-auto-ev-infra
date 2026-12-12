// Public documentation pages (/docs, /docs/:slug). Loaded lazily from App.tsx, so the Markdown, marked and
// DOMPurify stay out of the main bundle. Built from the shared kit: the top bar, the states, the tokens (light and
// dark follow the theme switch); docs.css holds layout and reading typography only.
import { useEffect, useMemo, useRef, useState, type MouseEvent } from 'react'
import { Link, Outlet, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import { AppSide, AppTopBar, Badge, EmptyNote, ErrorBoundary, ErrorNote, Icon, icons, Loading, NotFound, PageShell, SkipLink, TextInput, type SideGroup } from '../components'
import { MAIN_ID, useLoad, useTitle } from '../hooks'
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
  const { pathname } = useLocation()
  return (
    <div className="app-frame docs-app">
      <SkipLink />
      <AppTopBar area="Docs" />
      <div className="app-body">
        <DocsNav />
        <main className="app-main" id={MAIN_ID} tabIndex={-1}>
          <ErrorBoundary resetKey={pathname} what="page"><Outlet /></ErrorBoundary>
        </main>
      </div>
    </div>
  )
}

/** Page list grouped by topic, with a filter above it: the kit's side list (AppSide), one menu on narrow screens. */
function DocsNav() {
  const [q, setQ] = useState('')
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const shown = DOCS.filter((d) => {
    const hay = `${d.label} ${d.topic} ${d.blurb}`.toLowerCase()
    return words.every((w) => hay.includes(w))
  })
  // every side list opens with a group title, as in every area
  const groups: SideGroup[] = [
    { title: 'Docs', items: [{ to: '/docs', label: 'All documents', end: true }] },
    ...TOPICS.map((t) => ({ title: t, items: shown.filter((d) => d.topic === t).map((d) => ({ to: `/docs/${d.slug}`, label: d.label })) }))
      .filter((g) => g.items.length),
  ]
  const filter = (
    <>
      <div className="docs-filter">
        <Icon d={icons.SEARCH_PATH} size={15} />
        <TextInput type="search" value={q} placeholder="Filter pages" aria-label="Filter pages" onChange={setQ}
          onKeyDown={(e) => { if (e.key === 'Escape') setQ('') }} />
      </div>
      {!shown.length && <EmptyNote className="docs-none" title={`No page matches “${q.trim()}”.`} hint="Try fewer words." />}
    </>
  )
  return <AppSide label="Documentation pages" groups={groups} top={filter} />
}

// ---------------------------------------------------------------- index
/** Every document as one card with its topic on it: no heading per topic (most topics hold one or two pages). */
function DocsIndex() {
  return (
    <PageShell title="Documentation" className="docs-index enter"
      intro="How BharatLCA-Auto works, where its data comes from and how the results were checked. These are the project's own documents from the repository, shown here so you can read them without leaving the app.">
      <div className="docs-cards">
        {TOPICS.flatMap((t) => DOCS.filter((d) => d.topic === t)).map((d) => (
          <Link key={d.slug} to={`/docs/${d.slug}`} className="card card--link docs-card">
            <Badge tone="accent" upper>{d.topic}</Badge>
            <strong>{d.label}</strong>
            <span>{d.blurb}</span>
          </Link>
        ))}
      </div>
    </PageShell>
  )
}

// ---------------------------------------------------------------- one page
const cache = new Map<string, Rendered>()

/** The rendered page for a document: at once when it was opened before, else loaded (and cancelled when the person
 *  moves on). The page of an earlier document is never shown while the next one loads. */
function useRendered(doc: Doc | undefined) {
  const hit = doc ? cache.get(doc.slug) : undefined
  const load = useLoad(doc && !hit ? `doc-${doc.slug}` : null, async () => {
    const md = await loadDoc(doc as Doc)
    const page = renderMarkdown(md, baseDir(doc as Doc), slugOfPath)
    cache.set((doc as Doc).slug, page)
    return page
  })
  if (hit) return { page: hit, error: null, retry: load.reload }
  return { page: load.stale ? undefined : load.data ?? undefined, error: load.error, retry: load.reload }
}

/** The heading id in an address's #part. A stray or cut-off % (a mistyped or truncated link) cannot be decoded:
 *  it is then used as it is, so the page still opens instead of failing. */
function headingId(hash: string): string {
  const raw = hash.slice(1)
  try {
    return decodeURIComponent(raw)
  } catch {
    return raw
  }
}

function DocsPage() {
  const { slug } = useParams()
  const doc = docBySlug(slug)
  const { page, error, retry } = useRendered(doc)
  const go = useNavigate()
  const { hash, key } = useLocation()
  const first = useRef(true)
  const body = useRef<HTMLDivElement>(null)
  useTitle(page?.title || doc?.label || 'Not found')

  // Scroll to the heading named in the address. A newly opened page starts at the top (useRouteEffects does that).
  // `key` is new on every navigation, so clicking the heading already in the address scrolls to it again.
  useEffect(() => {
    if (!page) return
    const id = headingId(hash)
    const el = id ? document.getElementById(id) : null
    if (el) el.scrollIntoView({ behavior: first.current || reduced() ? 'auto' : 'smooth', block: 'start' })
    first.current = false
  }, [page, hash, key])

  // a table wider than the page says so (a shadow at the edge and a line under it); the check follows the window size
  useEffect(() => {
    const root = body.current
    if (!page || !root) return
    const mark = () => root.querySelectorAll<HTMLElement>('.doc-table').forEach((t) => t.classList.toggle('is-scrollable', t.scrollWidth > t.clientWidth + 1))
    mark()
    window.addEventListener('resize', mark)
    return () => window.removeEventListener('resize', mark)
  }, [page])

  const active = useActiveHeading(page)
  const index = doc ? DOCS.indexOf(doc) : -1
  const prev = index > 0 ? DOCS[index - 1] : undefined
  const next = index >= 0 && index < DOCS.length - 1 ? DOCS[index + 1] : undefined

  /** Links inside the Markdown are plain <a>: keep in-app ones in the app instead of reloading the page. */
  const onClick = (e: MouseEvent<HTMLDivElement>) => {
    const target = e.target as Element
    const copy = target.closest<HTMLButtonElement>('.doc-copy')
    if (copy) {
      const code = copy.parentElement?.querySelector('pre')?.textContent ?? ''
      void navigator.clipboard?.writeText(code).then(() => {
        copy.textContent = 'Copied'
        setTimeout(() => { copy.textContent = 'Copy' }, 2000)
      }, () => { copy.textContent = 'Press Ctrl+C' })
      return
    }
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    const a = target.closest('a')
    const href = a?.getAttribute('href')
    if (!a || !href || a.target === '_blank') return
    if (href.startsWith('#')) { e.preventDefault(); go({ hash: href }, { replace: true }) }
    else if (href.startsWith('/')) { e.preventDefault(); go(href) }
  }

  if (!doc) {
    return <NotFound title="That page is not in the docs" text="It may have been renamed." backTo="/docs" backLabel="See all documents" />
  }
  return (
    <div className="page page--wide page--start docs-page">
      <article className="docs-article" aria-busy={!page && !error}>
        <p className="docs-eyebrow">{doc.topic}</p>
        {error ? (
          <ErrorNote error={error} title="This page could not be opened." onRetry={retry} />
        ) : page ? (
          // Sanitised by DOMPurify in renderMarkdown (A-DOCS-03).
          <div ref={body} className="doc-body enter" onClick={onClick} dangerouslySetInnerHTML={{ __html: page.html }} />
        ) : (
          <Loading label="Opening the page" />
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
