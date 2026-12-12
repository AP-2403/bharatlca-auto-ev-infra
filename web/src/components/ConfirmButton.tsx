import { useEffect, useId, useRef, useState, type ReactNode, type RefObject } from 'react'
import { Button } from './Button'
import type { ButtonSize } from './buttonClass'

/** A button that asks once more before it acts (never window.confirm): the first press shows the question with
 *  the action and Cancel. The focus moves to Cancel (the question names the group, so it is read out), Escape
 *  cancels, and afterwards the focus goes back to the button. While the action runs the button stays focusable but
 *  does nothing. `yes` repeats the action's verb ("Delete"), never "Yes". */
export function ConfirmButton({ label, question, yes, onYes, disabled, danger, busy, size, triggerRef }: {
  label: ReactNode; question: ReactNode; yes: string; onYes: () => void; disabled?: boolean; danger?: boolean; busy?: boolean; size?: ButtonSize
  triggerRef?: RefObject<HTMLButtonElement | null>
}) {
  const [asking, setAsking] = useState(false)
  const own = useRef<HTMLButtonElement>(null)
  const trigger = triggerRef ?? own
  const cancel = useRef<HTMLButtonElement>(null)
  const back = useRef(false)
  const qid = useId()
  useEffect(() => {
    if (asking) cancel.current?.focus()
    else if (back.current) { back.current = false; trigger.current?.focus() }
  }, [asking, trigger])
  const close = () => { back.current = true; setAsking(false) }
  if (!asking) {
    return (
      <Button ref={trigger} variant={danger ? 'danger' : 'secondary'} size={size} disabled={disabled} busy={busy}
        onClick={() => setAsking(true)}>{label}</Button>
    )
  }
  return (
    <span className="confirm" role="group" aria-labelledby={qid}
      onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); close() } }}>
      <span id={qid}>{question}</span>
      <Button variant={danger ? 'danger-solid' : 'primary'} size={size} disabled={busy} onClick={() => { close(); onYes() }}>{yes}</Button>
      <Button ref={cancel} size={size} onClick={close}>Cancel</Button>
    </span>
  )
}
