// A labelled control: label, the control, a help line and an error line, wired for screen readers. Controls from
// the kit (TextInput, Select, Checkbox, Switch) placed inside pick up the id and the descriptions by themselves.
import { useId, useMemo, type InputHTMLAttributes, type ReactNode, type Ref, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { cx } from './cx'
import { errorId, FieldContext, helpId, useField } from './fieldContext'

/** `row`: label and help on the left, control on the right (stacked on narrow screens): the settings layout.
 *  The help line is a polite live region, so a warning that appears while typing is read out; `quietHelp` for help
 *  that changes on every key press. `error` is an alert. */
export function Field({ label, help, error, htmlFor, row, quietHelp, hideLabel, className, children }: {
  label: ReactNode; help?: ReactNode; error?: ReactNode; htmlFor?: string; row?: boolean; quietHelp?: boolean; hideLabel?: boolean
  className?: string; children: ReactNode
}) {
  const auto = useId()
  const id = htmlFor ?? auto
  const describedBy = [help ? helpId(id) : '', error ? errorId(id) : ''].filter(Boolean).join(' ') || undefined
  const wiring = useMemo(() => ({ id, describedBy, invalid: !!error }), [id, describedBy, error])
  const text = (
    <>
      <label className={cx('field__label', hideLabel && 'sr-only')} htmlFor={id}>{label}</label>
      {help && <span id={helpId(id)} className="field__hint" aria-live={quietHelp ? undefined : 'polite'}>{help}</span>}
    </>
  )
  const err = error ? <span id={errorId(id)} className="field__error" role="alert">{error}</span> : null
  return (
    <FieldContext.Provider value={wiring}>
      {row ? (
        <div className={cx('field field--row', className)}>
          <div className="field__text">{text}{err}</div>
          <div className="field__control">{children}</div>
        </div>
      ) : (
        <div className={cx('field', className)}>
          <label className={cx('field__label', hideLabel && 'sr-only')} htmlFor={id}>{label}</label>
          {children}
          {help && <span id={helpId(id)} className="field__hint" aria-live={quietHelp ? undefined : 'polite'}>{help}</span>}
          {err}
        </div>
      )}
    </FieldContext.Provider>
  )
}

export type InputWidth = 'xs' | 'sm' | 'md' | 'auto' | 'full'
const widthClass = (w?: InputWidth) => (w && w !== 'full' ? `input--${w}` : undefined)

type TextInputProps = {
  value: string
  /** the new text */
  onChange: (value: string) => void
  /** xs 5rem, sm 8rem, md 12rem, auto (as wide as its content), full (default) */
  width?: InputWidth
  invalid?: boolean
  mono?: boolean
  className?: string
  ref?: Ref<HTMLInputElement>
} & Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange' | 'className' | 'width'>

export function TextInput({ value, onChange, width, invalid, mono, className, type = 'text', id, ...rest }: TextInputProps) {
  const f = useField()
  const bad = invalid ?? f?.invalid
  return (
    <input type={type} id={id ?? f?.id} value={value} onChange={(e) => onChange(e.target.value)}
      className={cx('input', widthClass(width), mono && 'input--mono', className)}
      aria-invalid={bad || undefined} aria-describedby={rest['aria-describedby'] ?? f?.describedBy} {...rest} />
  )
}

type TextAreaProps = {
  value: string
  onChange: (value: string) => void
  invalid?: boolean
  mono?: boolean
  className?: string
  ref?: Ref<HTMLTextAreaElement>
} & Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, 'value' | 'onChange' | 'className'>

export function TextArea({ value, onChange, invalid, mono, className, id, ...rest }: TextAreaProps) {
  const f = useField()
  const bad = invalid ?? f?.invalid
  return (
    <textarea id={id ?? f?.id} value={value} onChange={(e) => onChange(e.target.value)}
      className={cx('input', mono && 'input--mono', className)}
      aria-invalid={bad || undefined} aria-describedby={rest['aria-describedby'] ?? f?.describedBy} {...rest} />
  )
}

export type SelectOption<T extends string = string> = { value: T; label: string; disabled?: boolean }

type SelectProps<T extends string> = {
  value: T
  onChange: (value: T) => void
  /** the choices; or pass <option>/<optgroup> children for groups */
  options?: SelectOption<T>[]
  width?: InputWidth
  invalid?: boolean
  className?: string
  children?: ReactNode
  ref?: Ref<HTMLSelectElement>
} & Omit<SelectHTMLAttributes<HTMLSelectElement>, 'value' | 'onChange' | 'className' | 'children'>

export function Select<T extends string = string>({ value, onChange, options, width, invalid, className, children, id, ...rest }: SelectProps<T>) {
  const f = useField()
  const bad = invalid ?? f?.invalid
  return (
    <select id={id ?? f?.id} value={value} onChange={(e) => onChange(e.target.value as T)}
      className={cx('input', widthClass(width), className)}
      aria-invalid={bad || undefined} aria-describedby={rest['aria-describedby'] ?? f?.describedBy} {...rest}>
      {options?.map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
      {children}
    </select>
  )
}

/** A tick box with its words; the whole line is the target. */
export function Checkbox({ checked, onChange, label, disabled, className, ...rest }: {
  checked: boolean; onChange: (checked: boolean) => void; label: ReactNode; disabled?: boolean; className?: string
} & Omit<InputHTMLAttributes<HTMLInputElement>, 'checked' | 'onChange' | 'className' | 'type'>) {
  return (
    <label className={cx('check', disabled && 'check--disabled', className)}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} {...rest} />
      <span>{label}</span>
    </label>
  )
}

/** On or off, at once (no Save). `label` names it for screen readers; inside a <Field> the visible label points
 *  at it too. */
export function Switch({ checked, onChange, label, disabled, id }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean; id?: string }) {
  const f = useField()
  return (
    <button type="button" id={id ?? f?.id} role="switch" aria-checked={checked} aria-label={label} aria-describedby={f?.describedBy}
      className="switch" disabled={disabled} onClick={() => onChange(!checked)}>
      <span aria-hidden="true" />
    </button>
  )
}
