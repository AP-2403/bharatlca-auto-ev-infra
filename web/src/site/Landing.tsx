// Public landing page. Every number on it is read live from the API's one public data route (GET /showcase) and
// the release metadata; a block whose data cannot be loaded is left out rather than filled with a made-up figure.
// The database itself needs a sign-in (a guest one is enough), so "Open the database" goes through /login.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { api, request, type Showcase, type Trace } from '../api/client'
import { AppTopBar, Brand, Button, SkipLink } from '../components'
import { MAIN_ID, useTitle } from '../hooks'
import { fmtInt, fmtSig } from '../lib/format'
import './landing.css'
import artHeroCar from '../assets/art/hero-car.webp'
import artIndia from '../assets/art/india-dots.webp'
import artFlowValue from '../assets/art/flow-value.webp'
import artFlowChecked from '../assets/art/flow-checked.webp'
import artFlowSource from '../assets/art/flow-source.webp'
import artDatabase from '../assets/art/feature-database.webp'
import artChain from '../assets/art/feature-chain.webp'
import artChart from '../assets/art/feature-chart.webp'
import artConsole from '../assets/art/feature-console.webp'
import artFormats from '../assets/art/feature-formats.webp'
import artVehicle from '../assets/art/vehicle-ev.webp'
import artCollect from '../assets/art/step-collect.webp'
import artExtract from '../assets/art/step-extract.webp'
import artCheck from '../assets/art/step-check.webp'
import artPublish from '../assets/art/step-publish.webp'

const REPO = 'https://github.com/AP-2403/bharatlca-auto-ev-infra'
/** Every "Open the database" button: sign in first (or confirm who is signed in), then the database home. */
const TRY_DB = '/login?next=%2Fdb'

// ---------------------------------------------------------------- motion helpers
/** Adds .in to every [data-reveal] element when it scrolls into view (once). */
function useReveal(dep: unknown) {
  useEffect(() => {
    const els = document.querySelectorAll<HTMLElement>('.lp [data-reveal]:not(.in)')
    if (!('IntersectionObserver' in window)) { els.forEach((e) => e.classList.add('in')); return }
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target) }
    }, { threshold: 0.15, rootMargin: '0px 0px -8% 0px' })
    els.forEach((e) => io.observe(e))
    return () => io.disconnect()
  }, [dep])
}

const still = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** A number that counts up the first time it is seen. */
function Count({ to }: { to: number }) {
  const ref = useRef<HTMLSpanElement>(null)
  const [n, setN] = useState(still() ? to : 0)
  useEffect(() => {
    const el = ref.current
    if (!el || still()) { setN(to); return }
    let raf = 0
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return
      io.disconnect()
      const t0 = performance.now()
      const tick = (t: number) => {
        const p = Math.min(1, (t - t0) / 1400)
        setN(Math.round(to * (1 - Math.pow(1 - p, 3))))
        if (p < 1) raf = requestAnimationFrame(tick)
      }
      raf = requestAnimationFrame(tick)
    }, { threshold: 0.4 })
    io.observe(el)
    return () => { io.disconnect(); cancelAnimationFrame(raf) }
  }, [to])
  return <span ref={ref}>{fmtInt(n)}</span>
}

/** Fills as the section scrolls through the screen: drives the line of the "how it works" steps. */
function useProgress<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (still()) { el.style.setProperty('--p', '1'); return }
    let raf = 0
    const on = () => {
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() => {
        const r = el.getBoundingClientRect()
        const p = Math.min(1, Math.max(0, (window.innerHeight * 0.75 - r.top) / (r.height * 0.9)))
        el.style.setProperty('--p', p.toFixed(3))
      })
    }
    on()
    window.addEventListener('scroll', on, { passive: true })
    window.addEventListener('resize', on)
    return () => { window.removeEventListener('scroll', on); window.removeEventListener('resize', on); cancelAnimationFrame(raf) }
  }, [])
  return ref
}

/** Hero background: points drift, join with a line when near each other, and gather around the pointer. */
function Network() {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const cv = ref.current
    const ctx = cv?.getContext('2d')
    if (!cv || !ctx || still()) return
    let w = 0, h = 0, raf = 0, mx = -999, my = -999
    // the colours are the page's tokens, read once (the page is always the night skin)
    const css = getComputedStyle(cv)
    const pick = (name: string) => css.getPropertyValue(name).trim() || 'currentColor'
    const TEAL = pick('--teal'), SAFFRON = pick('--accent'), GOLD = pick('--accent-2'), DOT = pick('--text-muted')
    const dpr = Math.min(2, window.devicePixelRatio || 1)
    const pts = Array.from({ length: 64 }, () => ({ x: Math.random(), y: Math.random(), vx: (Math.random() - 0.5) * 0.00035, vy: (Math.random() - 0.5) * 0.00035, r: 1 + Math.random() * 1.6 }))
    const size = () => { w = cv.clientWidth; h = cv.clientHeight; cv.width = w * dpr; cv.height = h * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0) }
    const move = (e: PointerEvent) => { const r = cv.getBoundingClientRect(); mx = e.clientX - r.left; my = e.clientY - r.top }
    const draw = () => {
      ctx.clearRect(0, 0, w, h)
      ctx.globalAlpha = 1
      for (const p of pts) {
        p.x += p.vx; p.y += p.vy
        if (p.x < 0 || p.x > 1) p.vx *= -1
        if (p.y < 0 || p.y > 1) p.vy *= -1
      }
      for (let i = 0; i < pts.length; i++) {
        const a = pts[i], ax = a.x * w, ay = a.y * h
        const dm = Math.hypot(ax - mx, ay - my)
        const near = dm < 190 ? 1 - dm / 190 : 0
        for (let j = i + 1; j < pts.length; j++) {
          const b = pts[j], d = Math.hypot(ax - b.x * w, ay - b.y * h)
          if (d < 150) {
            ctx.globalAlpha = (1 - d / 150) * (0.16 + near * 0.5)
            ctx.strokeStyle = TEAL
            ctx.lineWidth = 1
            ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(b.x * w, b.y * h); ctx.stroke()
          }
        }
        if (near) { ctx.globalAlpha = near * 0.55; ctx.strokeStyle = SAFFRON; ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(mx, my); ctx.stroke() }
        ctx.globalAlpha = near ? 0.5 + near * 0.5 : 0.5
        ctx.fillStyle = near ? GOLD : DOT
        ctx.beginPath(); ctx.arc(ax, ay, a.r + near * 1.8, 0, 6.283); ctx.fill()
      }
      ctx.globalAlpha = 1
      raf = requestAnimationFrame(draw)
    }
    size(); draw()
    window.addEventListener('resize', size)
    window.addEventListener('pointermove', move, { passive: true })
    return () => { cancelAnimationFrame(raf); window.removeEventListener('resize', size); window.removeEventListener('pointermove', move) }
  }, [])
  return <canvas ref={ref} className="lp-net" aria-hidden="true" />
}

/** A light that follows the pointer across any [data-spot] card, and the reading-progress bar at the top. */
function usePointerEffects() {
  useEffect(() => {
    const root = document.querySelector<HTMLElement>('.lp')
    if (!root) return
    const move = (e: PointerEvent) => {
      const card = (e.target as HTMLElement).closest<HTMLElement>('[data-spot]')
      if (!card) return
      const r = card.getBoundingClientRect()
      card.style.setProperty('--mx', `${e.clientX - r.left}px`)
      card.style.setProperty('--my', `${e.clientY - r.top}px`)
    }
    const scroll = () => {
      const max = document.documentElement.scrollHeight - window.innerHeight
      root.style.setProperty('--read', max > 0 ? (window.scrollY / max).toFixed(4) : '0')
      root.style.setProperty('--sy', `${window.scrollY}px`)
    }
    scroll()
    root.addEventListener('pointermove', move, { passive: true })
    window.addEventListener('scroll', scroll, { passive: true })
    return () => { root.removeEventListener('pointermove', move); window.removeEventListener('scroll', scroll) }
  }, [])
}

// ---------------------------------------------------------------- content
const FEATURES: { art: string; icon: string; title: string; text: string; to?: string; cta?: string }[] = [
  { art: artDatabase, icon: 'M4 6c0-1.1 3.6-2 8-2s8 .9 8 2-3.6 2-8 2-8-.9-8-2Zm0 0v12c0 1.1 3.6 2 8 2s8-.9 8-2V6M4 12c0 1.1 3.6 2 8 2s8-.9 8-2', title: 'A database you can open', text: 'Browse every table, filter, sort, follow links between records and download what you see.', to: '/db', cta: 'Open the database' },
  { art: artChain, icon: 'M9 12l2 2 4-4M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6l7-3Z', title: 'A source for every number', text: 'Each value carries its document, page, quoted text and licence, and the name of the person who approved it.' },
  { art: artVehicle, icon: 'M5 17h14M6 17l1.5-6h9L18 17M8 11l1-4h6l1 4M7.5 20a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Zm9 0a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z', title: 'A vehicle calculator', text: 'Compare petrol, CNG, hybrid and electric cars over their whole life, for any Indian state and year.', to: '/tools', cta: 'Open the calculator' },
  { art: artChart, icon: 'M4 19V5m0 14h16M8 16v-5m4 5V8m4 8v-3', title: 'Honest about uncertainty', text: 'Every value has five data-quality scores, and every result comes as a range, not a single figure.' },
  { art: artConsole, icon: 'M12 3v3m0 12v3M3 12h3m12 0h3M7 7l1.5 1.5M15.5 15.5 17 17M7 17l1.5-1.5M15.5 8.5 17 7M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z', title: 'AI reads, people decide', text: 'An AI pipeline pulls figures out of company reports. Nothing enters the database until a person checks it against the page.' },
  { art: artFormats, icon: 'M12 4v11m0 0-4-4m4 4 4-4M5 19h14', title: 'Open formats', text: 'Export to openLCA, CSV or JSON. Each release has a DOI, so a result can be cited and repeated.' },
]

const STEPS = [
  { art: artCollect, title: 'Public document', text: 'A government dataset, a company report or a published study.' },
  { art: artExtract, title: 'Extraction', text: 'A checked loader or the AI pipeline reads the value and the text around it.' },
  { art: artCheck, title: 'Automatic checks', text: 'Units, ranges, the quoted text and agreement with other sources.' },
  { art: artFlowChecked, title: 'Human sign-off', text: 'A reviewer compares the value with the page and approves or rejects it.' },
  { art: artPublish, title: 'Release', text: 'Approved data is published as a versioned, citable release.' },
]

export default function Landing() {
  const [show, setShow] = useState<Showcase | null>(null)
  const [doi, setDoi] = useState<{ version: string; doi?: string | null } | null>(null)
  const [failed, setFailed] = useState(false)
  // the landing page keeps its tagline as the tab title
  useTitle("BharatLCA: India's open life-cycle database for vehicles", { bare: true })

  useEffect(() => {
    // the only two data calls this page makes, signed out or in: both are public. When the database was too busy
    // for part of the showcase (that part comes back null) or for all of it, the page asks again a few times,
    // past the browser's saved copy, rather than keep the fallback for the whole visit.
    const waits = [3_000, 10_000, 30_000]
    let live = true
    let timer: ReturnType<typeof setTimeout> | undefined
    const later = (attempt: number) => { if (attempt < waits.length) timer = setTimeout(() => ask(attempt + 1), waits[attempt]) }
    const ask = (attempt: number) => {
      (attempt === 0 ? api.showcase() : request<Showcase>('/showcase', { cache: 'no-store' })).then((s) => {
        if (!live) return
        // a later answer fills in what an earlier one lacked, and never takes away what was shown
        setShow((cur) => (cur ? { tables: s.tables ?? cur.tables, sources: s.sources ?? cur.sources, preview: s.preview ?? cur.preview, trace: s.trace ?? cur.trace } : s))
        setFailed(false)
        if (!s.tables || !s.sources || !s.preview) later(attempt)
      }, () => { if (live) { setFailed(true); later(attempt) } })
    }
    ask(0)
    api.release_().then(setDoi).catch(() => {})
    return () => { live = false; clearTimeout(timer) }
  }, [])
  const tables = show?.tables ?? null
  const sources = show?.sources ?? null
  const preview = show?.preview ?? null
  const trace: Trace | null = show?.trace ?? null
  useReveal(`${!!tables}${!!sources}${!!preview}${!!trace}`)
  const steps = useProgress<HTMLOListElement>()
  usePointerEffects()

  const rows = (name: string) => tables?.find((t) => t.name === name)?.rows ?? 0
  const stats: { n: number; label: string }[] = tables ? [
    { n: rows('process'), label: 'processes modelled' },
    { n: rows('provenance'), label: 'values with a recorded source' },
    // the same count the database's own home page shows (the source table), not the longer list of planned sources
    { n: rows('source'), label: 'sources on record' },
    { n: rows('vehicle'), label: 'reference vehicles' },
  ].filter((s) => s.n > 0) : []
  // publishers of the sources that are in the database (not the ones still to be downloaded)
  const publishers = [...new Set((sources ?? []).filter((s) => s.status !== 'to_download').map((s) => s.publisher).filter((p): p is string => !!p && p.length < 60))]
  const waiting = !show && !failed

  return (
    <div className="lp skin-night">
      <SkipLink />
      <div className="lp-read" aria-hidden="true" />
      {/* the shared top bar in the night skin: clear over the hero, solid once the page scrolls */}
      <AppTopBar skin="night" overlay />

      <main id={MAIN_ID} tabIndex={-1} className="lp-main">
      <section className="lp-hero" id="top">
        <div className="lp-glow" aria-hidden="true" />
        <div className="lp-grid-bg" aria-hidden="true" />
        <Network />
        <img className="lp-car" src={artHeroCar} alt="" decoding="async" />
        <div className="lp-hero-text">
          <p className="lp-eyebrow" data-reveal>Open source · built for India</p>
          <h1 className="lp-words" data-reveal>{'The open life-cycle database for'.split(' ').map((w, i) => <span key={i} style={{ '--i': i } as React.CSSProperties}>{w} </span>)}<em style={{ '--i': 5 } as React.CSSProperties}>India’s vehicles</em></h1>
          <p className="lp-lead" data-reveal style={{ '--d': '160ms' } as React.CSSProperties}>Carbon numbers for cars, batteries and the materials inside them. Every one traced to a public source, a page and a person who checked it.</p>
          <div className="lp-cta" data-reveal style={{ '--d': '240ms' } as React.CSSProperties}>
            <Button to={TRY_DB} variant="primary" size="lg">Open the database</Button>
            <Button to="/tools" size="lg">Open the calculator</Button>
          </div>
        </div>
        <HeroVisual trace={trace} />
      </section>

      {waiting && <div className="lp-stats lp-stats--wait" aria-hidden="true" />}
      {stats.length > 0 && (
        <section className="lp-stats" aria-label="The database today">
          {stats.map((s, i) => (
            <div key={s.label} data-reveal style={{ '--d': `${i * 90}ms` } as React.CSSProperties}>
              <strong><Count to={s.n} /></strong><span>{s.label}</span>
            </div>
          ))}
        </section>
      )}

      <section className="lp-section" id="features">
        <Heading kicker="Features" title="Everything you need to trust a number">Built so that a reviewer, a student or an engineer can check any result back to where it came from.</Heading>
        <div className="lp-features">
          {FEATURES.map((f, i) => (
            <article key={f.title} data-spot data-reveal style={{ '--d': `${(i % 3) * 90}ms` } as React.CSSProperties}>
              <img className="art" src={f.art} alt="" loading="lazy" decoding="async" />
              <h3>{f.title}</h3>
              <p>{f.text}</p>
              {f.to && <Link to={f.to}>{f.cta} <span aria-hidden="true">→</span></Link>}
            </article>
          ))}
        </div>
      </section>

      {preview && preview.rows.length > 0 && (
        <section className="lp-section lp-split">
          <div data-reveal>
            <p className="lp-kicker">The database</p>
            <h2>Look inside, not just at the result</h2>
            <p className="lp-body">Open any table. Filter it, sort it, follow a material to the process that makes it and on to the document the figure was read from. Download any view.</p>
            <Button to={TRY_DB} variant="primary" size="lg">Open the database</Button>
          </div>
          <div className="lp-window" data-spot data-reveal style={{ '--d': '120ms' } as React.CSSProperties}>
            <div className="bar"><i /><i /><i /><span>process · {rows('process')} records</span></div>
            <table>
              <thead><tr><th>id</th><th>name</th><th>route</th><th>level</th></tr></thead>
              <tbody>
                {preview.rows.map((r, i) => (
                  <tr key={r._pk ?? i} style={{ '--i': i } as React.CSSProperties}>
                    <td>{String(r.id)}</td><td>{String(r.name)}</td><td>{r.tech_route ? String(r.tech_route) : '–'}</td><td>{String(r.gapfill_level)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="lp-section" id="how">
        <Heading kicker="How it works" title="How a number gets in">Five steps, each one written to the change history.</Heading>
        <ol className="lp-steps" ref={steps}>
          {STEPS.map((s, i) => (
            <li key={s.title} style={{ '--at': (i + 0.5) / STEPS.length } as React.CSSProperties}>
              <img className="art" src={s.art} alt="" loading="lazy" decoding="async" />
              <span className="dot">{i + 1}</span>
              <h3>{s.title}</h3>
              <p>{s.text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="lp-section lp-data" id="data">
        <img className="lp-india" src={artIndia} alt="" decoding="async" />
        <Heading kicker="Data" title="Built on public Indian sources">From ministries and regulators to company reports. International data is used only where no Indian figure exists, and is flagged.</Heading>
        {publishers.length > 0 && (
          <ul className="lp-publishers" aria-label="Some of the publishers">
            {publishers.slice(0, 6).map((p) => <li key={p}>{p}</li>)}
            {publishers.length > 6 && <li className="more">and {publishers.length - 6} more</li>}
          </ul>
        )}
        {publishers.length > 0 && (
          <div className="lp-marquee" aria-hidden="true">
            {[0, 1].map((k) => (
              <ul key={k}>
                {publishers.map((p) => <li key={p}>{p}</li>)}
              </ul>
            ))}
          </div>
        )}
      </section>

      <section className="lp-final">
        <div data-reveal>
          <h2>Open source today. A desktop app next.</h2>
          <p>Everything already runs offline from one download. A desktop app is planned, so the database can be used without a browser or a server.</p>
          <div className="lp-cta">
            <Button to={TRY_DB} variant="primary" size="lg">Open the database</Button>
            <Button href={REPO} target="_blank" rel="noreferrer" size="lg">View the code</Button>
          </div>
        </div>
      </section>

      </main>

      <footer className="lp-foot">
        <Brand to={null} className="lp-logo" />
        <span>
          {doi && doi.version !== 'unreleased' && <>Release {doi.version}{doi.doi && <> · DOI <a href={`https://doi.org/${doi.doi}`} target="_blank" rel="noreferrer">{doi.doi}</a></>} · </>}
          Code under Apache-2.0
        </span>
        <nav aria-label="Footer"><a href="#how">How it works</a><a href="#data">Data</a><Link to="/db">Database</Link><Link to="/tools">Calculator</Link><Link to="/docs">Docs</Link><a href={REPO} target="_blank" rel="noreferrer">GitHub</a></nav>
      </footer>
    </div>
  )
}

function Heading({ kicker, title, children }: { kicker: string; title: string; children: ReactNode }) {
  return (
    <div className="lp-heading" data-reveal>
      <p className="lp-kicker">{kicker}</p>
      <h2>{title}</h2>
      <p className="lp-body">{children}</p>
    </div>
  )
}

/** A value on the left, the trail to its source drawn across, the source on the right. Uses one real value. */
function HeroVisual({ trace }: { trace: Trace | null }) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = box.current
    if (!el || still()) return
    const move = (e: PointerEvent) => {
      const r = el.getBoundingClientRect()
      el.style.setProperty('--rx', `${(((e.clientY - r.top) / r.height) - 0.5) * -5}deg`)
      el.style.setProperty('--ry', `${(((e.clientX - r.left) / r.width) - 0.5) * 7}deg`)
    }
    const reset = () => { el.style.setProperty('--rx', '0deg'); el.style.setProperty('--ry', '0deg') }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerleave', reset)
    return () => { el.removeEventListener('pointermove', move); el.removeEventListener('pointerleave', reset) }
  }, [])
  const pv = trace?.provenance
  const amount = trace ? `${fmtSig(trace.amount, 6)} ${trace.unit}` : null
  return (
    <div className="lp-visual" ref={box} data-reveal style={{ '--d': '200ms' } as React.CSSProperties}>
      <svg className="lp-wires" viewBox="0 0 600 420" preserveAspectRatio="none" aria-hidden="true">
        <path d="M150 120 C 260 120, 250 210, 330 210" />
        <path d="M330 210 C 410 210, 400 310, 470 310" />
        <path d="M150 120 C 300 60, 420 80, 480 110" className="thin" />
        <circle r="4"><animateMotion dur="3.2s" repeatCount="indefinite" path="M150 120 C 260 120, 250 210, 330 210 C 410 210, 400 310, 470 310" /></circle>
      </svg>
      <div className="lp-card c1">
        <img className="art" src={artFlowValue} alt="" decoding="async" />
        <span className="tag">Value</span>
        <strong>{amount ?? 'A value'}</strong>
        <span>{trace ? trace.flow.name : 'in the database'}</span>
        {trace && <span className="dim">{trace.process.name}</span>}
      </div>
      <div className="lp-card c2">
        <img className="art" src={artFlowChecked} alt="" decoding="async" />
        <span className="tag">Checked</span>
        <strong>{pv?.approver ? 'Signed off' : 'Human review'}</strong>
        <span>{trace ? `Data quality ${Object.values(trace.pedigree).join(' · ')}` : 'Five quality scores per value'}</span>
      </div>
      <div className="lp-card c3">
        <img className="art" src={artFlowSource} alt="" decoding="async" />
        <span className="tag">Source</span>
        <strong>{pv?.source?.publisher ?? 'Public document'}</strong>
        <span>{pv?.page ? `Page ${pv.page}` : 'Page and quoted text'}</span>
        {pv?.quoted_span && <q>{pv.quoted_span.length > 90 ? `${pv.quoted_span.slice(0, 90)}…` : pv.quoted_span}</q>}
      </div>
    </div>
  )
}
