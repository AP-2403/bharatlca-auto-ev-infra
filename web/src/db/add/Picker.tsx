// Pick an existing record (flow, source, process, vehicle) by typing part of its name or id. Reads the public
// read-only /db API, so what can be picked is exactly what the database holds.
import { useEffect, useId, useRef, useState } from 'react'
import { db } from '../../api/db'
import type { Picked } from './payload'

type Props = {
  table: 'flow' | 'source' | 'process'
  value: Picked | null
  onChange: (p: Picked | null) => void
  label: string
  /** extra column:op:value filters, e.g. unit:eq:kg */
  filters?: string[]
  placeholder?: string
  hint?: string
  invalid?: boolean
}

const COLUMNS: Record<Props['table'], string[]> = {
  flow: ['id', 'name', 'unit', 'kind'],
  source: ['id', 'title', 'publisher', 'tier', 'licence', 'url', 'year'],
  process: ['id', 'name', 'state_code', 'year', 'reference_flow'],
}

function toPicked(table: Props['table'], r: Record<string, unknown>): Picked {
  const id = String(r.id)
  if (table === 'flow') return { id, label: String(r.name ?? id), unit: String(r.unit ?? ''), extra: { kind: r.kind } }
  if (table === 'source') return { id, label: String(r.title ?? id), extra: r }
  return { id, label: String(r.name ?? id), extra: { state_code: r.state_code, year: r.year } }
}

function detail(table: Props['table'], p: Picked): string {
  const x = p.extra ?? {}
  if (table === 'flow') return [p.unit, x.kind === 'elementary' ? 'emission or resource' : null].filter(Boolean).join(' · ')
  if (table === 'source') return [x.publisher, x.tier ? `tier ${x.tier}` : null, x.licence].filter(Boolean).join(' · ')
  return [x.state_code, x.year].filter(Boolean).join(' · ')
}

export default function Picker({ table, value, onChange, label, filters, placeholder, hint, invalid }: Props) {
  const id = useId()
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<Picked[]>([])
  const [busy, setBusy] = useState(false)
  const [active, setActive] = useState(0)
  const [failed, setFailed] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const changeBtn = useRef<HTMLButtonElement>(null)
  // choosing swaps the text box for the chosen record and "Change" swaps it back: the focused element goes away
  // each time, so the focus is moved to its stand-in instead of falling back to the page
  const refocus = useRef(false)
  useEffect(() => {
    if (!refocus.current) return
    refocus.current = false
    ;(value ? changeBtn : input).current?.focus()
  }, [value])
  const key = (filters ?? []).join('|')

  useEffect(() => {
    if (!open) return
    let live = true
    const ctl = new AbortController()
    const t = window.setTimeout(() => {
      setBusy(true)
      db.rows(table, { q: text.trim() || undefined, limit: 8, columns: COLUMNS[table], filters: key ? key.split('|') : undefined, sort: text.trim() ? undefined : 'id' }, ctl.signal)
        .then((r) => { if (live) { setItems(r.rows.map((x) => toPicked(table, x as Record<string, unknown>))); setActive(0); setFailed(false) } })
        .catch(() => { if (live) { setItems([]); setFailed(true) } })
        .finally(() => { if (live) setBusy(false) })
    }, 220)
    return () => { live = false; window.clearTimeout(t); ctl.abort() }
  }, [text, open, table, key])

  useEffect(() => {
    if (!open) return
    const out = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', out)
    return () => document.removeEventListener('mousedown', out)
  }, [open])

  const choose = (p: Picked) => { refocus.current = true; onChange(p); setOpen(false); setText('') }

  if (value) {
    return (
      <div className="field dbw-picker">
        <span className="field__label" id={`${id}-l`}>{label}</span>
        <div className="dbw-picked" aria-labelledby={`${id}-l`}>
          <span><strong>{value.label}</strong> <code>{value.id}</code>{detail(table, value) && <span className="text-muted"> · {detail(table, value)}</span>}</span>
          <button type="button" className="link" ref={changeBtn} onClick={() => { refocus.current = true; onChange(null) }} aria-label={`Change ${label.toLowerCase()}`}>Change</button>
        </div>
      </div>
    )
  }
  return (
    <div className="field dbw-picker" ref={box}>
      <label className="field__label" htmlFor={id}>{label}</label>
      <input
        id={id} ref={input} className={`input${invalid ? ' input--invalid' : ''}`} type="text" role="combobox" autoComplete="off"
        aria-expanded={open} aria-controls={`${id}-list`} aria-autocomplete="list"
        aria-activedescendant={open && items[active] ? `${id}-o${active}` : undefined}
        aria-describedby={hint ? `${id}-h` : undefined}
        value={text} placeholder={placeholder ?? 'Type a name or id'}
        onFocus={() => setOpen(true)}
        onChange={(e) => { setText(e.target.value); setOpen(true) }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setActive((a) => Math.min(a + 1, items.length - 1)) }
          else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)) }
          else if (e.key === 'Enter' && open && items[active]) { e.preventDefault(); choose(items[active]) }
          else if (e.key === 'Escape') setOpen(false)
        }}
      />
      {hint && <span className="field__hint" id={`${id}-h`}>{hint}</span>}
      {open && (
        <ul className="dbw-picker__list" id={`${id}-list`} role="listbox" aria-label={label}>
          {items.map((p, i) => (
            <li key={p.id} id={`${id}-o${i}`} role="option" aria-selected={i === active}
              onMouseEnter={() => setActive(i)} onMouseDown={(e) => { e.preventDefault(); choose(p) }}>
              <span className="dbw-picker__name">{p.label}</span>
              <span className="text-muted"><code>{p.id}</code>{detail(table, p) && ` · ${detail(table, p)}`}</span>
            </li>
          ))}
          {!items.length && <li className="text-muted is-none" aria-disabled="true">{busy ? 'Looking…' : failed ? 'Could not search right now.' : 'Nothing found. Try another word.'}</li>}
        </ul>
      )}
    </div>
  )
}
