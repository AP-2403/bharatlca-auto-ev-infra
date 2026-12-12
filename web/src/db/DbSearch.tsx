// Search every table at once (/db/search?q=…&in=…). Results are grouped by table; each hit opens its record,
// and "all matches" opens the table itself filtered by the same words.
import { useEffect, useState } from 'react'
import { Link, useOutletContext, useSearchParams } from 'react-router-dom'
import { db, recordPath, tablePath, type DbSearchGroup } from '../api/db'
import { Badge, EmptyNote, ErrorNote, Loading, PageShell } from '../components'
import { useLoad } from '../hooks'
import { fmtInt } from '../lib/format'
import type { DbOutlet } from './shared'

const MIN_CHARS = 2 // A-DB-04 (api/dbexplorer.py SEARCH_MIN_CHARS)
const FUZZY_CHARS = 4

export default function DbSearch() {
  const { tables } = useOutletContext<DbOutlet>()
  const [params, setParams] = useSearchParams()
  const q = (params.get('q') ?? '').trim()
  const only = params.get('in') ?? ''
  const [text, setText] = useState(q)
  // the address changed from outside (back button, a link): the box follows it
  const [seen, setSeen] = useState(q)
  if (seen !== q) { setSeen(q); setText(q) }

  // type, pause, search: the address follows the box so a search can be shared or bookmarked
  useEffect(() => {
    const t = text.trim()
    if (t === q) return
    const id = setTimeout(() => {
      const next = new URLSearchParams(params)
      if (t) next.set('q', t)
      else next.delete('q')
      setParams(next, { replace: true })
    }, 300)
    return () => clearTimeout(id)
  }, [text, q, params, setParams])

  const ready = q.length >= MIN_CHARS
  const res = useLoad(ready ? `search:${q}` : null, (signal) => db.search(q, { limit: 8 }, signal))
  const groups = res.data?.groups ?? []
  const shown = only ? groups.filter((g) => g.table === only) : groups
  const describe = (name: string) => tables.find((t) => t.name === name)?.description

  return (
    <PageShell title="Search" tabTitle={q ? `Search: ${q}` : 'Search'} width="wide" align="start" className="db-page db-search-page"
      intro="Looks through the text of every table. Linked ids are left out, so a match is a real mention.">
      <form className="db-search-box" role="search" onSubmit={(e) => { e.preventDefault(); setParams({ q: text.trim() }) }}>
        <input className="input" type="search" autoFocus value={text} onChange={(e) => setText(e.target.value)}
          placeholder="Try steel, lithium, Maharashtra, BRSR…" aria-label="Search every table" maxLength={200} />
        {res.loading && <Loading inline label="Searching" />}
      </form>

      {!q ? <Hints onPick={(s) => setParams({ q: s })} />
        : !ready ? <p className="text-muted">Type at least {MIN_CHARS} characters.</p>
          : res.error ? <ErrorNote error={res.error} onRetry={res.reload} />
            : !res.data ? null
              : res.data.total === 0 ? (
                <EmptyNote boxed title={`Nothing matches “${q}”`}
                  hint={q.length < FUZZY_CHARS ? `Close spellings are tried from ${FUZZY_CHARS} characters up.` : 'Try a shorter word or another spelling.'} />
              ) : (
                <div className={res.stale ? 'is-stale' : undefined}>
                  <div className="cluster db-search-tables" role="group" aria-label="Show results from">
                    <button type="button" className="chip" aria-pressed={!only} onClick={() => setParams({ q })}>
                      All tables <span className="db-n">{fmtInt(res.data.total)}</span>
                    </button>
                    {groups.map((g) => (
                      <button key={g.table} type="button" className="chip" aria-pressed={only === g.table}
                        onClick={() => setParams({ q, in: g.table })}>
                        {g.table} <span className="db-n">{fmtInt(g.hits)}{g.truncated ? '+' : ''}</span>
                      </button>
                    ))}
                  </div>
                  {res.data.fuzzy && <p className="hint">Close spellings are included; exact matches come first.</p>}
                  {shown.map((g) => <Group key={g.table} g={g} q={q} description={describe(g.table)} />)}
                </div>
              )}
    </PageShell>
  )
}

function Group({ g, q, description }: { g: DbSearchGroup; q: string; description?: string | null }) {
  const all = `${tablePath(g.table)}?${new URLSearchParams({ q })}`
  return (
    <section className="card db-hits" aria-label={`${g.table}: ${g.hits} matches`}>
      <header>
        <h2><Link to={tablePath(g.table)}>{g.table}</Link></h2>
        <span className="text-muted">{fmtInt(g.hits)}{g.truncated ? '+' : ''} {g.hits === 1 ? 'match' : 'matches'}</span>
        {description && <p className="text-muted">{description}</p>}
      </header>
      <ul>
        {g.results.map((r, i) => {
          const title = r.label ?? (r.pk ? `${g.table} #${r.pk}` : `${g.table} row`)
          const body = (
            <>
              <span className="db-hit-title">{title}{r.label && r.pk && <code>{r.pk}</code>}</span>
              {r.matches.map((m) => (
                <span key={m.column} className="db-hit-match">
                  <span className="col">{m.column}</span>
                  <span><Mark text={m.snippet} q={q} /></span>
                  {m.score < 0.9 && <Badge tone="neutral"><span title="A close spelling, not an exact match">Similar</span></Badge>}
                </span>
              ))}
            </>
          )
          return <li key={r.pk ?? i}>{r.pk ? <Link to={recordPath(g.table, r.pk)}>{body}</Link> : <div>{body}</div>}</li>
        })}
      </ul>
      {g.hits > g.results.length && <Link className="db-hits-all" to={all}>See all {fmtInt(g.hits)}{g.truncated ? '+' : ''} in {g.table} <span aria-hidden="true">→</span></Link>}
    </section>
  )
}

/** Highlight every searched word inside a snippet (case-insensitive). */
export function Mark({ text, q }: { text: string; q: string }) {
  const words = q.split(/\s+/).filter((w) => w.length >= 1).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  if (!words.length) return <>{text}</>
  const re = new RegExp(`(${words.join('|')})`, 'gi')
  return <>{text.split(re).map((part, i) => (i % 2 ? <mark key={i}>{part}</mark> : part))}</>
}

function Hints({ onPick }: { onPick: (q: string) => void }) {
  return (
    <EmptyNote boxed title="Search names, notes, quoted text and sources" hint="For example:" action={
      <div className="cluster db-search-examples">
        {['steel', 'lithium', 'electricity grid', 'Tata Motors', 'cathode'].map((s) => (
          <button key={s} type="button" className="chip" onClick={() => onPick(s)}>{s}</button>
        ))}
      </div>
    } />
  )
}
