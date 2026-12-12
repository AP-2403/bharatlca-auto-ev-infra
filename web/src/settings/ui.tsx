// The few building blocks the settings page needs that the shared kit (components/) does not have: a row whose
// label is plain text (a value, a group of choices) and a secret that is shown once.
// Everything else on the page (cards, fields, buttons, switches, messages, confirmations) is the kit's.
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Button, Field } from '../components'

/** A label (and help under it) on the left, its control on the right; stacked on phones. With `htmlFor` it is the
 *  kit's Field (the label points at the control, the help is read with it); without, the label is plain text: for a
 *  value, a group of choices or a switch that carries its own name. */
export function Row({ label, help, htmlFor, children, quietHelp }: { label: string; help?: ReactNode; htmlFor?: string; children: ReactNode; quietHelp?: boolean }) {
  if (htmlFor) return <Field row label={label} help={help} htmlFor={htmlFor} quietHelp={quietHelp}>{children}</Field>
  return (
    <div className="field field--row">
      <div className="field__text">
        <span className="field__label">{label}</span>
        {help && <span className="field__hint">{help}</span>}
      </div>
      <div className="field__control">{children}</div>
    </div>
  )
}

/** A secret shown once (a new token, a temporary password) with a Copy button and a plain warning. The Copy button
 *  takes the focus when it appears; the caller puts it back where it was after Done (useFocusBack). The box is not a
 *  live region, so a screen reader does not read the secret out unasked. */
export function ShownOnce({ label, value, onDone, note }: { label: string; value: string; onDone: () => void; note?: string }) {
  const [copied, setCopied] = useState<'' | 'Copied' | 'Could not copy: select it and copy by hand'>('')
  const copyBtn = useRef<HTMLButtonElement>(null)
  const labelId = useId()
  useEffect(() => { copyBtn.current?.focus() }, [])
  const copy = async () => {
    try { await navigator.clipboard.writeText(value); setCopied('Copied') } catch { setCopied('Could not copy: select it and copy by hand') }
  }
  return (
    <div className="set-once" role="group" aria-labelledby={labelId}>
      <strong id={labelId}>{label}</strong>
      <p>{note ?? 'Copy it now. It is shown only this once and cannot be shown again.'}</p>
      <div className="set-once-value">
        <code>{value}</code>
        <Button ref={copyBtn} onClick={() => void copy()}>{copied === 'Copied' ? 'Copied' : 'Copy'}</Button>
      </div>
      {copied && copied !== 'Copied' && <p className="hint" role="status">{copied}</p>}
      <Button variant="ghost" onClick={onDone}>Done, I have copied it</Button>
    </div>
  )
}
