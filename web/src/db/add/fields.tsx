// Form controls of the Add data page: thin wrappers over the shared kit (components/Field.tsx), laid out on the
// form's twelve-column grid (work.css .dbw-form): a field takes a third of a row, `half` a half, `wide` the whole.
import type { ReactNode } from 'react'
import { Checkbox, Field, Segmented, Select, TextInput } from '../../components'
import { fmtNum } from '../../lib/format'
import { PEDIGREE, PEDIGREE_HINT, pedigreeMean, type PedKey, type Pedigree } from './payload'

type Span = { wide?: boolean; half?: boolean }
const span = ({ wide, half }: Span) => (wide ? 'dbw-span-all' : half ? 'dbw-span-half' : undefined)

export function Text({ label, value, onChange, hint, placeholder, type = 'text', wide, half, inputMode, step }: {
  label: string; value: string; onChange: (v: string) => void; hint?: ReactNode; placeholder?: string
  type?: 'text' | 'number' | 'url'; inputMode?: 'decimal' | 'numeric'; step?: string
} & Span) {
  return (
    <Field label={label} help={hint} quietHelp className={span({ wide, half })}>
      <TextInput type={type} step={step ?? (type === 'number' ? 'any' : undefined)} inputMode={inputMode} value={value} placeholder={placeholder} onChange={onChange} />
    </Field>
  )
}

export function Choice({ label, value, onChange, options, hint, empty = 'Choose…', wide, half }: {
  label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; hint?: ReactNode; empty?: string
} & Span) {
  return (
    <Field label={label} help={hint} quietHelp className={span({ wide, half })}>
      <Select value={value} onChange={onChange} options={[{ value: '', label: empty }, ...options]} />
    </Field>
  )
}

export function Check({ label, checked, onChange, hint }: { label: string; checked: boolean; onChange: (v: boolean) => void; hint?: string }) {
  return <Checkbox className="dbw-check" checked={checked} onChange={onChange} label={<>{label}{hint && <span className="hint"> {hint}</span>}</>} />
}

/** Two or three choices as one segmented row (radio semantics). */
export function Toggle<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string }[]; onChange: (v: T) => void }) {
  return <Segmented className="dbw-toggle" label={label} value={value} options={options} onChange={onChange} />
}

/** The five pedigree scores, 1 (best) to 5 (worst), each with what 1 and 5 mean. Each score is a row of five
 *  buttons with radio semantics; every one stays reachable with Tab while none is chosen yet. */
export function PedigreePicker({ value, onChange, title }: { value: Pedigree; onChange: (p: Pedigree) => void; title?: string }) {
  const mean = pedigreeMean(value)
  return (
    <fieldset className="dbw-ped">
      <legend>{title ?? 'Data quality'} <span className="text-muted">· 1 is best, 5 is worst{mean !== null && ` · average ${fmtNum(mean, 1)}`}</span></legend>
      {PEDIGREE.map((k: PedKey) => (
        <div className="dbw-ped__row" key={k}>
          <div className="dbw-ped__name"><strong>{PEDIGREE_HINT[k].label}</strong><span className="hint">1: {PEDIGREE_HINT[k].best}. 5: {PEDIGREE_HINT[k].worst}.</span></div>
          <div className="seg dbw-ped__scores" role="radiogroup" aria-label={`${PEDIGREE_HINT[k].label}, 1 best to 5 worst`}>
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
    <section className="card dbw-sec" aria-labelledby={`sec-${n}`}>
      <h3 className="dbw-sec__title" id={`sec-${n}`}><span className="dbw-num" aria-hidden="true">{n}</span>{title}</h3>
      {sub && <p className="hint dbw-sec__sub">{sub}</p>}
      {children}
    </section>
  )
}
