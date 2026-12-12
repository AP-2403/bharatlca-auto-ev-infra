// Small form controls of the Add data page, styled by the db.css tokens (light and dark).
import { useId, type ReactNode } from 'react'
import { PEDIGREE, PEDIGREE_HINT, pedigreeMean, type PedKey, type Pedigree } from './payload'

export function Field({ label, hint, children, wide }: { label: string; hint?: ReactNode; children: (id: string, describedBy?: string) => ReactNode; wide?: boolean }) {
  const id = useId()
  return (
    <div className={`db-field-block${wide ? ' wide' : ''}`}>
      <label className="db-field-label" htmlFor={id}>{label}</label>
      {children(id, hint ? `${id}-h` : undefined)}
      {hint && <span className="db-hint" id={`${id}-h`}>{hint}</span>}
    </div>
  )
}

export function Text({ label, value, onChange, hint, placeholder, type = 'text', wide, inputMode, step }: {
  label: string; value: string; onChange: (v: string) => void; hint?: ReactNode; placeholder?: string
  type?: 'text' | 'number' | 'url'; wide?: boolean; inputMode?: 'decimal' | 'numeric'; step?: string
}) {
  return (
    <Field label={label} hint={hint} wide={wide}>
      {(id, d) => <input id={id} aria-describedby={d} className="db-input wide" type={type} step={step ?? (type === 'number' ? 'any' : undefined)}
        inputMode={inputMode} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />}
    </Field>
  )
}

export function Choice({ label, value, onChange, options, hint, empty = 'Choose…' }: {
  label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; hint?: ReactNode; empty?: string
}) {
  return (
    <Field label={label} hint={hint}>
      {(id, d) => (
        <select id={id} aria-describedby={d} className="db-input wide" value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">{empty}</option>
          {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      )}
    </Field>
  )
}

export function Check({ label, checked, onChange, hint }: { label: string; checked: boolean; onChange: (v: boolean) => void; hint?: string }) {
  return (
    <label className="db-check">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}{hint && <span className="db-hint"> {hint}</span>}</span>
    </label>
  )
}

/** Two or three choices as one segmented row (radio semantics). */
export function Toggle<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="db-seg" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  )
}

/** The five pedigree scores, 1 (best) to 5 (worst), each with what 1 and 5 mean. */
export function PedigreePicker({ value, onChange, title }: { value: Pedigree; onChange: (p: Pedigree) => void; title?: string }) {
  const mean = pedigreeMean(value)
  return (
    <fieldset className="db-ped">
      <legend>{title ?? 'Data quality'} <span className="db-muted">· 1 is best, 5 is worst{mean !== null && ` · average ${mean.toFixed(1)}`}</span></legend>
      {PEDIGREE.map((k: PedKey) => (
        <div className="db-ped-row" key={k}>
          <div className="db-ped-name"><strong>{PEDIGREE_HINT[k].label}</strong><span className="db-hint">1: {PEDIGREE_HINT[k].best}. 5: {PEDIGREE_HINT[k].worst}.</span></div>
          <div className="db-ped-scores" role="radiogroup" aria-label={`${PEDIGREE_HINT[k].label} (${k}), 1 best to 5 worst`}>
            {[1, 2, 3, 4, 5].map((n) => (
              <button key={n} type="button" role="radio" aria-checked={value[k] === n} onClick={() => onChange({ ...value, [k]: n })}>{n}</button>
            ))}
          </div>
        </div>
      ))}
    </fieldset>
  )
}

export function Section({ n, title, sub, children }: { n: number; title: string; sub?: string; children: ReactNode }) {
  return (
    <section className="db-add-sec" aria-labelledby={`sec-${n}`}>
      <h3 id={`sec-${n}`}><span className="n">{n}</span>{title}</h3>
      {sub && <p className="db-hint">{sub}</p>}
      {children}
    </section>
  )
}
